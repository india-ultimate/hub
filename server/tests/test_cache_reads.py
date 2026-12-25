"""Every table a cached page reads is watched, and a hit is what a render gives."""

import datetime
import re
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from server.cache import invalidation, net, routes
from server.core.models import CommentaryInfo, Team, User
from server.national_teams.models import InternationalEvent, Squad, SquadMember
from server.registration.models import RosterEntry
from server.tests.test_cache_store import CacheTestCase
from server.tournament.models import MatchEvent, Registration

# Tables a cached page reads that no write can change in what it shows.
UNWATCHED_OK: dict[str, str] = {}

SERVER = Path(__file__).resolve().parents[1]
TABLE = re.compile(r'\b(?:FROM|JOIN)\s+"?(\w+)"?', re.I)


class TestCacheReads(CacheTestCase):
    maxDiff = None

    def setUp(self) -> None:
        super().setUp()
        self.team_1.category = Team.CategoryTypes.STATE
        self.team_1.save()
        player = self.make_player()
        Registration.objects.create(event=self.event, team=self.team_1, player=player, points=5)
        CommentaryInfo.objects.create(
            player=player,
            jersey_number=7,
            ultimate_origin="",
            ultimate_attraction="",
            ultimate_fav_role="",
            ultimate_fav_exp="",
            interests="",
            fun_fact="",
        )
        squad = Squad.objects.create(
            event=InternationalEvent.objects.create(
                name="WUCC", slug="wucc", start_date=datetime.date(2026, 8, 1), surface="Grass"
            ),
            division=Squad.Division.OPEN,
            age=Squad.Age.OPEN,
        )
        SquadMember.objects.create(
            squad=squad, name="Member", player=player, status=SquadMember.Status.LINKED
        )
        RosterEntry.objects.create(event=self.event, team=self.team_1, player=self.make_player())
        MatchEvent.objects.create(
            stats=self.match.stats,
            team=self.team_1,
            started_on=MatchEvent.Mode.OFFENSE,
            type=MatchEvent.EventType.SCORE,
            scored_by=player,
            assisted_by=self.make_player(),
        )
        t, slug, team = self.tournament.id, self.event.slug, self.team_1.slug
        self.urls = {
            "api/tournaments": "/api/tournaments",
            "api/tournaments/public": "/api/tournaments/public",
            "api/tournament": f"/api/tournament?id={t}",
            "api/tournament/pools": f"/api/tournament/pools?id={t}",
            "api/tournament/cross-pool": f"/api/tournament/cross-pool?id={t}",
            "api/tournament/brackets": f"/api/tournament/brackets?id={t}",
            "api/tournament/position-pools": f"/api/tournament/position-pools?id={t}",
            "api/tournament/swiss-rounds": f"/api/tournament/swiss-rounds?id={t}",
            "api/tournament/<tournament_id>/matches": f"/api/tournament/{t}/matches",
            "api/tournament/<tournament_id>/fields": f"/api/tournament/{t}/fields",
            "api/tournament/slug/<slug>/matches": f"/api/tournament/slug/{slug}/matches",
            "api/tournament/slug/<slug>/fields": f"/api/tournament/slug/{slug}/fields",
            "api/tournament/slug/<slug>/videos": f"/api/tournament/slug/{slug}/videos",
            "api/tournament/<tournament_slug>/team/<team_slug>/matches": (
                f"/api/tournament/{slug}/team/{team}/matches"
            ),
            "api/tournament/<tournament_slug>/leaderboard": f"/api/tournament/{slug}/leaderboard",
            "api/v1/tournament/<tournament_slug>/team/<team_slug>/roster": (
                f"/api/v1/tournament/{slug}/team/{team}/roster"
            ),
            "api/v2/tournament/<tournament_slug>/team/<team_slug>/roster": (
                f"/api/v2/tournament/{slug}/team/{team}/roster"
            ),
            "api/v2/tournament/<tournament_slug>/team/<team_slug>/roster-points": (
                f"/api/v2/tournament/{slug}/team/{team}/roster-points"
            ),
            "api/match/<match_id>": f"/api/match/{self.match.id}",
            "api/match/<match_id>/stats": f"/api/match/{self.match.id}/stats",
            "api/player-profile/<slug>": f"/api/player-profile/{player.slug}",
        }

    def render(self, url: str) -> Any:
        response = self.client.get(url)
        self.assertEqual(200, response.status_code, f"{url}: {response.content[:200]!r}")
        return response

    def test_every_route_has_a_url(self) -> None:
        self.assertEqual(set(routes.ROUTES), set(self.urls))

    def test_every_table_a_cached_page_reads_is_watched(self) -> None:
        watched_tables = net.watched_tables() | set(UNWATCHED_OK)
        missing = {}
        for route, url in self.urls.items():
            cache.clear()
            with CaptureQueriesContext(connection) as queries:
                self.render(url)
            read = {t.lower() for q in queries.captured_queries for t in TABLE.findall(q["sql"])}
            if read - watched_tables:
                missing[route] = sorted(read - watched_tables)
        self.assertEqual({}, missing)

    def test_no_cached_page_reads_a_many_to_many_table_the_net_ignores(self) -> None:
        ignored = {
            f.remote_field.through._meta.db_table  # type: ignore[union-attr]
            for model in invalidation.watched_models()
            for f in model._meta.many_to_many
        } - net.watched_tables()
        self.assertTrue(ignored)
        for url in self.urls.values():
            cache.clear()
            with CaptureQueriesContext(connection) as queries:
                self.render(url)
            read = {t.lower() for q in queries.captured_queries for t in TABLE.findall(q["sql"])}
            self.assertEqual(set(), read & ignored, url)

    def test_no_cached_page_reads_the_time_of_day(self) -> None:
        real = timezone.now
        callers: list[str] = []

        def recorder() -> Any:
            path = Path(sys._getframe(1).f_code.co_filename).resolve()
            if SERVER in path.parents and (SERVER / "tests") not in path.parents:
                callers.append(f"{path.relative_to(SERVER)}:{sys._getframe(1).f_lineno}")
            return real()

        patches = [patch.object(timezone, "now", recorder)]
        patches += [
            patch.object(module, "now", recorder)
            for name, module in list(sys.modules.items())
            if name.startswith("server.") and getattr(module, "now", None) is real
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for url in self.urls.values():
            cache.clear()
            self.render(url)
        self.assertEqual([], callers)

    def test_hit_is_byte_identical_to_a_fresh_render(self) -> None:
        for url in self.urls.values():
            cache.clear()
            miss = self.render(url)
            self.assertEqual(0, self.get_counting(url)[1], url)
            hit = self.render(url)
            self.assertEqual(miss.content, hit.content, url)
            self.assertEqual(miss["Content-Type"], hit["Content-Type"], url)

    def test_logged_in_and_anonymous_bodies_match(self) -> None:
        anonymous = {}
        for route, url in self.urls.items():
            cache.clear()
            anonymous[route] = self.render(url).content
        staff = User.objects.create_user("staff@example.com", "staff@example.com", "pw")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        director = User.objects.create_user("dir@example.com", "dir@example.com", "pw")
        self.tournament.directors.add(director)
        admin = User.objects.create_user("admin@example.com", "admin@example.com", "pw")
        self.team_1.admins.add(admin)
        rostered = Registration.objects.filter(event=self.event).first()
        assert rostered is not None  # noqa: S101
        viewers = {"staff": staff, "director": director, "admin": admin}
        viewers["player"] = rostered.player.user
        for who, user in viewers.items():
            self.client.force_login(user)
            for route, url in self.urls.items():
                cache.clear()
                self.assertEqual(anonymous[route], self.render(url).content, f"{who} {route}")
        self.login()
        for route, url in self.urls.items():
            cache.clear()
            self.assertEqual(anonymous[route], self.render(url).content, route)
