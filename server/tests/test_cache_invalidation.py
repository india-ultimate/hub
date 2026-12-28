"""Every write a public page shows refreshes that page."""

import datetime
import re
from collections.abc import Callable
from typing import Any
from unittest.mock import Mock, patch

from django.contrib.auth.models import update_last_login
from django.db import connection
from django.db.models import Model, Q
from django.db.models.signals import post_delete, post_save, pre_delete, pre_save
from django.test.utils import CaptureQueriesContext

from server.cache import net, store
from server.cache.invalidation import _FINDERS, _OLD, EVERYTHING
from server.core.models import CommentaryInfo, Player, Team, UCPerson, User
from server.duplicates.teams.models import TeamSlugRedirect
from server.national_teams.models import InternationalEvent, Squad, SquadMember
from server.partners.models import Partner, TournamentPartner
from server.payment_account.models import PaymentAccount
from server.season.models import Season
from server.series.models import Series
from server.tests.base import create_event, make_account
from server.tests.test_cache_store import CacheTestCase
from server.tests.test_eligibility import make_series
from server.tournament.models import (
    Bracket,
    CrossPool,
    Event,
    Match,
    MatchEvent,
    MatchScore,
    MatchStats,
    Pool,
    PositionPool,
    Registration,
    SpiritScore,
    SwissRound,
    Tournament,
    TournamentField,
    UCRegistration,
)
from server.videos.models import Video, VideoLink

OWN = (Pool, CrossPool, Bracket, PositionPool, SwissRound, TournamentField, MatchStats)

_ALIAS = re.compile(r'"?(\w+)"?\."\w+"')


def cross_table_ors(sql: str) -> list[str]:
    """The parenthesised conditions that OR columns of more than one table."""
    opened: list[int] = []
    groups: list[str] = []
    for i, char in enumerate(sql):
        if char == "(":
            opened.append(i + 1)
        elif char == ")":
            groups.append(sql[opened.pop() : i])
    found = []
    for group in groups:
        top, depth = "", 0
        for char in group:
            depth += char == "("
            top += char if depth == 0 else ""
            depth -= char == ")"
        if re.search(r"\sOR\s", top) and len(set(_ALIAS.findall(group))) > 1:
            found.append(group)
    return found


def saving(row: Model | None) -> Callable[[], None]:
    assert row is not None  # noqa: S101 - make_match fills every relation
    return row.save


class TestNetOrder(CacheTestCase):
    def test_the_net_opens_its_cover_last_and_closes_it_first(self) -> None:
        def ours(receiver: Any) -> bool:
            return receiver.__module__ == "server.cache.invalidation"

        def net_own(receiver: Any) -> bool:
            return receiver in (net.on_pre, net.on_post) or "_covering" in receiver.__qualname__

        for model in _FINDERS:
            for pre, post in ((pre_save, post_save), (pre_delete, post_delete)):
                before = pre._live_receivers(model)[0]
                after = post._live_receivers(model)[0]
                opened = next((i for i, r in enumerate(before) if net_own(r)), len(before))
                closed = max((i for i, r in enumerate(after) if net_own(r)), default=-1)
                self.assertFalse(
                    any(ours(r) and not net_own(r) for r in before[opened:]), (model, pre)
                )
                self.assertFalse(
                    any(ours(r) and not net_own(r) for r in after[: closed + 1]), (model, post)
                )


class TestCacheInvalidation(CacheTestCase):
    def assert_fresh_after(self, url: str, write: Callable[[], Any]) -> None:
        self.client.get(url)
        self.assertEqual(0, self.count_queries(url))
        with self.captureOnCommitCallbacks(execute=True):
            write()
        self.assertGreater(self.count_queries(url), 0)

    def test_a_score_through_the_api_shows_on_the_next_get(self) -> None:
        url = self.pages["id"]
        # A scheduled match takes a score. The fixture's stages have no seeding to
        # score against, so the match leaves them and they go.
        self.match.status = Match.Status.SCHEDULED
        for stage in ("pool", "cross_pool", "bracket", "position_pool", "swiss_round"):
            setattr(self.match, stage, None)
        self.match.save()
        for row in (self.pool, self.cross_pool, self.bracket, self.position_pool, self.swiss_round):
            row.delete()
        self.client.get(url)
        self.client.force_login(self.user)
        self.user.is_staff = True
        self.user.save()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(
                f"/api/match/{self.match.id}/score",
                {"team_1_score": 7, "team_2_score": 3},
                content_type="application/json",
            )
        self.assertEqual(200, r.status_code, r.content)
        self.client.logout()
        (match,) = self.client.get(url).json()
        self.assertEqual(7, match["score_team_1"])

    def test_a_match_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["match"], self.match.save)

    def test_a_spirit_score_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["match"], saving(self.match.spirit_score_team_1))

    def test_a_suggested_score_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["match"], saving(self.match.suggested_score_team_1))

    def test_a_stats_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["match"], self.match.stats.save)

    def test_a_new_match_event_refreshes(self) -> None:
        def write() -> None:
            MatchEvent.objects.create(
                stats=self.match.stats, team=self.team_1, type=MatchEvent.EventType.SCORE
            )

        self.assert_fresh_after(self.pages["match"], write)

    def test_a_pool_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["query id"], self.pool.save)

    def test_a_field_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["id"], saving(self.match.field))

    def test_a_tournament_save_refreshes(self) -> None:
        self.assert_fresh_after(self.pages["query id"], self.tournament.save)

    def test_an_event_save_refreshes_its_tournament_and_the_lists(self) -> None:
        self.assert_fresh_after(self.pages["slug"], self.event.save)
        self.assert_fresh_after(self.pages["all"], self.event.save)

    def test_a_registration_refreshes_the_roster(self) -> None:
        def write() -> None:
            Registration.objects.create(event=self.event, team=self.team_1, player=self.player)

        self.assert_fresh_after(self.pages["roster"], write)

    def test_a_team_added_to_the_tournament_refreshes(self) -> None:
        def write() -> None:
            self.tournament.teams.add(Team.objects.create(name="Newcomers"))

        self.assert_fresh_after(self.pages["query id"], write)

    def test_a_tournament_added_to_a_team_refreshes(self) -> None:
        def write() -> None:
            # Through partial_teams: teams.through's seeding receiver assumes a tournament.
            team = Team.objects.create(name="Newcomers")
            team.partial_reg_tournaments.add(self.tournament)

        self.assert_fresh_after(self.pages["query id"], write)

    def test_a_team_clearing_its_tournaments_refreshes(self) -> None:
        self.tournament.partial_teams.add(self.team_2)
        self.assert_fresh_after(self.pages["query id"], self.team_2.partial_reg_tournaments.clear)

    def test_a_team_rename_refreshes(self) -> None:
        def write() -> None:
            self.team_1.name = "Renamed"
            self.team_1.save()

        self.assert_fresh_after(self.pages["id"], write)

    def test_another_tournaments_pages_stay_cached(self) -> None:
        other = Tournament.objects.create(event=create_event("Other Open"))
        url = f"/api/tournament?id={other.id}"
        self.client.get(url)
        with self.captureOnCommitCallbacks(execute=True):
            self.match.save()
        self.assertEqual(0, self.count_queries(url))

    def test_a_failing_lookup_never_fails_the_save(self) -> None:
        with (
            patch("server.cache.store.transaction.on_commit", side_effect=RuntimeError),
            self.assertLogs("server.cache", "WARNING"),
        ):
            self.match.save()

    def test_a_rename_of_a_team_removed_after_the_schedule_refreshes_its_matches(self) -> None:
        self.tournament.teams.remove(self.team_1)
        Registration.objects.filter(event=self.event, team=self.team_1).delete()
        UCRegistration.objects.filter(event=self.event, team=self.team_1).delete()

        def write() -> None:
            self.team_1.name = "Renamed"
            self.team_1.save()

        for page in ("match", "id"):
            with self.subTest(page):
                self.assert_fresh_after(self.pages[page], write)

    def test_a_rename_of_who_entered_a_score_refreshes_the_match(self) -> None:
        user = self.match.suggested_score_team_1.entered_by.user  # type: ignore[union-attr]

        def write() -> None:
            user.first_name = "Renamed"
            user.save()

        self.assert_fresh_after(self.pages["match"], write)

    def register(self, team: Team | None = None) -> Registration:
        return Registration.objects.create(
            event=self.event, team=team or self.team_1, player=self.player
        )

    def test_a_player_rename_refreshes_their_roster(self) -> None:
        self.register()

        def write() -> None:
            self.user.first_name = "Renamed"
            self.user.save()

        self.assert_fresh_after(self.pages["roster"], write)
        self.assertIn("Renamed", self.client.get(self.pages["roster"]).content.decode())

    def test_a_jersey_number_refreshes_the_roster(self) -> None:
        self.register()
        info = CommentaryInfo.objects.create(
            player=self.player,
            jersey_number=7,
            ultimate_origin="",
            ultimate_attraction="",
            ultimate_fav_role="",
            ultimate_fav_exp="",
            interests="",
            fun_fact="",
        )

        def write() -> None:
            info.jersey_number = 8
            info.save()

        self.assert_fresh_after(self.pages["roster"], write)

    def test_a_player_field_refreshes_their_roster(self) -> None:
        self.register()

        def write() -> None:
            self.player.city = "Elsewhere"
            self.player.save()

        self.assert_fresh_after(self.pages["roster"], write)

    def test_a_gender_change_refreshes_the_v1_roster(self) -> None:
        url = f"/api/v1/tournament/{self.event.slug}/team/{self.teams[0].slug}/roster"

        def write() -> None:
            self.player.gender = Player.GenderTypes.FEMALE
            self.player.save()

        self.assert_fresh_after(url, write)

    def test_a_changed_central_id_refreshes_the_old_and_new_v1_roster(self) -> None:
        url = f"/api/v1/tournament/{self.event.slug}/team/{self.teams[0].slug}/roster"
        old_id = self.player.ultimate_central_id
        other = UCPerson.objects.create(email="o@example.com", slug="other")
        UCRegistration.objects.create(
            event=self.event, team=self.team_2, person=other, roles=["player"]
        )
        other_url = f"/api/v1/tournament/{self.event.slug}/team/{self.team_2.slug}/roster"
        self.assertIsNotNone(old_id)
        self.client.get(other_url)

        def write() -> None:
            self.player.ultimate_central_id = other.id
            self.player.save()

        self.assert_fresh_after(url, write)
        self.assertGreater(self.count_queries(other_url), 0)

    def test_a_payment_account_rename_refreshes_the_page_that_shows_it(self) -> None:
        account = make_account(name="Before")
        self.event.payment_account = account
        self.event.save()
        url = self.pages["query id"]
        self.assertIn("Before", self.client.get(url).content.decode())

        def write() -> None:
            account.name = "After"
            account.save()

        self.assert_fresh_after(url, write)
        self.assertIn("After", self.client.get(url).content.decode())

    def test_a_save_of_one_field_refreshes(self) -> None:
        self.register()

        def write() -> None:
            self.user.first_name = "Renamed"
            self.user.save(update_fields=["first_name"])

        self.assert_fresh_after(self.pages["roster"], write)

    def test_a_rename_through_the_slug_sync_refreshes(self) -> None:
        self.register()
        self.player.slug = "stale-slug"
        self.player.save()

        def write() -> None:
            self.user.last_name = "Different"
            self.user.save()

        self.assert_fresh_after(self.pages["roster"], write)

    def test_a_scorer_rename_refreshes_the_match_stats(self) -> None:
        MatchEvent.objects.create(
            stats=self.match.stats,
            team=self.team_1,
            type=MatchEvent.EventType.SCORE,
            scored_by=self.player,
        )
        url = f"/api/match/{self.match.id}/stats"

        def write() -> None:
            self.user.last_name = "Renamed"
            self.user.save()

        self.assert_fresh_after(url, write)

    def test_a_spirit_mvp_rename_refreshes_the_match(self) -> None:
        spirit = self.match.spirit_score_team_1
        assert spirit is not None  # noqa: S101 - make_match fills every relation
        spirit.mvp_v2 = self.player
        spirit.save()

        def write() -> None:
            self.user.first_name = "Renamed"
            self.user.save()

        self.assert_fresh_after(self.pages["match"], write)

    def test_a_self_spirit_mvp_rename_refreshes_the_match(self) -> None:
        player = self.make_player()
        spirit = self.match.self_spirit_score_team_2
        assert spirit is not None  # noqa: S101 - make_match fills every relation
        spirit.msp_v2 = player
        spirit.save()

        def write() -> None:
            player.user.first_name = "Renamed"
            player.user.save()

        self.assert_fresh_after(self.pages["match"], write)

    def test_a_self_spirit_uc_person_rename_refreshes_the_match(self) -> None:
        person = UCPerson.objects.create(email="mvp@example.com", slug="mvp", first_name="Mvp")
        spirit = self.match.self_spirit_score_team_1
        assert spirit is not None  # noqa: S101 - make_match fills every relation
        spirit.mvp = person
        spirit.save()

        def write() -> None:
            person.first_name = "Renamed"
            person.save()

        self.assert_fresh_after(self.pages["match"], write)

    def test_a_possession_team_rename_refreshes_the_match_stats(self) -> None:
        team = Team.objects.create(name="Kickoff")
        stats = self.match.stats
        stats.initial_possession = team
        stats.save()

        def write() -> None:
            team.name = "Renamed"
            team.save()

        self.assert_fresh_after(f"/api/match/{self.match.id}/stats", write)

    def test_the_team_finder_asks_one_small_question_at_a_time(self) -> None:
        with CaptureQueriesContext(connection) as queries:
            list(_FINDERS[Team](self.team_1))
        joins = [q["sql"].upper().count("JOIN") for q in queries.captured_queries]
        self.assertGreater(len(joins), 4)
        self.assertLessEqual(max(joins), 2)

    def test_a_rename_leaves_an_unrelated_tournament_cached(self) -> None:
        other = Tournament.objects.create(event=create_event("Other Open"))
        url = f"/api/tournament?id={other.id}"
        self.client.get(url)
        with self.captureOnCommitCallbacks(execute=True):
            self.user.first_name = "Renamed"
            self.user.save()
        self.assertEqual(0, self.count_queries(url))

    def test_deleting_a_player_refreshes_their_roster(self) -> None:
        self.register()
        self.assert_fresh_after(self.pages["roster"], self.player.delete)

    def test_a_login_refreshes_nothing(self) -> None:
        self.register()
        self.client.get(self.pages["roster"])
        with (
            patch.object(store, "bump") as bump,
            patch.object(store, "bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            update_last_login(User, self.user)
        bump.assert_not_called()
        epoch.assert_not_called()
        self.assertEqual(0, self.count_queries(self.pages["roster"]))

    def test_an_unchanged_save_refreshes_nothing(self) -> None:
        self.register()
        self.client.get(self.pages["roster"])
        self.user.refresh_from_db()
        self.player.refresh_from_db()
        with (
            patch.object(store, "bump") as bump,
            patch.object(store, "bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.user.save(update_fields=["first_name"])
            self.player.save(update_fields=["city"])
        bump.assert_not_called()
        epoch.assert_not_called()
        self.assertEqual(0, self.count_queries(self.pages["roster"]))

    def test_a_full_save_refreshes_even_when_the_row_looked_unchanged(self) -> None:
        scope = f"p{self.player.id}"
        self.register()
        self.user.refresh_from_db()

        def concurrent(sender: Any, instance: Any, **kwargs: Any) -> None:
            """Another writer's commit, after this save read the row and before it writes."""
            User.objects.filter(pk=instance.pk).update(first_name="Other")

        pre_save.connect(concurrent, sender=User, weak=False, dispatch_uid="concurrent")
        self.addCleanup(pre_save.disconnect, sender=User, dispatch_uid="concurrent")
        self.commit()
        before = store.versions([scope])
        with self.captureOnCommitCallbacks(execute=True):
            self.user.save()
        self.assertNotEqual(before, store.versions([scope]))

    def test_a_registration_moved_to_another_player_refreshes_the_old_profile(self) -> None:
        registration = self.register()
        url = f"/api/player-profile/{self.player.slug}"
        self.client.get(url)
        before = store.versions([f"p{self.player.id}"])
        registration.player = self.make_player()
        with self.captureOnCommitCallbacks(execute=True):
            registration.save()
        self.assertNotEqual(before, store.versions([f"p{self.player.id}"]))

    def test_a_registration_bumps_the_player(self) -> None:
        scope = f"p{self.player.id}"
        before = store.versions([scope])
        with (
            patch.object(store, "bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.register()
        self.assertNotEqual(before, store.versions([scope]))
        epoch.assert_not_called()

    def test_video_tags_stale_no_page(self) -> None:
        event = create_event("Old Nationals")
        video = Video.objects.create(youtube_id="abcdefghijk", event=event)
        with (
            patch.object(store, "bump_epoch") as epoch,
            self.captureOnCommitCallbacks(execute=True),
        ):
            video.teams.set([self.team_1])
            event.delete()
        epoch.assert_not_called()

    def test_a_team_rename_refreshes_a_tournament_it_registered_for(self) -> None:
        team = Team.objects.create(name="Walk Ons")
        self.register(team)
        url = f"/api/v2/tournament/{self.event.slug}/team/{team.slug}/roster"

        def write() -> None:
            team.name = "Renamed"
            team.save()

        self.assert_fresh_after(url, write)

    def test_a_failing_finder_makes_every_page_stale(self) -> None:
        url = self.pages["id"]
        self.client.get(url)
        with (
            patch.dict(_FINDERS, {Match: Mock(side_effect=RuntimeError)}),
            self.assertLogs("server.cache", "WARNING"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.match.save()
        self.assertGreater(self.get_counting(url)[1], 0)

    def test_a_rename_of_a_player_only_in_an_events_players_refreshes_the_stats(self) -> None:
        event = MatchEvent.objects.create(
            stats=self.match.stats, team=self.team_1, type=MatchEvent.EventType.SCORE
        )
        event.players.add(self.player)

        def write() -> None:
            self.user.last_name = "Renamed"
            self.user.save()

        self.assert_fresh_after(f"/api/match/{self.match.id}/stats", write)

    def test_a_save_of_one_event_field_bumps_only_what_it_shows_on(self) -> None:
        self.event.title = "Renamed"
        with (
            patch.object(store, "bump") as bump,
            patch.object(store, "bump_epoch") as epoch,
        ):
            self.event.save(update_fields=["title"])
        epoch.assert_not_called()
        self.assertEqual(
            {str(self.tournament.id), store.ALL}, {c.args[0] for c in bump.call_args_list}
        )

    def test_a_save_of_one_date_still_refreshes_the_rosters_that_average_it(self) -> None:
        self.event.start_date += datetime.timedelta(days=1)
        with (
            patch.object(store, "bump") as bump,
            patch.object(store, "bump_epoch") as epoch,
            patch.object(Tournament.objects, "filter", wraps=Tournament.objects.filter) as find,
        ):
            self.event.save(update_fields=["start_date"])
        epoch.assert_not_called()
        self.assertEqual(2, find.call_count)
        self.assertIn(str(self.tournament.id), {c.args[0] for c in bump.call_args_list})

    def test_a_failing_team_list_finder_makes_every_page_stale(self) -> None:
        self.tournament.teams.add(self.team_2)
        with (
            patch.object(store, "bump", side_effect=RuntimeError),
            patch.object(store, "bump_epoch") as epoch,
            self.assertLogs("server.cache", "WARNING"),
        ):
            self.tournament.teams.remove(self.team_2)
        epoch.assert_any_call(Tournament.teams.through._meta.db_table)


class TestOldRowReads(CacheTestCase):
    def test_a_full_save_of_a_person_skips_the_old_row_read(self) -> None:
        info = CommentaryInfo.objects.create(player=self.player, jersey_number=7)
        for row in (self.user, self.person, info):
            row.save()
            self.assertNotIn(_OLD, row.__dict__, row)

    def test_a_full_save_of_a_player_reads_the_old_row(self) -> None:
        self.player.save()
        self.assertIn(_OLD, self.player.__dict__)

    def test_a_partial_save_of_a_person_reads_the_old_row(self) -> None:
        self.user.save(update_fields=["first_name"])
        self.assertIn(_OLD, self.user.__dict__)


class TestUnlinkedTeamPage(CacheTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.loose = Team.objects.create(name="Loose")
        self.url = f"/api/tournament/{self.event.slug}/team/{self.loose.slug}/matches"
        self.assertEqual(200, self.client.get(self.url).status_code)

    def test_a_slug_change_refreshes_it(self) -> None:
        def write() -> None:
            self.loose.slug = "renamed"
            self.loose.save()

        self.client.get(self.url)
        with self.captureOnCommitCallbacks(execute=True):
            write()
        self.assertNotEqual(200, self.client.get(self.url).status_code)

    def test_a_delete_refreshes_it(self) -> None:
        with (
            self.captureOnCommitCallbacks(execute=True),
            patch.object(store, "bump_epoch") as epoch,
        ):
            self.loose.delete()
        epoch.assert_any_call(Team._meta.db_table)

    def test_a_save_that_keeps_the_slug_leaves_pages_cached(self) -> None:
        self.client.get(self.url)
        with self.captureOnCommitCallbacks(execute=True), patch.object(store, "bump_epoch") as e:
            self.loose.save()
        e.assert_not_called()

    def old_slug_page(self) -> str:
        """A merged team's slug leading to team_1, whose matches its page now caches."""
        self.redirect = TeamSlugRedirect.objects.create(slug="gone", team=self.team_1)
        url = f"/api/tournament/{self.event.slug}/team/gone/matches"
        self.assertNotEqual([], self.client.get(url).json())
        return url

    def test_a_redirect_that_moves_refreshes_the_old_slugs_page(self) -> None:
        url = self.old_slug_page()
        with self.captureOnCommitCallbacks(execute=True):
            self.redirect.team = self.loose
            self.redirect.save()
        self.assertEqual([], self.client.get(url).json())

    def test_a_new_team_taking_a_redirected_slug_refreshes_its_page(self) -> None:
        url = self.old_slug_page()
        with self.captureOnCommitCallbacks(execute=True):
            Team.objects.create(name="Gone")
        self.assertEqual([], self.client.get(url).json())


class TestMatchMovedBetweenTournaments(CacheTestCase):
    def test_a_move_refreshes_the_old_tournament_and_drops_the_match_lookup(self) -> None:
        other = Tournament.objects.create(event=create_event("Other Open"))
        old_matches = self.pages["id"]
        match_url = self.pages["match"]
        self.client.get(old_matches)
        self.client.get(match_url)
        with self.captureOnCommitCallbacks(execute=True):
            self.match.tournament = other
            self.match.save()
        self.assertGreater(self.count_queries(old_matches), 0)
        self.assertIsNone(store.match_tournament(str(self.match.id), lambda: None))

    def test_a_save_that_keeps_the_tournament_keeps_the_lookup(self) -> None:
        self.client.get(self.pages["match"])
        with self.captureOnCommitCallbacks(execute=True):
            self.match.save()
        self.assertEqual(
            str(self.tournament.id), store.match_tournament(str(self.match.id), lambda: None)
        )


class TestStageRowMovedBetweenTournaments(CacheTestCase):
    def make_row(self, model: Any) -> Any:
        fields = {f.name for f in model._meta.concrete_fields}
        match = self.make_match()
        MatchStats.objects.filter(match=match).delete()
        values = {
            "sequence_number": 9,
            "name": "Z",
            "initial_seeding": {},
            "current_seeding": {},
            "results": {},
            "num_rounds": 1,
            "match": match,
            "initial_possession": self.team_1,
            "current_possession": self.team_1,
        }
        return model.objects.create(
            tournament=self.tournament, **{k: v for k, v in values.items() if k in fields}
        )

    def test_a_move_refreshes_both_tournaments(self) -> None:
        other = Tournament.objects.create(event=create_event("Other Open"))
        for model in OWN:
            with self.subTest(model=model.__name__):
                row = self.make_row(model)
                row.tournament = other
                with (
                    self.captureOnCommitCallbacks(execute=True),
                    patch.object(store, "bump") as bump,
                ):
                    row.save()
                bumped = {c.args[0] for c in bump.call_args_list}
                self.assertLessEqual({str(self.tournament.id), str(other.id)}, bumped)

    def test_a_save_of_other_fields_does_not_read_the_old_row(self) -> None:
        row = self.make_row(Pool)
        row.name = "B"
        with CaptureQueriesContext(connection) as queries:
            row.save(update_fields=["name"])
        self.assertFalse([q for q in queries.captured_queries if "SELECT" in q["sql"]])


class TestEventSaveReadsTheOldRowOnce(CacheTestCase):
    def test_a_full_save_selects_the_event_once(self) -> None:
        with CaptureQueriesContext(connection) as queries:
            self.event.save()
        selects = [q for q in queries.captured_queries if q["sql"].startswith("SELECT")]
        self.assertEqual(1, len([q for q in selects if "server_event" in q["sql"]]))


class TestFinderLegs(CacheTestCase):
    def assert_fresh_after(self, url: str, write: Callable[[], Any]) -> None:
        self.client.get(url)
        self.assertEqual(0, self.count_queries(url))
        with self.captureOnCommitCallbacks(execute=True):
            write()
        self.assertGreater(self.count_queries(url), 0)

    def test_a_uc_person_edit_refreshes_the_v1_roster_they_are_registered_in(self) -> None:
        person = UCPerson.objects.create(email="walker@example.com", slug="walker")
        UCRegistration.objects.create(
            event=self.event, team=self.team_1, person=person, roles=["player"]
        )
        url = f"/api/v1/tournament/{self.event.slug}/team/{self.team_1.slug}/roster"

        def write() -> None:
            person.first_name = "Renamed"
            person.save()

        self.assert_fresh_after(url, write)

    def test_a_rename_refreshes_the_v1_roster_of_a_team_only_the_central_lists(self) -> None:
        team = Team.objects.create(name="Central Only")
        person = UCPerson.objects.create(email="c@example.com", slug="central")
        UCRegistration.objects.create(event=self.event, team=team, person=person, roles=["player"])
        url = f"/api/v1/tournament/{self.event.slug}/team/{team.slug}/roster"

        def write() -> None:
            team.name = "Renamed Central"
            team.save()

        self.assert_fresh_after(url, write)

    def test_a_partial_team_rename_refreshes_the_tournament(self) -> None:
        team = Team.objects.create(name="Part Timers")
        self.tournament.partial_teams.add(team)

        def write() -> None:
            team.name = "Renamed"
            team.save()

        self.assert_fresh_after(self.pages["query id"], write)

    def test_a_player_only_in_match_event_players_refreshes_the_stats(self) -> None:
        player = self.make_player()
        event = MatchEvent.objects.create(
            stats=self.match.stats, team=self.team_1, type=MatchEvent.EventType.SCORE
        )
        event.players.add(player)

        def write() -> None:
            player.user.last_name = "Renamed"
            player.user.save()

        self.assert_fresh_after(f"/api/match/{self.match.id}/stats", write)

    def test_a_series_edit_refreshes_its_tournaments(self) -> None:
        series = make_series(None)
        self.event.series = series
        self.event.save()

        def write() -> None:
            series.name = "Renamed"
            series.save()

        self.assert_fresh_after(self.pages["query id"], write)


class TestUCRegistrationMoved(CacheTestCase):
    def test_a_move_refreshes_the_old_event_s_tournament(self) -> None:
        other = Tournament.objects.create(event=create_event("Other Open"))
        row = UCRegistration.objects.create(
            event=self.event, team=self.team_1, person=self.person, roles=["player"]
        )
        url = self.pages["id"]
        self.client.get(url)
        row.event = other.event
        with self.captureOnCommitCallbacks(execute=True):
            row.save()
        self.assertGreater(self.count_queries(url), 0)


class TestRosterPointsFresh(CacheTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.url = f"/api/v2/tournament/{self.event.slug}/team/{self.team_1.slug}/roster-points"
        self.past = create_event("Past")
        before = self.event.start_date - datetime.timedelta(days=10)
        Event.objects.filter(pk=self.past.pk).update(start_date=before, end_date=before)
        self.past.refresh_from_db()
        self.player = self.make_player()
        Registration.objects.create(event=self.event, team=self.team_1, player=self.player)
        self.earlier = Registration.objects.create(
            event=self.past, team=self.team_2, player=self.player, points=10
        )

    def assert_fresh_after(self, write: Callable[[], Any]) -> None:
        self.client.get(self.url)
        self.assertEqual(0, self.count_queries(self.url))
        with self.captureOnCommitCallbacks(execute=True):
            write()
        self.assertGreater(self.count_queries(self.url), 0)

    def test_an_earlier_registrations_points_refresh_it(self) -> None:
        def write() -> None:
            self.earlier.points = 20
            self.earlier.save()

        self.assert_fresh_after(write)

    def test_an_earlier_registrations_points_going_to_none_refresh_it(self) -> None:
        def write() -> None:
            self.earlier.points = None
            self.earlier.save()

        self.assert_fresh_after(write)

    def test_a_new_earlier_registration_with_points_refreshes_it(self) -> None:
        other = Event.objects.get(pk=self.past.pk)
        other.pk, other.slug = None, "other-past"
        other.title = "Other past"
        other.save()

        def write() -> None:
            Registration.objects.create(
                event=other, team=self.team_2, player=self.player, points=30
            )

        self.assert_fresh_after(write)

    def test_deleting_an_earlier_registration_refreshes_it(self) -> None:
        self.assert_fresh_after(self.earlier.delete)

    def test_moving_a_registration_to_a_later_event_refreshes_it(self) -> None:
        later = create_event("Later")
        Event.objects.filter(pk=later.pk).update(
            start_date=self.event.end_date + datetime.timedelta(days=5),
            end_date=self.event.end_date + datetime.timedelta(days=6),
        )

        def write() -> None:
            self.earlier.event_id = later.pk
            self.earlier.save()

        self.assert_fresh_after(write)

    def test_an_earlier_events_dates_refresh_it(self) -> None:
        def write() -> None:
            self.past.end_date = self.event.end_date + datetime.timedelta(days=3)
            self.past.save()

        self.assert_fresh_after(write)


class TestFinderQueries(CacheTestCase):
    """Each finder asks small questions: a Postgres can't use an index across an OR of tables."""

    def rows(self) -> dict[type[Model], Any]:
        player = self.make_player()
        match = self.match
        for slot in (match.spirit_score_team_1, match.self_spirit_score_team_2):
            assert slot is not None  # noqa: S101 - make_match fills every relation
            slot.mvp_v2, slot.mvp = player, self.person
            slot.save()
        entered = match.suggested_score_team_1
        assert entered is not None  # noqa: S101 - make_match fills every relation
        entered.entered_by = player
        entered.save()
        player.ultimate_central_id = self.person.id
        player.save()
        UCRegistration.objects.create(
            event=self.event, team=self.team_1, person=self.person, roles=["player"]
        )
        registration = Registration.objects.create(
            event=self.event, team=self.team_1, player=player, points=5
        )
        player.__dict__[_OLD] = {"ultimate_central_id": self.person.id + 1}
        event = MatchEvent.objects.create(
            stats=match.stats, team=self.team_1, type=MatchEvent.EventType.SCORE, scored_by=player
        )
        event.players.add(player)
        self.make_match()  # A second match in the tournament repeats its ids.
        info = CommentaryInfo(player=player)
        stub: dict[type[Model], Any] = {
            m: m(pk=1)
            for m in (
                Series,
                PaymentAccount,
                Squad,
                InternationalEvent,
                SquadMember,
                Season,
                Partner,
                TeamSlugRedirect,
            )
        }
        return {
            **stub,
            Tournament: self.tournament,
            Event: self.event,
            Match: match,
            MatchEvent: event,
            MatchScore: entered,
            SpiritScore: match.spirit_score_team_1,
            Registration: registration,
            UCRegistration: UCRegistration(event_id=self.event.id),
            Team: self.team_1,
            Player: player,
            User: player.user,
            CommentaryInfo: info,
            UCPerson: self.person,
            TournamentPartner: TournamentPartner(pk=1, tournament_id=self.tournament.id),
            Video: Video(pk=1, tournament_id=self.tournament.id),
            VideoLink: VideoLink(pk=1, match_id=match.id),
            **{m: m(pk=1, tournament_id=self.tournament.id) for m in OWN},
        }

    def captured(self) -> tuple[list[str], dict[type[Model], list[object]]]:
        rows = self.rows()
        self.assertEqual(set(_FINDERS), set(rows), "Give each new finder a row here")
        found: dict[type[Model], list[object]] = {}
        with CaptureQueriesContext(connection) as queries:
            for model, row in rows.items():
                result = _FINDERS[model](row)
                found[model] = [] if result is EVERYTHING else list(result)
        return [q["sql"] for q in queries.captured_queries], found

    def test_no_finder_query_ors_the_columns_of_different_tables(self) -> None:
        sqls, _ = self.captured()
        self.assertGreater(len(sqls), 20)
        self.assertEqual([], [(g, q) for q in sqls for g in cross_table_ors(q)])

    def test_the_roster_points_and_old_central_id_legs_run(self) -> None:
        sqls, _ = self.captured()
        self.assertTrue([q for q in sqls if '"start_date" >' in q])
        self.assertTrue([q for q in sqls if f'"person_id" = {self.person.id + 1}' in q])

    def test_the_check_sees_an_or_across_a_join(self) -> None:
        player = self.make_player()
        crossing = MatchEvent.objects.filter(Q(players=player) | Q(scored_by=player))
        self.assertTrue(cross_table_ors(str(crossing.query)))
        self.assertFalse(cross_table_ors(str(MatchEvent.objects.filter(team=1).query)))

    def test_every_finder_leg_that_names_scopes_is_distinct(self) -> None:
        sqls, _ = self.captured()
        for sql in sqls:
            if not re.search(r'FROM "server_(event|player)"', sql):  # Not scopes.
                self.assertTrue(sql.startswith("SELECT DISTINCT"), sql)


class TestPersonScopes(CacheTestCase):
    """Each way a player shows on a tournament's pages is found by the person finder."""

    def found(self, player: Player) -> set[object]:
        return set(_FINDERS[Player](Player.objects.get(pk=player.pk)))

    def test_every_event_slot_that_names_a_player_finds_the_tournament(self) -> None:
        for slot in ("assisted_by", "block_by", "drop_by", "throwaway_by"):
            with self.subTest(slot):
                player = self.make_player()
                MatchEvent.objects.create(
                    stats=self.match.stats,
                    team=self.team_1,
                    type=MatchEvent.EventType.SCORE,
                    **{slot: player},
                )
                self.assertIn(self.tournament.pk, self.found(player))

    def test_a_spirit_msp_finds_the_tournament(self) -> None:
        player = self.make_player()
        spirit = self.match.spirit_score_team_2
        assert spirit is not None  # noqa: S101 - make_match fills every relation
        spirit.msp_v2 = player
        spirit.save()
        self.assertIn(self.tournament.pk, self.found(player))

    def test_a_player_with_no_registrations_still_has_their_own_profile(self) -> None:
        player = self.make_player()
        self.assertEqual({f"p{player.pk}"}, self.found(player))
