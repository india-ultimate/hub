import datetime
from contextlib import ExitStack

import pytest
from django.utils.timezone import now
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.national_teams.models import InternationalEvent, Squad, SquadMember
from server.season.models import Season
from server.tests import test_ui
from server.tests.base import create_event, create_player
from server.tests.localserver import APP_URL, running_test_server
from server.tournament.models import (
    Match,
    MatchEvent,
    MatchScore,
    MatchStats,
    Registration,
    SpiritScore,
    Tournament,
)
from server.utils import today

PIXEL = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="


@pytest.mark.django_db(transaction=True)
class TestPlayerProfileIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def setUp(self, masterqa_mode: bool = False) -> None:
        super().setUp()
        user = User.objects.create(username="ananya", first_name="Ananya", last_name="Rao")
        self.player = create_player(user)
        self.player.gender = "F"
        self.player.match_up = "F"
        self.player.save()
        self.pirates = Team.objects.create(name="Pune Pirates")
        self.crabs = Team.objects.create(name="Sand Crabs")
        self.older = self.make_tournament("Goa Beach Hat", 30, self.crabs)
        self.newer = self.make_tournament("Pune Open", 60, self.pirates)
        self.newer.current_seeding = {"3": self.pirates.id}
        self.newer.save()
        self.add_stats(self.newer)
        day = today()
        self.season = Season.objects.create(
            name="Now",
            start_date=day - datetime.timedelta(days=100),
            end_date=day + datetime.timedelta(days=200),
        )
        self.label = f"{self.season.start_date.year}\u2013{str(self.season.end_date.year)[-2:]}"

    def make_tournament(
        self, title: str, days: int, team: Team, role: str = "DFLT", status: str = "COM"
    ) -> Tournament:
        event = create_event(title)
        event.start_date = today() + datetime.timedelta(days=days)
        event.end_date = event.start_date + datetime.timedelta(days=2)
        event.save()
        tournament = Tournament.objects.create(event=event, status=status)
        Registration.objects.create(event=event, team=team, player=self.player, role=role)
        return tournament

    def add_stats(self, tournament: Tournament) -> None:
        spirit = SpiritScore.objects.create(
            rules=2,
            fouls=2,
            fair=2,
            positive=2,
            communication=2,
            total=10,
            mvp_v2=self.player,
            msp_v2=self.player,
        )
        match = Match.objects.create(
            tournament=tournament,
            sequence_number=1,
            time=now(),
            team_1=self.pirates,
            team_2=self.crabs,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
            spirit_score_team_1=spirit,
            spirit_score_team_2=SpiritScore.objects.create(
                rules=2, fouls=2, fair=2, positive=2, communication=2, total=10
            ),
            self_spirit_score_team_1=SpiritScore.objects.create(
                rules=2, fouls=2, fair=2, positive=2, communication=2, total=10
            ),
        )
        MatchStats.objects.create(
            match=match,
            tournament=tournament,
            initial_possession=self.pirates,
            current_possession=self.crabs,
        )

    def test_profile_shows_history(self) -> None:
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text("Ananya Rao", "h1")
        self.assert_text("2 tournaments · 2 teams")
        for tile in ("mvp", "msp"):
            self.assert_text(tile.upper(), f'[data-tile="{tile}"]')
            self.assertEqual(self.get_text(f'[data-tile="{tile}"] div:first-child'), "1")
        self.assert_text("3rd")
        self.assertEqual(self.get_text("body").count("Stats not tracked at this tournament"), 1)
        self.assertNotIn("since", self.get_text("body").lower())

    def test_singular_chip_and_no_logo_element(self) -> None:
        MatchEvent.objects.create(
            stats=MatchStats.objects.get(tournament=self.newer),
            team=self.pirates,
            type="BL",
            block_by=self.player,
        )
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text("Female matching")
        card = 'article:contains("Pune Open")'
        self.assert_text("1 block", card)
        self.assertNotIn("1 blocks", self.get_text(card))
        self.assert_element_absent(f"{card} [data-logo]")

    def test_tournament_logo_renders_when_set(self) -> None:
        self.older.logo_light = "tournament_logos/goa.png"
        self.older.save()
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_element('article:contains("Goa Beach Hat") img[data-logo="light"]')

    def test_team_logo_or_initials_on_cards(self) -> None:
        self.pirates.image = "team_logos/pirates.png"
        self.pirates.save()
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text("PP", 'article:contains("Pune Open") a[href*="/team/"]')
        self.assert_element_absent('article:contains("Pune Open") a[href*="/team/"] img')
        self.assert_text("SC", 'article:contains("Goa Beach Hat") a[href*="/team/"]')

    def test_team_logo_renders_when_it_loads(self) -> None:
        self.pirates.image = ""
        self.pirates.image_url = PIXEL
        self.pirates.save()
        self.open(f"{APP_URL}/player/{self.player.slug}")
        logo = 'article:contains("Pune Open") a[href*="/team/"] img'
        self.assert_element(logo)
        width = self.execute_script(
            "const a = [...document.querySelectorAll('article')]"
            ".find(el => el.textContent.includes('Pune Open'));"
            "return a.querySelector('a[href*=\"/team/\"] img').naturalWidth"
        )
        self.assertGreater(width, 0)

    def test_direct_visit_shows_breadcrumbs(self) -> None:
        url = f"{APP_URL}/player/{self.player.slug}"
        self.open(url)
        self.assert_element('nav[aria-label="Breadcrumb"]')
        self.assert_element_absent("[data-back-pill]")
        self.refresh()
        self.assert_text("Ananya Rao", "h1")
        self.assert_text("Pune Open")

    def test_back_pill_when_arriving_from_a_page(self) -> None:
        self.open(f"{APP_URL}/tournaments")
        self.execute_script(
            "history.pushState({from: {label: 'Pune Open · Leaderboard',"
            f" tournamentSlug: '{self.newer.event.slug}'}}}}, '', '/player/{self.player.slug}');"
            "dispatchEvent(new PopStateEvent('popstate'))"
        )
        self.assert_text("Pune Open · Leaderboard", "[data-back-pill]")
        self.assert_element_absent('nav[aria-label="Breadcrumb"]')
        self.assert_text("AT PUNE OPEN")

    def test_unknown_slug_not_found(self) -> None:
        self.open(f"{APP_URL}/player/nobody")
        self.assert_text("We couldn't find that player")

    def open_with_state(self, label: str, tournament: Tournament | None = None) -> None:
        self.open(f"{APP_URL}/tournaments")
        slug = f"'{tournament.event.slug}'" if tournament else "undefined"
        self.execute_script(
            f"history.pushState({{from: {{label: '{label}', tournamentSlug: {slug}}}}}, '',"
            f" '/player/{self.player.slug}'); dispatchEvent(new PopStateEvent('popstate'))"
        )

    def test_pinned_card_is_not_repeated(self) -> None:
        self.open_with_state("Pune Open · Leaderboard", self.newer)
        self.assert_text("AT PUNE OPEN")
        self.assert_element("article.ring-2")
        self.assert_element('div.grid article:contains("Goa Beach Hat")')
        self.assert_element_absent('div.grid article:contains("Pune Open")')

    def test_back_pill_returns_to_previous_page(self) -> None:
        self.open_with_state("Tournaments")
        self.click("[data-back-pill]")
        self.wait_for_element_absent("h1:contains('Ananya Rao')")
        self.assertTrue(self.get_current_url().endswith("/tournaments"))

    def test_roles_and_live_badge(self) -> None:
        self.make_tournament("Coached Cup", 90, self.crabs, role="COACH")
        self.make_tournament("Live Open", 120, self.pirates, status="LIV")
        self.open(f"{APP_URL}/player/{self.player.slug}")
        card = 'article:contains("Coached Cup")'
        self.assert_text("Coached, so no playing stats", card)
        self.assertNotIn("goals", self.get_text(card))
        self.assert_text("Live", 'article:contains("Live Open")')

    def test_earlier_tournaments_fold_away(self) -> None:
        for n in range(4):
            self.make_tournament(f"Extra {n}", 90 + n, self.crabs)
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text("Show 2 earlier tournaments")
        self.assertEqual(len(self.find_elements("article")), 4)
        self.click('button:contains("Show 2 earlier tournaments")')
        self.assertEqual(len(self.find_elements("article")), 6)
        self.assert_element_absent('button:contains("earlier tournament")')

    def test_failed_load_offers_retry(self) -> None:
        self.open(f"{APP_URL}/tournaments")
        self.execute_script(
            "window.realFetch = window.fetch;"
            "window.fetch = (u, ...a) => String(u).includes('/api/player-profile/')"
            " ? Promise.reject(new TypeError('offline')) : window.realFetch(u, ...a);"
            f"history.pushState({{}}, '', '/player/{self.player.slug}');"
            "dispatchEvent(new PopStateEvent('popstate'))"
        )
        self.assert_text("We couldn't load this profile", '[role="alert"]')
        self.execute_script("window.fetch = window.realFetch")
        self.click('button:contains("Try again")')
        self.assert_text("Ananya Rao", "h1")

    def test_roster_row_links_to_profile(self) -> None:
        slug = self.newer.event.slug
        self.open(f"{APP_URL}/tournament/{slug}/team/{self.pirates.slug}/roster")
        self.click('a:contains("Ananya Rao")')
        self.assert_text("Ananya Rao", "h1")
        self.assert_text("Pune Open · Pune Pirates roster", "[data-back-pill]")

    def test_a_passing_hover_does_not_prefetch(self) -> None:
        slug = self.newer.event.slug
        self.open(f"{APP_URL}/tournament/{slug}/team/{self.pirates.slug}/roster")
        self.wait_for_element('a[href^="/player/"]')
        self.execute_script(
            "window.profileFetches = 0; window.realFetch = window.fetch;"
            "window.fetch = (u, ...a) => {"
            " if (String(u).includes('/api/player-profile/')) window.profileFetches++;"
            " return window.realFetch(u, ...a); };"
            "window.link = document.querySelector('a[href^=\"/player/\"]');"
            "link.dispatchEvent(new PointerEvent('pointerenter'));"
            "setTimeout(() => link.dispatchEvent(new PointerEvent('pointerleave')), 30)"
        )
        self.sleep(0.4)
        self.assertEqual(self.execute_script("return window.profileFetches"), 0)
        self.execute_script("link.dispatchEvent(new PointerEvent('pointerenter'))")
        self.sleep(0.4)
        self.assertEqual(self.execute_script("return window.profileFetches"), 1)

    def test_quick_look_button_waits_before_prefetching(self) -> None:
        match = self.add_goal()
        self.open(f"{APP_URL}/tournament/{self.newer.event.slug}/match/{match.id}/live")
        self.wait_for_element('button:contains("Ananya Rao")')
        self.execute_script(
            "window.profileFetches = 0; window.realFetch = window.fetch;"
            "window.fetch = (u, ...a) => {"
            " if (String(u).includes('/api/player-profile/')) window.profileFetches++;"
            " return window.realFetch(u, ...a); };"
            "window.btn = [...document.querySelectorAll('button')]"
            ".find(b => b.textContent.includes('Ananya Rao'));"
            "btn.dispatchEvent(new PointerEvent('pointerenter'));"
            "setTimeout(() => btn.dispatchEvent(new PointerEvent('pointerleave')), 30)"
        )
        self.sleep(0.4)
        self.assertEqual(self.execute_script("return window.profileFetches"), 0)
        self.execute_script("btn.dispatchEvent(new PointerEvent('pointerenter'))")
        self.sleep(0.4)
        self.assertEqual(self.execute_script("return window.profileFetches"), 1)

    def test_dashboard_profile_card(self) -> None:
        self.sign_in_as(self.player.user)
        self.open(f"{APP_URL}/dashboard")
        self.click('a:contains("Your public profile")')
        self.assert_text("Ananya Rao", "h1")

    def test_leaderboard_round_trip(self) -> None:
        stats = MatchStats.objects.get(tournament=self.newer)
        for n in range(30):
            user = User.objects.create(
                username=f"p{n}", first_name=f"Player{n:02}", last_name="Roe"
            )
            other = create_player(user)
            Registration.objects.create(
                event=self.newer.event, team=self.pirates, player=other, role="PLA"
            )
            MatchEvent.objects.create(
                stats=stats,
                team=self.pirates,
                type="SC",
                scored_by=self.player,
                assisted_by=other,
            )
        self.set_window_size(1100, 700)
        self.open(f"{APP_URL}/tournament/{self.newer.event.slug}/leaderboard")
        self.click("button#assists-tab")
        self.wait_for_element('a[href^="/player/"]')
        self.assertIn("tab=assists", self.get_current_url())
        self.sleep(0.5)
        offsets = self.execute_script(
            "const li = document.querySelector('#assists-tab').parentElement;"
            "const pill = li.parentElement.querySelector('li[aria-hidden]');"
            "return [li.offsetLeft, new DOMMatrix(getComputedStyle(pill).transform).m41];"
        )
        self.assertGreater(offsets[0], 0)
        self.assertAlmostEqual(offsets[0], offsets[1], delta=1)
        row = '[role="listitem"]:nth-of-type(20) a'
        self.scroll_to(row)
        self.sleep(1)
        before = self.execute_script("return window.scrollY")
        self.assertGreater(before, 100)
        name = self.get_text(row).splitlines()[1].split(" (")[0]
        self.click(row)
        self.assert_text(name, "h1")
        self.assert_text("Pune Open · Leaderboard", "[data-back-pill]")
        self.assert_text("AT PUNE OPEN")
        self.click("[data-back-pill]")
        self.wait_for_element('a[href^="/player/"]')
        self.assertIn("tab=assists", self.get_current_url())
        self.assertIn("text-white", self.get_attribute("button#assists-tab", "class"))
        self.sleep(0.5)
        after = self.execute_script("return window.scrollY")
        self.assertLess(abs(after - before), 60)

    def test_leaderboard_ties_share_a_rank(self) -> None:
        stats = MatchStats.objects.get(tournament=self.newer)
        scorers = [(self.player, 2)]
        for n, goals in enumerate((2, 1)):
            user = User.objects.create(username=f"t{n}", first_name=f"Tie{n}", last_name="Roe")
            other = create_player(user)
            Registration.objects.create(
                event=self.newer.event, team=self.pirates, player=other, role="PLA"
            )
            scorers.append((other, goals))
        for scorer, goals in scorers:
            for _ in range(goals):
                MatchEvent.objects.create(
                    stats=stats, team=self.pirates, type="SC", scored_by=scorer
                )
        self.open(f"{APP_URL}/tournament/{self.newer.event.slug}/leaderboard?tab=scores")
        self.wait_for_element('[role="listitem"] a')
        ranks = [
            self.get_text(f'[role="listitem"]:nth-of-type({i}) a').splitlines()[0]
            for i in (1, 2, 3)
        ]
        self.assertEqual(ranks, ["1", "1", "3"])

    def add_goal(self) -> Match:
        match = Match.objects.get(tournament=self.newer)
        user = User.objects.create(username="meera", first_name="Meera", last_name="Iyer")
        other = create_player(user)
        MatchEvent.objects.create(
            stats=match.stats,
            team=self.pirates,
            type="SC",
            scored_by=self.player,
            assisted_by=other,
        )
        line = MatchEvent.objects.create(stats=match.stats, team=self.pirates, type="LS")
        line.players.add(
            create_player(
                User.objects.create(username="kabir", first_name="Kabir", last_name="Das")
            )
        )
        return match

    def assert_this_match(self, name: str, goals: int, assists: int, blocks: int) -> None:
        self.click(f'button:contains("{name}")')
        for stat, expected in (("goals", goals), ("assists", assists), ("blocks", blocks)):
            self.assertEqual(
                self.get_text(f'dialog[open] [data-stat="{stat}"] div:first-child'), str(expected)
            )
        self.send_keys("body", Keys.ESCAPE)
        self.wait_for_element_absent("dialog[open]")

    def test_live_feed_quick_look(self) -> None:
        match = self.add_goal()
        live = f"{APP_URL}/tournament/{self.newer.event.slug}/match/{match.id}/live"
        self.open(live)
        self.click('button:contains("Ananya Rao")')
        self.assert_text("Ananya Rao", "dialog[open]")
        self.assert_text("THIS MATCH", "dialog[open]")
        self.assert_text("Career: 1 goal · 1 MVP · 1 MSP", "dialog[open]")
        self.send_keys("body", Keys.ESCAPE)
        self.wait_for_element_absent("dialog[open]")
        self.assertEqual(self.get_current_url(), live)
        self.assert_this_match("Ananya Rao", 1, 0, 0)
        self.assert_this_match("Meera Iyer", 0, 1, 0)
        self.assert_this_match("Kabir Das", 0, 0, 0)
        self.click('button:contains("Ananya Rao")')
        self.click('dialog[open] a:contains("View full profile")')
        self.assert_text("Ananya Rao", "h1")
        self.assert_text("Pune Pirates vs Sand Crabs", "[data-back-pill]")
        self.go_back()
        self.assert_element('button:contains("Ananya Rao")')
        self.assertEqual(self.get_current_url(), live)

    def test_match_card_mvp_quick_look(self) -> None:
        Match.objects.filter(tournament=self.newer).update(
            time=datetime.datetime.combine(
                self.newer.event.start_date, datetime.time(12), tzinfo=datetime.UTC
            )
        )
        self.open(f"{APP_URL}/tournament/{self.newer.event.slug}/schedule")
        self.click('button:contains("SoTG")')
        self.click('dialog[open] button:contains("Ananya Rao")')
        self.assert_text("MVP in this match", "body")
        self.assert_text("View full profile", "body")
        self.sleep(1)
        for width in (1280, 375):
            self.set_window_size(width, 700)
            self.sleep(0.5)
            self.assertEqual(
                self.execute_script(
                    "const d = [...document.querySelectorAll('dialog[open]')].pop();"
                    "const r = d.getBoundingClientRect();"
                    "return [d.matches(':modal'), r.top >= 0, r.bottom <= innerHeight]"
                ),
                [True, True, True],
            )

    def test_award_row_waits_before_prefetching(self) -> None:
        Match.objects.filter(tournament=self.newer).update(
            time=datetime.datetime.combine(
                self.newer.event.start_date, datetime.time(12), tzinfo=datetime.UTC
            )
        )
        self.open(f"{APP_URL}/tournament/{self.newer.event.slug}/schedule")
        self.click('button:contains("SoTG")')
        self.wait_for_element('dialog[open] button:contains("Ananya Rao")')
        self.execute_script(
            "window.profileFetches = 0; window.realFetch = window.fetch;"
            "window.fetch = (u, ...a) => {"
            " if (String(u).includes('/api/player-profile/')) window.profileFetches++;"
            " return window.realFetch(u, ...a); };"
            "window.btn = [...document.querySelectorAll('dialog[open] button')]"
            ".find(b => b.textContent.includes('Ananya Rao'));"
            "btn.dispatchEvent(new PointerEvent('pointerenter'));"
            "setTimeout(() => btn.dispatchEvent(new PointerEvent('pointerleave')), 30)"
        )
        self.sleep(0.4)
        self.assertEqual(self.execute_script("return window.profileFetches"), 0)
        self.execute_script("btn.dispatchEvent(new PointerEvent('pointerenter'))")
        self.sleep(0.4)
        self.assertEqual(self.execute_script("return window.profileFetches"), 1)

    def test_spirit_dialog_survives_a_schedule_refetch(self) -> None:
        Match.objects.filter(tournament=self.newer).update(
            time=datetime.datetime.combine(
                self.newer.event.start_date, datetime.time(12), tzinfo=datetime.UTC
            )
        )
        slug = self.newer.event.slug
        self.open(f"{APP_URL}/tournament/{slug}/schedule")
        self.click('button:contains("SoTG")')
        self.assert_element("dialog[open]")
        self.execute_script(
            "const box = document.createElement('input');"
            "box.id = 'typed'; box.value = 'half a comment';"
            "document.querySelector('dialog[open]').appendChild(box);"
        )
        for score in (11, 12):
            Match.objects.filter(tournament=self.newer).update(score_team_2=score)
            self.execute_script(
                "window.refetched = false;"
                f"__queryClient.invalidateQueries({{queryKey: ['matches', '{slug}']}})"
                ".then(() => { window.refetched = true; });"
            )
            for _ in range(20):
                if self.execute_script("return window.refetched"):
                    break
                self.sleep(0.25)
            self.sleep(1)
        self.assertEqual(
            self.execute_script(
                f"return __queryClient.getQueryData(['matches', '{slug}'])[0].score_team_2"
            ),
            12,
        )
        self.assertEqual(
            self.execute_script(
                "return [...document.querySelectorAll('dialog[open]')]"
                ".map(d => d.matches(':modal'))"
            ),
            [True],
        )
        self.assertEqual(self.get_value("#typed"), "half a comment")

    def click_in_card(self, match: Match, label: str) -> None:
        self.wait_for_element(f'[id="{match.id}"]')
        for _ in range(40):
            if self.execute_script(
                f"return [...document.getElementById('{match.id}').querySelectorAll('button')]"
                f".some(b => b.textContent.trim().startsWith('{label}'))"
            ):
                break
            self.sleep(0.25)
        self.execute_script(
            f"const card = document.getElementById('{match.id}');"
            "const b = [...card.querySelectorAll('button')]"
            f".find(b => b.textContent.trim().startsWith('{label}'));"
            "b.scrollIntoView({block: 'center'}); b.click();"
        )
        self.wait_for_element("dialog[open]")

    def refetch_matches(self, slug: str | None) -> None:
        self.execute_script(
            "window.refetched = false;"
            f"__queryClient.invalidateQueries({{queryKey: ['matches', '{slug}']}})"
            ".then(() => { window.refetched = true; });"
        )
        for _ in range(40):
            if self.execute_script("return window.refetched"):
                break
            self.sleep(0.25)
        else:
            self.fail("the matches refetch never finished")
        self.sleep(1)

    def assert_modal(self) -> None:
        self.assertEqual(
            self.execute_script(
                "return [...document.querySelectorAll('dialog[open]')]"
                ".map(d => d.matches(':modal'))"
            ),
            [True],
        )

    def test_score_and_spirit_forms_survive_the_other_team_submitting(self) -> None:
        Registration.objects.filter(event=self.newer.event, player=self.player).update(role="CAP")
        rival = create_player(
            User.objects.create(username="rival", first_name="Rival", last_name="Cap")
        )
        match = Match.objects.create(
            tournament=self.newer,
            sequence_number=2,
            status="SCH",
            time=datetime.datetime.combine(
                self.newer.event.start_date, datetime.time(13), tzinfo=datetime.UTC
            ),
            team_1=self.pirates,
            team_2=self.crabs,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        slug = self.newer.event.slug
        self.sign_in_as(self.player.user)
        self.open(f"{APP_URL}/tournament/{slug}/schedule")
        self.click_in_card(match, "Submit Score")
        self.type('dialog[open] input[name="team_1_score"]', "13")
        self.type('dialog[open] input[name="team_2_score"]', "9")
        theirs = MatchScore.objects.create(score_team_1=7, score_team_2=15, entered_by=rival)
        Match.objects.filter(pk=match.pk).update(suggested_score_team_2=theirs)
        self.refetch_matches(slug)
        self.assert_modal()
        self.assertEqual(self.get_value('dialog[open] input[name="team_1_score"]'), "13")
        self.assertEqual(self.get_value('dialog[open] input[name="team_2_score"]'), "9")
        self.click("dialog[open] button[type=submit]")
        self.assert_text("Score sent", "dialog[open]")
        match.refresh_from_db()
        ours = match.suggested_score_team_1
        self.assertEqual(
            (ours.score_team_1, ours.score_team_2) if ours else None,
            (13, 9),
        )

        Match.objects.filter(pk=match.pk).update(status="COM")
        self.open(f"{APP_URL}/tournament/{slug}/schedule")
        self.click_in_card(match, "Submit Spirit")
        rubric = 'dialog[open] a[href="https://wfdf.sport/spirit-of-the-game/sotg-rules-scoring/"]'
        self.assert_element(rubric)
        self.assertEqual(self.get_attribute(rubric, "target"), "_blank")
        self.type('dialog[open] input[name="opponent.rules"]', "4")
        self.type('dialog[open] input[name="self.comments"]', "typed before refetch")
        spirit = SpiritScore.objects.create(
            rules=1, fouls=1, fair=1, positive=1, communication=1, total=5
        )
        Match.objects.filter(pk=match.pk).update(spirit_score_team_1=spirit)
        self.refetch_matches(slug)
        self.assert_modal()
        self.assertEqual(self.get_value('dialog[open] input[name="opponent.rules"]'), "4")
        self.assertEqual(
            self.get_value('dialog[open] input[name="self.comments"]'), "typed before refetch"
        )
        self.click("dialog[open] button[type=submit]")
        self.assert_text("Spirit score saved", "dialog[open]")
        self.assertTrue(
            self.execute_script(
                "const r = document.querySelector('dialog[open] [role=alert]')"
                ".getBoundingClientRect();"
                "return r.top >= 0 && r.bottom <= window.innerHeight"
            ),
            "the saved message is scrolled into view",
        )
        match.refresh_from_db()
        theirs_spirit = match.spirit_score_team_2
        self.assertEqual(theirs_spirit.rules if theirs_spirit else None, 4)

    def test_a_failed_refresh_keeps_the_open_form(self) -> None:
        Registration.objects.filter(event=self.newer.event, player=self.player).update(role="CAP")
        match = Match.objects.create(
            tournament=self.newer,
            sequence_number=2,
            status="SCH",
            time=datetime.datetime.combine(
                self.newer.event.start_date, datetime.time(13), tzinfo=datetime.UTC
            ),
            team_1=self.pirates,
            team_2=self.crabs,
            placeholder_seed_1=1,
            placeholder_seed_2=2,
        )
        slug = self.newer.event.slug
        self.sign_in_as(self.player.user)
        self.open(f"{APP_URL}/tournament/{slug}/schedule")
        self.click_in_card(match, "Submit Score")
        self.type('dialog[open] input[name="team_1_score"]', "13")
        self.type('dialog[open] input[name="team_2_score"]', "9")
        self.execute_script(
            "window.realFetch = window.fetch;"
            "window.fetch = (u, ...a) => String(u).includes('/matches')"
            " ? Promise.resolve(new Response('<h1>Bad gateway</h1>', {status: 502}))"
            " : window.realFetch(u, ...a);"
        )
        self.refetch_matches(slug)
        self.assertEqual(
            self.execute_script(
                f"return __queryClient.getQueryState(['matches', '{slug}']).status"
            ),
            "error",
        )
        self.assert_modal()
        self.assertEqual(self.get_value('dialog[open] input[name="team_1_score"]'), "13")
        self.assertEqual(self.get_value('dialog[open] input[name="team_2_score"]'), "9")
        self.assert_element(f'[id="{match.id}"]')
        self.assert_text_not_visible("Couldn't load the schedule", "body")
        self.execute_script("window.fetch = window.realFetch")
        Match.objects.filter(pk=match.pk).update(duration_mins=33)
        self.refetch_matches(slug)
        self.assertEqual(
            self.execute_script(
                f"return __queryClient.getQueryState(['matches', '{slug}']).status"
            ),
            "success",
        )
        self.assert_modal()
        self.assert_text("33 mins", f'[id="{match.id}"]')
        self.assertEqual(self.get_value('dialog[open] input[name="team_1_score"]'), "13")

    def state_team(self) -> Team:
        return Team.objects.create(
            name="Karnataka Open", slug="karnataka-open", category="State", state_ut="KA"
        )

    def test_season_card_label(self) -> None:
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text(f"{self.label} team", "[data-season-card]")
        self.assert_text("Pune Pirates", "[data-season-card]")
        self.assert_element_absent("[data-ribbon]")

    def test_no_season_card_when_not_on_a_roster_this_season(self) -> None:
        Season.objects.filter(pk=self.season.pk).update(
            start_date=today() + datetime.timedelta(days=400),
            end_date=today() + datetime.timedelta(days=700),
        )
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text("Ananya Rao", "h1")
        self.assert_element_absent("[data-season-card]")

    def test_ribbon_text_and_link(self) -> None:
        state = self.state_team()
        tournament = self.make_tournament("Nationals", -400, state, role="DFLT")
        self.player.state_ut = "MH"
        self.player.save()
        self.open(f"{APP_URL}/player/{self.player.slug}")
        year = tournament.event.start_date.year
        self.assert_text(f"Represented Karnataka \u00b7 {year}", "[data-ribbon]")
        href = self.get_attribute("[data-ribbon]", "href")
        self.assertTrue(href.endswith(f"/tournament/{tournament.event.slug}/team/karnataka-open"))
        self.assert_text("Maharashtra", "[data-state-chip]")
        self.assert_element("[data-season-card]")

    def test_ribbon_without_card_when_season_team_is_state_team(self) -> None:
        tournament = self.make_tournament("State Open", 90, self.state_team(), role="DFLT")
        self.open(f"{APP_URL}/player/{self.player.slug}")
        year = tournament.event.start_date.year
        self.assert_text(f"Represented Karnataka \u00b7 {year}", "[data-ribbon]")
        self.assert_element_absent("[data-season-card]")

    def test_home_state_chip_hidden_when_it_matches_the_ribbon(self) -> None:
        self.make_tournament("State Open", 90, self.state_team(), role="DFLT")
        self.player.state_ut = "KA"
        self.player.save()
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_element("[data-ribbon]")
        self.assert_element_absent("[data-state-chip]")

    def test_long_state_name_ribbon_keeps_year_together(self) -> None:
        andaman = Team.objects.create(
            name="Andaman", slug="andaman", category="State", state_ut="AN"
        )
        tournament = self.make_tournament("Island Cup", 90, andaman, role="DFLT")
        self.open(f"{APP_URL}/player/{self.player.slug}")
        year = tournament.event.start_date.year
        self.assert_text(
            f"Represented Andaman and Nicobar Islands \u00b7 {year}",
            "[data-ribbon]",
        )
        self.assert_text(f"\u00b7 {year}", "[data-ribbon] span.whitespace-nowrap")

    def join_india(self) -> Squad:
        event = InternationalEvent.objects.create(
            name="WBUC 2025",
            slug="wbuc-2025",
            start_date=datetime.date(2025, 7, 1),
            surface="Beach",
        )
        squad = Squad.objects.create(event=event, division="Mixed", age="Open")
        SquadMember.objects.create(squad=squad, name="Ananya", player=self.player, status="linked")
        return squad

    def test_india_ribbon_links_to_the_squad(self) -> None:
        squad = self.join_india()
        self.open(f"{APP_URL}/player/{self.player.slug}")
        self.assert_text("Represented India \u00b7 Mixed \u00b7 WBUC 2025", "[data-ribbon]")
        href = self.get_attribute("[data-ribbon]", "href")
        self.assertTrue(href.endswith(f"/national-teams/{squad.slug}"))
        self.assert_element_absent("[data-also-state]")

    def test_state_honour_becomes_the_also_line(self) -> None:
        self.join_india()
        tournament = self.make_tournament("Nationals", -400, self.state_team(), role="DFLT")
        self.open(f"{APP_URL}/player/{self.player.slug}")
        year = tournament.event.start_date.year
        self.assert_text("Represented India", "[data-ribbon]")
        self.assert_text(f"also Karnataka \u00b7 {year}", "[data-also-state]")
        href = self.get_attribute("[data-also-state]", "href")
        self.assertTrue(href.endswith(f"/tournament/{tournament.event.slug}/team/karnataka-open"))
