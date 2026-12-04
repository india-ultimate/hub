import datetime
from typing import Any

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from server.accreditation.models import Accreditation
from server.calendars.ics import render
from server.calendars.items import Item, followed_matches, merge, personal_items, public_items
from server.calendars.models import CalendarFeed
from server.core.models import CollegeId, Guardianship, Player, Team, User
from server.duplicates.players.merge import merge_accounts
from server.election.models import Election
from server.season.models import Season
from server.series.models import Series, SeriesRosterInvitation
from server.subscription.models import Subscription
from server.tournament.models import (
    Event,
    EventRosterInvitation,
    Match,
    MatchStats,
    Registration,
    Tournament,
    TournamentField,
)
from server.utils import today


class TestFeedToken(TestCase):
    def make_account(self, username: str) -> User:
        user = User.objects.create(username=username, email=username)
        Player.objects.create(
            user=user,
            date_of_birth=datetime.date(1995, 6, 15),
            gender=Player.GenderTypes.MALE,
            match_up=Player.MatchupTypes.MALE,
            city="Bengaluru",
        )
        return user

    def test_for_user_creates_once(self) -> None:
        user = self.make_account("a@x.com")
        first = CalendarFeed.for_user(user)
        self.assertEqual(CalendarFeed.for_user(user).token, first.token)
        self.assertGreaterEqual(len(first.token), 32)

    def test_reset_changes_token(self) -> None:
        user = self.make_account("a@x.com")
        old = CalendarFeed.for_user(user).token
        new = CalendarFeed.reset(user).token
        self.assertNotEqual(old, new)
        self.assertFalse(CalendarFeed.objects.filter(token=old).exists())
        self.assertEqual(CalendarFeed.objects.filter(user=user).count(), 1)

    def test_merge_drops_absorbed_feed(self) -> None:
        keeper = self.make_account("keeper@x.com")
        absorbed = self.make_account("absorbed@x.com")
        kept = CalendarFeed.for_user(keeper).token
        CalendarFeed.for_user(absorbed)
        merge_accounts(keeper, [absorbed], actor=keeper, dry_run=False)
        self.assertEqual(list(CalendarFeed.objects.values_list("token", flat=True)), [kept])

    def test_merge_does_not_hand_the_absorbed_token_to_the_survivor(self) -> None:
        keeper = self.make_account("keeper@x.com")
        absorbed = self.make_account("absorbed@x.com")
        CalendarFeed.for_user(absorbed)
        merge_accounts(keeper, [absorbed], actor=keeper, dry_run=False)
        self.assertFalse(CalendarFeed.objects.exists())


MAX_OCTETS = 75
NINE_AM = datetime.datetime.fromisoformat("2026-12-04T09:00")
QUARTER_PAST_TEN = datetime.datetime.fromisoformat("2026-12-04T10:15")


def make_item(
    title: str = "Pool A",
    start: datetime.date = NINE_AM,
    end: datetime.date | None = QUARTER_PAST_TEN,
    wall_clock: bool = True,
) -> Item:
    return Item("match-1", "match", title, start, end, wall_clock, "/match/1")


class TestIcs(SimpleTestCase):
    def lines(self, *items: Item) -> list[str]:
        out = render(list(items), "Hub")
        self.assertTrue(out.endswith("\r\n"))
        return out.split("\r\n")

    def test_match_keeps_india_wall_time(self) -> None:
        lines = self.lines(make_item())
        self.assertIn("DTSTART;TZID=Asia/Kolkata:20261204T090000", lines)
        self.assertIn("DTEND;TZID=Asia/Kolkata:20261204T101500", lines)
        self.assertIn("X-WR-TIMEZONE:Asia/Kolkata", lines)
        self.assertIn("TZOFFSETFROM:+0530", lines)
        self.assertIn("UID:match-1@indiaultimate.org", lines)
        self.assertIn("URL:http://localhost:3000/match/1", lines)

    def test_late_match_stays_on_its_day(self) -> None:
        item = make_item(start=datetime.datetime.fromisoformat("2026-12-04T23:30"), end=None)
        self.assertIn("DTSTART;TZID=Asia/Kolkata:20261204T233000", self.lines(item))

    def test_election_is_utc(self) -> None:
        start = datetime.datetime(2026, 12, 4, 3, 30, tzinfo=datetime.UTC)
        item = make_item(start=start, end=None, wall_clock=False)
        self.assertIn("DTSTART:20261204T033000Z", self.lines(item))

    def test_all_day_end_is_exclusive(self) -> None:
        item = make_item(start=datetime.date(2026, 12, 4), end=datetime.date(2026, 12, 6))
        lines = self.lines(item)
        self.assertIn("DTSTART;VALUE=DATE:20261204", lines)
        self.assertIn("DTEND;VALUE=DATE:20261207", lines)

    def test_escapes_and_folds(self) -> None:
        lines = self.lines(make_item(title="A, B; C\\D\nE"))
        self.assertIn("SUMMARY:A\\, B\\; C\\\\D\\nE", lines)
        out = render([make_item(title="த" * 200)], "Hub")
        physical = out.encode().split(b"\r\n")
        self.assertTrue(all(len(line) <= MAX_OCTETS for line in physical))
        self.assertIn("த" * 200, out.replace("\r\n ", ""))

    def test_uid_is_stable(self) -> None:
        def uids() -> list[str]:
            return [x for x in self.lines(make_item()) if x.startswith("UID")]

        self.assertEqual(uids(), uids())


DAY = datetime.date(2026, 12, 4)
DEC = (datetime.date(2026, 12, 1), datetime.date(2026, 12, 31))
NOV = (datetime.date(2026, 11, 1), datetime.date(2026, 11, 30))
WEEK = datetime.timedelta(days=7)
NINE = datetime.datetime(2026, 12, 4, 9, 0, tzinfo=datetime.UTC)


def make_player(email: str, first_name: str = "Asha") -> Player:
    user = User.objects.create(username=email, email=email, first_name=first_name)
    return Player.objects.create(
        user=user,
        date_of_birth=datetime.date(1995, 6, 15),
        gender=Player.GenderTypes.FEMALE,
        match_up=Player.MatchupTypes.FEMALE,
        city="Pune",
    )


def make_event(title: str = "Nationals", **fields: Any) -> Event:
    defaults: dict[str, Any] = {
        "title": title,
        "start_date": DAY,
        "end_date": DAY + datetime.timedelta(days=2),
        "team_registration_start_date": datetime.date(2026, 9, 1),
        "team_registration_end_date": datetime.date(2026, 10, 1),
        "player_registration_start_date": datetime.date(2026, 10, 2),
        "player_registration_end_date": datetime.date(2026, 11, 1),
        "location": "Pune",
    }
    return Event.objects.create(**{**defaults, **fields})


def make_live(event: Event) -> Tournament:
    return Tournament.objects.create(event=event, status=Tournament.Status.LIVE)


def make_match(
    tournament: Tournament, team_1: Team | None, team_2: Team | None, **fields: Any
) -> Match:
    fields = {
        "time": NINE,
        "sequence_number": 1,
        "placeholder_seed_1": 1,
        "placeholder_seed_2": 2,
        **fields,
    }
    return Match.objects.create(tournament=tournament, team_1=team_1, team_2=team_2, **fields)


def make_stats(match: Match, **fields: Any) -> MatchStats:
    assert match.team_1  # noqa: S101
    return MatchStats.objects.create(
        match=match,
        tournament=match.tournament,
        initial_possession=match.team_1,
        current_possession=match.team_1,
        **fields,
    )


def by_kind(items: list[Item], kind: str) -> list[Item]:
    return [i for i in items if i.kind == kind]


class TestItems(TestCase):
    def setUp(self) -> None:
        self.event = make_event()
        self.tournament = make_live(self.event)
        self.alpha = Team.objects.create(name="Alpha")
        self.beta = Team.objects.create(name="Beta")

    def test_draft_tournament_never_appears(self) -> None:
        draft = Tournament.objects.create(event=make_event("Secret"))
        user = make_player("d@x.com").user
        draft.directors.add(user)
        make_match(draft, self.alpha, self.beta)
        self.alpha.admins.add(user)
        everything = [*public_items(*DEC), *personal_items(user, *DEC)]
        self.assertFalse([i for i in everything if "secret" in i.link or i.title == "Secret"])
        self.assertEqual(followed_matches([self.alpha.pk], *DEC), [])

    def test_tournament_spanning_months_in_both_windows(self) -> None:
        event = make_event(
            "Split", start_date=datetime.date(2026, 11, 29), end_date=datetime.date(2026, 12, 1)
        )
        make_live(event)
        for window in (NOV, DEC):
            titles = [i.title for i in by_kind(public_items(*window), "tournament")]
            self.assertIn("Split", titles)
        split = next(i for i in by_kind(public_items(*NOV), "tournament") if i.title == "Split")
        self.assertEqual(split.end, datetime.date(2026, 12, 1))
        self.assertEqual(split.link, f"/tournament/{event.slug}")
        self.assertEqual(split.extra["tournament"]["slug"], event.slug)
        self.assertEqual(split.extra["tournament"]["logo"], "")

    def test_registration_kinds(self) -> None:
        full = make_event(
            "Full",
            team_partial_registration_end_date=DAY,
            team_late_penalty_end_date=DAY,
            player_late_penalty_end_date=DAY,
            team_registration_start_date=DAY,
            team_registration_end_date=DAY,
            player_registration_start_date=DAY,
            player_registration_end_date=DAY,
            start_date=datetime.date(2027, 1, 1),
            end_date=datetime.date(2027, 1, 2),
        )
        make_live(full)
        found = {i.kind: i for i in public_items(DAY, DAY) if i.description == "Full"}
        self.assertEqual(len(found), 7)
        self.assertEqual(found["team_partial_deadline"].title, "Partial-roster deadline")
        self.assertEqual(found["player_late_ends"].title, "Late player entry ends")
        self.assertEqual(found["team_reg_opens"].uid, f"team_reg_opens-{full.pk}")
        for item in found.values():
            self.assertEqual(item.link, f"/tournament/{full.slug}/register/")
        sparse = public_items(datetime.date(2026, 9, 1), datetime.date(2026, 11, 1))
        kinds = sorted(i.kind for i in sparse if i.uid.endswith(f"-{self.event.pk}"))
        self.assertEqual(
            kinds, ["player_reg_closes", "player_reg_opens", "team_reg_closes", "team_reg_opens"]
        )

    def test_election_inactive_hidden(self) -> None:
        first = datetime.datetime(2026, 12, 4, 3, 30, tzinfo=datetime.UTC)
        kwargs: dict[str, Any] = {
            "description": "",
            "start_date": first,
            "end_date": first + datetime.timedelta(days=2),
        }
        live = Election.objects.create(title="Board", **kwargs)
        Election.objects.create(title="Old", is_active=False, **kwargs)
        items = by_kind(public_items(DAY, DAY), "election")
        self.assertEqual([i.title for i in items], ["Board"])
        self.assertFalse(items[0].wall_clock)
        self.assertEqual(items[0].start, first)
        self.assertEqual(items[0].link, f"/election/{live.pk}")
        self.assertEqual(by_kind(public_items(*NOV), "election"), [])

    def test_match_needs_time_and_both_teams(self) -> None:
        user = make_player("m@x.com").user
        self.alpha.admins.add(user)
        make_match(self.tournament, self.alpha, self.beta)
        make_match(self.tournament, self.alpha, self.beta, time=None)
        make_match(self.tournament, self.alpha, None)
        self.assertEqual(len(personal_items(user, *DEC)), 1)

    def test_match_item_shape(self) -> None:
        pitch = TournamentField.objects.create(
            name="Field 1", tournament=self.tournament, location_url="https://maps.example/1"
        )
        match = make_match(
            self.tournament,
            self.alpha,
            self.beta,
            field=pitch,
            status=Match.Status.COMPLETED,
            score_team_1=15,
            score_team_2=12,
        )
        [item] = followed_matches([self.beta.pk], *DEC)
        self.assertEqual(item.uid, f"match-{match.pk}")
        self.assertEqual(item.title, "Alpha vs Beta")
        self.assertEqual(item.location, "Field 1 · Pune")
        self.assertEqual(item.end, NINE + datetime.timedelta(minutes=match.duration_mins))
        self.assertTrue(item.wall_clock)
        self.assertFalse(item.mine)
        self.assertEqual(item.link, f"/tournament/{self.event.slug}/schedule?match={match.pk}")
        detail = item.extra["match"]
        self.assertEqual(detail["score"], [15, 12])
        self.assertEqual(detail["team_1"]["name"], "Alpha")
        self.assertEqual(detail["field"]["location_url"], "https://maps.example/1")

    def test_live_match_carries_its_running_score(self) -> None:
        live = make_match(self.tournament, self.alpha, self.beta)
        make_stats(live, score_team_1=7, score_team_2=6)
        bare = make_match(self.tournament, self.alpha, self.beta, sequence_number=2)
        items = {i.uid: i for i in followed_matches([self.alpha.pk], *DEC)}
        self.assertEqual(
            items[f"match-{live.pk}"].extra["match"]["stats"],
            {"status": MatchStats.Status.FIRST_HALF, "score_team_1": 7, "score_team_2": 6},
        )
        self.assertNotIn("stats", items[f"match-{bare.pk}"].extra["match"])

    def test_late_match_stays_on_its_day(self) -> None:
        late = datetime.datetime(2026, 12, 4, 23, 30, tzinfo=datetime.UTC)
        make_match(self.tournament, self.alpha, self.beta, time=late)
        [item] = followed_matches([self.alpha.pk], DAY, DAY)
        self.assertIsInstance(item.start, datetime.datetime)
        self.assertEqual(f"{item.start:%Y-%m-%dT%H:%M}", "2026-12-04T23:30")
        next_day = DAY + datetime.timedelta(days=1)
        self.assertEqual(followed_matches([self.alpha.pk], next_day, next_day), [])

    def test_my_rostered_and_admin_matches_are_mine(self) -> None:
        player = make_player("p@x.com")
        gamma = Team.objects.create(name="Gamma")
        Registration.objects.create(event=self.event, team=self.alpha, player=player)
        mine = make_match(self.tournament, self.alpha, self.beta)
        gamma.admins.add(player.user)
        admin = make_match(self.tournament, gamma, self.beta)
        items = personal_items(player.user, *DEC)
        self.assertEqual(
            {i.uid for i in items},
            {f"match-{mine.pk}", f"match-{admin.pk}", f"tournament-{self.event.pk}"},
        )
        self.assertTrue(all(i.mine for i in items))

    def test_my_team_is_named_in_my_matches(self) -> None:
        player = make_player("p@x.com")
        Registration.objects.create(event=self.event, team=self.beta, player=player)
        match = make_match(self.tournament, self.alpha, self.beta)
        items = {i.uid: i for i in personal_items(player.user, *DEC)}
        self.assertEqual(items[f"match-{match.pk}"].extra["match"]["my_team"], self.beta.pk)
        self.assertNotIn("my_team", followed_matches([self.alpha.pk], DAY, DAY)[0].extra["match"])

    def test_other_teams_matches_absent(self) -> None:
        player = make_player("p@x.com")
        Registration.objects.create(event=self.event, team=self.alpha, player=player)
        make_match(make_live(make_event("Other")), self.alpha, self.beta)
        make_match(self.tournament, self.beta, Team.objects.create(name="Gamma"))
        kinds = [i.kind for i in personal_items(player.user, *DEC)]
        self.assertEqual(kinds, ["tournament"])

    def test_rostered_tournament_is_mine_after_merge(self) -> None:
        player = make_player("p@x.com")
        Registration.objects.create(event=self.event, team=self.alpha, player=player)
        other = make_live(make_event("Unrelated"))
        merged = merge(public_items(*DEC), personal_items(player.user, *DEC))
        mine = {i.title: i for i in merged if i.kind == "tournament"}
        self.assertTrue(mine[self.event.title].mine)
        self.assertEqual(mine[self.event.title].extra["reason"], "team")
        self.assertNotIn("ward", mine[self.event.title].extra)
        self.assertFalse(mine[other.event.title].mine)

    def test_ward_team_tournament_is_mine_with_ward(self) -> None:
        guardian = make_player("g@x.com", "Meera").user
        ward = make_player("w@x.com", "Asha")
        Guardianship.objects.create(user=guardian, player=ward, relation="MO")
        Registration.objects.create(event=self.event, team=self.alpha, player=ward)
        merged = merge(public_items(*DEC), personal_items(guardian, *DEC))
        [item] = [i for i in merged if i.kind == "tournament"]
        self.assertTrue(item.mine)
        self.assertEqual((item.extra["reason"], item.extra["ward"]), ("team", "Asha"))

    def test_admin_team_tournament_and_role_both_kept(self) -> None:
        user = make_player("p@x.com").user
        self.alpha.admins.add(user)
        Registration.objects.create(
            event=self.event, team=self.alpha, player=make_player("q@x.com")
        )
        self.tournament.directors.add(user)
        merged = merge(public_items(*DEC), personal_items(user, *DEC))
        [item] = [i for i in merged if i.kind == "tournament"]
        self.assertEqual((item.extra["role"], item.extra["reason"]), ("director", "team"))

    def test_directors_and_volunteers(self) -> None:
        director = make_player("d@x.com").user
        volunteer = make_player("v@x.com").user
        self.tournament.directors.add(director)
        self.tournament.volunteers.add(volunteer)
        [one] = personal_items(director, *DEC)
        [two] = personal_items(volunteer, *DEC)
        self.assertEqual((one.extra["role"], two.extra["role"]), ("director", "volunteer"))
        self.assertEqual(one.link, f"/tournament/{self.event.slug}")
        self.assertEqual(one.uid, f"tournament-{self.event.pk}")
        self.assertTrue(one.mine)

    def test_ward_items_carry_ward_name(self) -> None:
        guardian = make_player("g@x.com", "Meera").user
        ward = make_player("w@x.com", "Asha")
        Guardianship.objects.create(user=guardian, player=ward, relation="MO")
        Accreditation.objects.create(
            player=ward,
            level="STD",
            date=datetime.date(2026, 6, 1),
            expiry_date=today() + datetime.timedelta(days=3),
            certificate="c.pdf",
        )
        EventRosterInvitation.objects.create(
            event=self.event,
            from_user=guardian,
            to_player=ward,
            team=self.alpha,
            expires_on=today() + datetime.timedelta(days=3),
        )
        items = {i.kind: i for i in personal_items(guardian, today(), today() + WEEK)}
        accreditation = items["accreditation_expires"]
        self.assertEqual(accreditation.title, "Asha's accreditation expires")
        self.assertEqual(accreditation.extra["ward"], "Asha")
        self.assertEqual(accreditation.link, f"/accreditation/{ward.pk}")
        invite = items["invite_expires"]
        self.assertEqual(invite.title, "Asha's invitation to Alpha expires")
        self.assertEqual(invite.extra["ward"], "Asha")
        self.assertEqual(invite.link, f"/tournament/{self.event.slug}")

    def test_series_invitation_and_rsvp(self) -> None:
        me = make_player("me@x.com")
        series = Series.objects.create(
            name="League",
            start_date=DAY,
            end_date=DAY,
            type="MXD",
            category="Club",
            series_roster_max_players=20,
            event_min_players_male=1,
            event_min_players_female=1,
            event_max_players_male=1,
            event_max_players_female=1,
        )
        invite = SeriesRosterInvitation.objects.create(
            series=series,
            from_user=me.user,
            to_player=me,
            team=self.alpha,
            expires_on=DAY,
            rsvp_date=DAY + datetime.timedelta(days=1),
        )
        items = {i.kind: i for i in personal_items(me.user, DAY, DEC[1])}
        self.assertEqual(items["series_rsvp"].title, "RSVP due for Alpha")
        self.assertEqual(items["series_rsvp"].uid, f"series_rsvp-{invite.pk}")
        self.assertEqual(items["series_rsvp"].link, f"/series/{series.slug}")
        self.assertEqual(items["series_invite_expires"].start, DAY)
        self.assertNotIn("ward", items["series_rsvp"].extra)

    def test_user_without_player_profile(self) -> None:
        staff = User.objects.create(username="s@x.com", email="s@x.com", is_staff=True)
        self.assertEqual(personal_items(staff, *DEC), [])

    def test_refunded_membership_hidden(self) -> None:
        player = make_player("p@x.com")
        season = Season.objects.create(
            name="2026-27",
            start_date=today() - datetime.timedelta(days=100),
            end_date=today() + datetime.timedelta(days=100),
        )
        sub = Subscription.objects.create(
            player=player,
            season=season,
            start_date=season.start_date,
            end_date=today() + datetime.timedelta(days=3),
        )
        window = (today(), today() + WEEK)
        self.assertEqual(
            [i.title for i in personal_items(player.user, *window)], ["Your membership ends"]
        )
        sub.refunded_at = datetime.datetime.now(datetime.UTC)
        sub.save()
        self.assertEqual(personal_items(player.user, *window), [])

    def test_invalid_accreditation_hidden(self) -> None:
        player = make_player("p@x.com")
        gone = today() - datetime.timedelta(days=3)
        accreditation = Accreditation.objects.create(
            player=player, level="STD", date=gone, expiry_date=gone, certificate="c.pdf"
        )
        self.assertFalse(accreditation.is_valid)
        window = (gone - WEEK, today() + WEEK)
        self.assertEqual(personal_items(player.user, *window), [])
        accreditation.expiry_date = today() + datetime.timedelta(days=3)
        accreditation.save()
        self.assertEqual(len(personal_items(player.user, *window)), 1)

    def test_removed_college_id_hidden(self) -> None:
        player = make_player("p@x.com")
        soon = today() + datetime.timedelta(days=3)
        card = CollegeId.objects.create(
            player=player, expiry=soon, card_front="a.jpg", card_back="b.jpg"
        )
        window = (today(), today() + WEEK)
        [item] = personal_items(player.user, *window)
        self.assertEqual(item.title, "Your college ID expires")
        self.assertEqual(item.link, f"/college-id/{player.pk}")
        card.images_removed_at = today()
        card.save()
        self.assertEqual(personal_items(player.user, *window), [])

    def test_season_start_in_window(self) -> None:
        Season.objects.create(name="Season 9", start_date=DAY, end_date=datetime.date(2027, 3, 1))
        titles = {i.title for i in public_items(*DEC)}
        self.assertIn("Season 9 starts", titles)
        self.assertNotIn("Season 9 ends", titles)

    def make_ward(self, guardian: User, n: int) -> Player:
        ward = make_player(f"ward{n}@x.com", f"Ward{n}")
        Guardianship.objects.create(user=guardian, player=ward, relation="MO")
        soon = today() + datetime.timedelta(days=3)
        Accreditation.objects.create(
            player=ward, level="STD", date=today(), expiry_date=soon, certificate="c.pdf"
        )
        CollegeId.objects.create(player=ward, expiry=soon, card_front="a.jpg", card_back="b.jpg")
        EventRosterInvitation.objects.create(
            event=self.event, from_user=guardian, to_player=ward, team=self.alpha, expires_on=soon
        )
        return ward

    def test_ward_series_rsvp_and_match_are_marked(self) -> None:
        guardian = make_player("g@x.com", "Meera").user
        ward = self.make_ward(guardian, 1)
        series = Series.objects.create(
            name="League",
            start_date=DAY,
            end_date=DAY,
            type="MXD",
            category="Club",
            series_roster_max_players=20,
            event_min_players_male=1,
            event_min_players_female=1,
            event_max_players_male=1,
            event_max_players_female=1,
        )
        SeriesRosterInvitation.objects.create(
            series=series,
            from_user=guardian,
            to_player=ward,
            team=self.alpha,
            expires_on=DAY,
            rsvp_date=DAY,
        )
        Registration.objects.create(event=self.event, team=self.alpha, player=ward)
        make_match(self.tournament, self.alpha, self.beta)
        items = {i.kind: i for i in personal_items(guardian, DAY, DAY)}
        self.assertEqual(items["series_rsvp"].title, "Ward1's RSVP due for Alpha")
        self.assertEqual(
            items["series_invite_expires"].title, "Ward1's invitation to Alpha expires"
        )
        self.assertEqual(items["match"].title, "Alpha vs Beta")
        self.assertEqual(items["match"].extra["ward"], "Ward1")

    def test_director_item_merges_into_public_tournament(self) -> None:
        director = make_player("d@x.com").user
        self.tournament.directors.add(director)
        public = public_items(*DEC)
        merged = merge(public, personal_items(director, *DEC))
        uid = f"tournament-{self.event.pk}"
        [item] = [i for i in merged if i.uid == uid]
        self.assertTrue(item.mine)
        self.assertEqual(item.link, f"/tournament/{self.event.slug}")
        self.assertEqual(item.extra["role"], "director")
        self.assertEqual(item.extra["tournament"]["slug"], self.event.slug)
        self.assertEqual(len(merged), len({i.uid for i in merged}))
        self.assertEqual(len(merge(personal_items(director, *DEC), public)), len(merged))

    def test_my_match_wins_over_followed_copy(self) -> None:
        user = make_player("p@x.com").user
        self.alpha.admins.add(user)
        later = make_match(self.tournament, self.alpha, self.beta, time=NINE.replace(hour=15))
        make_match(self.tournament, self.alpha, self.beta)
        merged = merge(followed_matches([self.alpha.pk], *DEC), personal_items(user, *DEC))
        self.assertEqual(len(merged), 2)
        self.assertTrue(all(i.mine for i in merged))
        self.assertEqual(merged[-1].uid, f"match-{later.pk}")

    def test_query_count_is_fixed(self) -> None:
        guardian = make_player("p@x.com").user
        self.alpha.admins.add(guardian)
        self.make_ward(guardian, 1)

        def grow(tournaments: int, matches: int) -> None:
            for n in range(tournaments):
                tournament = make_live(make_event(f"Cup {n}"))
                for _ in range(matches):
                    make_match(tournament, self.alpha, self.beta)

        def count() -> int:
            with CaptureQueriesContext(connection) as queries:
                public_items(*DEC)
                personal_items(guardian, *DEC)
                followed_matches([self.alpha.pk], *DEC)
            return len(queries)

        grow(2, 4)
        small = count()
        grow(4, 4)
        self.make_ward(guardian, 2)
        self.make_ward(guardian, 3)
        self.assertEqual(count(), small)
        self.assertEqual(len(personal_items(guardian, *DEC)), 6 * 4 + 3 * 3)


class TestCalendarApi(TestCase):
    def setUp(self) -> None:
        self.event = make_event()
        self.tournament = make_live(self.event)
        self.alpha = Team.objects.create(name="Alpha")
        self.beta = Team.objects.create(name="Beta")
        self.match = make_match(self.tournament, self.alpha, self.beta)

    def get(self, query: str = "from=2026-12-01&to=2026-12-31", **extra: Any) -> Any:
        return self.client.get(f"/api/calendar?{query}", **extra)

    def test_window_over_100_days_is_400(self) -> None:
        self.assertEqual(self.get("from=2026-01-01&to=2026-04-11").status_code, 400)
        self.assertEqual(self.get("from=2026-01-01&to=2026-04-10").status_code, 200)

    def test_from_after_to_is_400(self) -> None:
        self.assertEqual(self.get("from=2026-12-02&to=2026-12-01").status_code, 400)

    def test_bad_date_is_400(self) -> None:
        self.assertEqual(self.get("from=abc&to=2026-12-01").status_code, 400)
        self.assertEqual(self.get("from=2026-12-01&to=2026-13-01").status_code, 400)

    def test_missing_dates_is_400(self) -> None:
        self.assertEqual(self.get("from=2026-12-01").status_code, 400)

    def test_bad_teams_is_400(self) -> None:
        for teams in ("abc", "1,x", "0", "-3", "1.5", "1,,2"):
            with self.subTest(teams=teams):
                self.assertEqual(
                    self.get(f"from=2026-12-01&to=2026-12-31&teams={teams}").status_code, 400
                )

    def test_more_than_12_teams_is_400(self) -> None:
        many = ",".join(str(n) for n in range(1, 14))
        self.assertEqual(self.get(f"from=2026-12-01&to=2026-12-31&teams={many}").status_code, 400)
        twelve = ",".join(str(n) for n in range(1, 13))
        self.assertEqual(self.get(f"from=2026-12-01&to=2026-12-31&teams={twelve}").status_code, 200)

    def test_empty_teams_means_none(self) -> None:
        self.assertEqual(self.get("from=2026-12-01&to=2026-12-31&teams=").status_code, 200)

    def test_calendar_is_never_cached(self) -> None:
        self.assertEqual(self.get()["Cache-Control"], "private, no-store")
        self.client.force_login(make_player("c@x.com").user)
        self.assertEqual(self.get()["Cache-Control"], "private, no-store")

    def test_signed_in_query_count_is_fixed(self) -> None:
        user = make_player("q@x.com").user
        self.alpha.admins.add(user)
        self.client.force_login(user)
        window = "from=2026-12-01&to=2027-03-10"
        query = f"{window}&teams={self.alpha.pk},{self.beta.pk}"

        def grow(tournaments: int, matches: int) -> None:
            for n in range(tournaments):
                tournament = make_live(make_event(f"Cup {n}"))
                for _ in range(matches):
                    make_stats(make_match(tournament, self.alpha, self.beta))

        grow(2, 3)
        with CaptureQueriesContext(connection) as queries:
            small = len(self.get(query).json()["items"])
        grow(4, 4)
        with CaptureQueriesContext(connection) as more:
            large = len(self.get(query).json()["items"])
        self.assertGreater(large, small)
        self.assertEqual(len(more), len(queries))
        with self.assertNumQueries(19):
            self.get(query)

    def test_series_transfer_item_names_its_series(self) -> None:
        Series.objects.create(
            name="League",
            start_date=DAY,
            end_date=DAY,
            type="MXD",
            category="Club",
            series_roster_max_players=20,
            event_min_players_male=1,
            event_min_players_female=1,
            event_max_players_male=1,
            event_max_players_female=1,
            player_transfer_window_start_date=DAY,
            player_transfer_window_end_date=DAY + datetime.timedelta(days=1),
        )
        items = self.get().json()["items"]
        transfer = next(i for i in items if i["kind"] == "series_transfer")
        self.assertEqual(transfer["description"], "League")
        self.assertIsNone(
            next(i for i in items if i["kind"] == "tournament")["description"],
        )

    def test_followed_matches_carry_stats_and_final_score(self) -> None:
        make_stats(self.match, score_team_1=7, score_team_2=6)
        done = make_match(
            self.tournament,
            self.alpha,
            self.beta,
            sequence_number=2,
            status=Match.Status.COMPLETED,
            score_team_1=15,
            score_team_2=12,
        )
        body = self.get(f"from=2026-12-01&to=2026-12-31&teams={self.alpha.pk}").json()
        matches = {i["uid"]: i["extra"]["match"] for i in body["items"] if i["kind"] == "match"}
        live = matches[f"match-{self.match.pk}"]
        self.assertEqual(live["stats"]["score_team_1"], 7)
        self.assertEqual(live["stats"]["score_team_2"], 6)
        self.assertEqual(matches[f"match-{done.pk}"]["score"], [15, 12])
        self.assertNotIn("stats", matches[f"match-{done.pk}"])

    def test_anonymous_gets_public_only(self) -> None:
        body = self.get().json()
        self.assertFalse(body["signed_in"])
        self.assertFalse(body["has_mine"])
        kinds = {i["kind"] for i in body["items"]}
        self.assertIn("tournament", kinds)
        self.assertNotIn("match", kinds)
        tournament = next(i for i in body["items"] if i["kind"] == "tournament")
        self.assertEqual(tournament["start"], "2026-12-04")
        self.assertEqual(tournament["end"], "2026-12-06")
        self.assertTrue(tournament["all_day"])
        self.assertEqual(tournament["extra"]["tournament"]["slug"], self.event.slug)

    def test_signed_in_gets_mine_and_has_mine(self) -> None:
        user = make_player("m@x.com").user
        self.alpha.admins.add(user)
        self.client.force_login(user)
        body = self.get().json()
        self.assertTrue(body["signed_in"])
        self.assertTrue(body["has_mine"])
        match = next(i for i in body["items"] if i["kind"] == "match")
        self.assertTrue(match["mine"])
        self.assertFalse(match["all_day"])
        self.assertEqual(match["start"], "2026-12-04T09:00:00Z")

    def test_followed_teams_param_adds_matches_but_not_drafts(self) -> None:
        draft = Tournament.objects.create(event=make_event("Secret"))
        make_match(draft, self.alpha, self.beta, sequence_number=2)
        body = self.get(f"from=2026-12-01&to=2026-12-31&teams={self.alpha.pk}").json()
        matches = [i for i in body["items"] if i["kind"] == "match"]
        self.assertEqual([m["uid"] for m in matches], [f"match-{self.match.pk}"])
        self.assertFalse(body["has_mine"])

    def test_election_is_real_utc_and_match_keeps_wall_clock(self) -> None:
        make_match(
            self.tournament,
            self.alpha,
            self.beta,
            sequence_number=2,
            time=datetime.datetime(2026, 12, 5, 23, 30, tzinfo=datetime.UTC),
        )
        Election.objects.create(
            title="Board",
            start_date=datetime.datetime(2026, 12, 2, 4, 0, tzinfo=datetime.UTC),
            end_date=datetime.datetime(2026, 12, 3, 4, 0, tzinfo=datetime.UTC),
            is_active=True,
        )
        body = self.get(f"from=2026-12-01&to=2026-12-31&teams={self.alpha.pk}").json()
        starts = {i["kind"]: i["start"] for i in body["items"] if i["kind"] != "tournament"}
        self.assertEqual(starts["election"], "2026-12-02T04:00:00Z")
        late = [i for i in body["items"] if i["kind"] == "match"][-1]
        self.assertEqual(late["start"], "2026-12-05T23:30:00Z")

    def test_no_private_fields(self) -> None:
        player = make_player("secret@example.com")
        self.alpha.admins.add(player.user)
        self.client.force_login(player.user)
        text = self.get().content.decode()
        self.assertNotIn("secret@example.com", text)

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                self.assertFalse({"email", "phone", "date_of_birth"} & node.keys())
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(self.get().json())

    def test_feed_url_then_reset_old_404(self) -> None:
        self.assertEqual(self.client.get("/api/calendar/feed").status_code, 401)
        user = make_player("f@x.com").user
        self.client.force_login(user)
        url = self.client.get("/api/calendar/feed").json()["url"]
        self.assertTrue(url.endswith(".ics"))
        path = url.split("/api/calendar", 1)[1]
        self.assertEqual(self.client.get(f"/api/calendar{path}").status_code, 200)
        fresh = self.client.post("/api/calendar/feed/reset").json()["url"]
        self.assertNotEqual(fresh, url)
        self.assertEqual(self.client.get(f"/api/calendar{path}").status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/calendar{fresh.split('/api/calendar', 1)[1]}").status_code, 200
        )

    def test_private_feed_has_mine_and_tournament_deadlines(self) -> None:
        user = make_player("p@x.com", "Asha").user
        self.alpha.admins.add(user)
        token = CalendarFeed.for_user(user).token
        response = self.client.get(f"/api/calendar/feeds/me/{token}.ics")
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        self.assertEqual(response["Cache-Control"], "private, max-age=900")
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        body = response.content.decode()
        self.assertIn("X-WR-CALNAME:Hub — Asha", body)
        self.assertIn(f"match-{self.match.pk}@indiaultimate.org", body)
        self.assertIn(f"tournament-{self.event.pk}@indiaultimate.org", body)

    def test_inactive_users_token_404(self) -> None:
        user = make_player("gone@x.com").user
        token = CalendarFeed.for_user(user).token
        user.is_active = False
        user.save()
        self.assertEqual(self.client.get(f"/api/calendar/feeds/me/{token}.ics").status_code, 404)

    def test_private_feed_leaves_out_other_peoples_things(self) -> None:
        mine = make_player("mine@x.com").user
        self.alpha.admins.add(mine)
        other = make_player("other@x.com").user
        gamma = Team.objects.create(name="Gamma")
        delta = Team.objects.create(name="Delta")
        gamma.admins.add(other)
        elsewhere = make_live(make_event("Elsewhere"))
        theirs = make_match(elsewhere, gamma, delta)
        directed = make_live(make_event("Directed"))
        directed.directors.add(other)
        stranger = make_match(self.tournament, delta, gamma, sequence_number=2)
        token = CalendarFeed.for_user(mine).token
        body = self.client.get(f"/api/calendar/feeds/me/{token}.ics").content.decode()
        self.assertIn(f"match-{self.match.pk}@", body)
        self.assertIn(f"tournament-{self.event.pk}@", body)
        for leaked in (
            f"match-{theirs.pk}@",
            f"match-{stranger.pk}@",
            f"tournament-{elsewhere.event.pk}@",
            f"tournament-{directed.event.pk}@",
        ):
            self.assertNotIn(leaked, body)

    def test_private_feed_unknown_token_404(self) -> None:
        self.assertEqual(self.client.get("/api/calendar/feeds/me/nope.ics").status_code, 404)

    def test_tournament_feed_has_matches_and_content_type(self) -> None:
        response = self.client.get(f"/api/calendar/feeds/tournament/{self.event.slug}.ics")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/calendar; charset=utf-8")
        self.assertEqual(response["Cache-Control"], "public, max-age=900")
        body = response.content.decode()
        self.assertIn(f"match-{self.match.pk}@indiaultimate.org", body)
        self.assertIn("Nationals", body)

    def test_draft_tournament_feed_404(self) -> None:
        draft = Tournament.objects.create(event=make_event("Secret"))
        self.assertEqual(
            self.client.get(f"/api/calendar/feeds/tournament/{draft.event.slug}.ics").status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/calendar/feeds/tournament/nope.ics").status_code, 404
        )

    def test_all_feed_public_only(self) -> None:
        user = make_player("a@x.com").user
        self.alpha.admins.add(user)
        self.client.force_login(user)
        response = self.client.get("/api/calendar/feeds/all.ics")
        self.assertEqual(response["Cache-Control"], "public, max-age=900")
        body = response.content.decode()
        self.assertIn("X-WR-CALNAME:India Ultimate Hub", body)
        self.assertIn(f"tournament-{self.event.pk}@indiaultimate.org", body)
        self.assertNotIn("match-", body)
