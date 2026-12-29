"""The AI agent's first reply on the ticket page and in the list."""

import os
from contextlib import ExitStack
from datetime import date, timedelta
from typing import Any

import pytest
from django.utils import timezone
from selenium.webdriver.common.actions.action_builder import ActionBuilder
from seleniumbase import BaseCase

from server.core.models import Team, User
from server.task.manager import TaskManager
from server.task.models import Task
from server.tests import test_ui
from server.tests.localserver import APP_URL, running_test_server
from server.tests.test_payment_accounts import open_event
from server.tests.test_schedule_ux_integration import preload
from server.tests.test_ticket_actions_framework import grant
from server.ticket.actions.runner import dismiss_action, prepare, run_action
from server.ticket.models import (
    Ticket,
    TicketAction,
    TicketAIReply,
    TicketMessage,
    TicketQuestion,
)
from server.tournament.models import Tournament
from server.utils import today

PHONE = 500
SIDE_BY_SIDE = 640
SHOTS = os.environ.get("TICKET_AGENT_SHOTS", "")

STEPS = (
    "You can add a player yourself while the roster is open:\n"
    "1. Open your team's page and choose KA State Open.\n"
    "2. Select Roster, then Add player.\n"
    "3. Search for the player by name and press Add."
)
ROSTER_FIELDS = [
    {"key": "player", "label": "Player's email", "help": "", "kind": "email"},
    {"key": "until", "label": "Open it until", "help": "", "kind": "text"},
]

PUBLIC = (
    "Students under 25 can buy a discounted membership. "
    "Choose it on the membership page and upload your college ID."
)
PRIVATE = "Your payment of Rs 700 on 3 December went through, so your membership is active."
SOURCES = [
    {
        "id": "guide:membership",
        "label": "Hub guide: Discounted membership",
        "kind": "general",
        "url": "/about",
        "public": True,
    },
    {
        "id": "t:1",
        "label": "Bharat Trophy 2026",
        "kind": "general",
        "url": "/tournaments",
        "public": True,
    },
    {"id": "old:402", "label": "Ticket #402", "kind": "general", "url": "", "public": True},
    {
        "id": "pay",
        "label": "Your payments",
        "kind": "personal",
        "url": "/dashboard",
        "public": False,
    },
]


def card_title(card: TicketAction) -> str:
    until = date.fromisoformat(card.params["until"])
    return f"Let Sloppy Discs add players to KA State Open until {until:%-d %b %Y}"


@pytest.mark.django_db(transaction=True)
class TestTicketAgentIntegration(BaseCase):
    sign_in_as = test_ui.TestIntegration.sign_in_as
    slow_requests = test_ui.TestIntegration.slow_requests
    fake_json = test_ui.TestIntegration.fake_json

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
        self.asker = self.person("asker", "Asha")
        self.reader = self.person("reader", "Ravi")
        self.staff = self.person("staff", "Sam", is_staff=True)
        self.ticket = Ticket.objects.create(
            title="Can I get the student discount on my membership this season?",
            description="I am in my second year of college.",
            created_by=self.asker,
        )

    def person(self, name: str, first: str, **extra: Any) -> User:
        email = f"{name}@example.com"
        return User.objects.create_user(email, email, "pw", first_name=first, **extra)

    def reply(self, **fields: Any) -> TicketAIReply:
        values: dict[str, Any] = {
            "ticket": self.ticket,
            "public_text": PUBLIC,
            "private_text": PRIVATE,
            "sources": SOURCES,
            "mode": "live",
            "run": {"lookups": 3, "seconds": 8.4, "tokens": 100, "model": "claude-haiku-5-5"},
        }
        return TicketAIReply.objects.create(**values | fields)

    def see(self, user: User) -> None:
        self.sign_in_as(user)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.wait_for_element("#ticket-header", timeout=20)

    def focused(self) -> str:
        return str(self.execute_script("return document.activeElement.id"))

    def wait_for_focus(self, element_id: str) -> None:
        for _ in range(50):
            if self.focused() == element_id:
                return
            self.sleep(0.1)
        self.assertEqual(element_id, self.focused())

    def shot(self, name: str, width: int, height: int, target: str = "#ai-reply") -> None:
        if not SHOTS:
            return
        self.driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < PHONE},
        )
        self.sleep(0.5)
        self.execute_script(
            """const el = document.querySelector(arguments[0]);
            window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 80);""",
            target,
        )
        self.sleep(0.2)
        self.driver.save_screenshot(f"{SHOTS}/{name}.png")
        self.assertLessEqual(
            self.execute_script("return document.documentElement.scrollWidth"), width
        )
        self.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})

    def resize(self, width: int, height: int) -> None:
        if self.browser == "firefox":
            self.driver.set_window_size(width, height)
        else:
            self.driver.execute_cdp_cmd(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < PHONE},
            )
        self.sleep(0.5)

    def phone(self) -> None:
        self.resize(390, 844)

    def snap(self, name: str) -> None:
        """What is on the screen now, without scrolling."""
        if SHOTS:
            self.driver.save_screenshot(f"{SHOTS}/{name}.png")

    def count_saves(self, delay_ms: int) -> None:
        """Count the card's requests from now on, and hold each one back."""
        self.execute_script(
            """window.__saves = 0;
            const original = window.fetch.bind(window);
            const delay = arguments[0];
            window.fetch = (...args) => {
              if (!String(args[0].url || args[0]).includes("/ai-reply/")) return original(...args);
              window.__saves += 1;
              return new Promise(done => setTimeout(() => done(original(...args)), delay));
            };""",
            delay_ms,
        )

    def saves(self) -> int:
        return int(self.execute_script("return window.__saves"))

    def centre(self, selector: str) -> list[int]:
        """Where the middle of an element is in the viewport, once it is scrolled there."""
        spot: list[int] = []
        for _ in range(30):
            spot, inside = self.execute_script(
                """const el = document.querySelector(arguments[0]);
                el.scrollIntoView({block: "center", behavior: "instant"});
                const r = el.getBoundingClientRect();
                const x = Math.round(r.x + r.width / 2), y = Math.round(r.y + r.height / 2);
                return [[x, y], x >= 0 && y >= 0 && x < innerWidth && y < innerHeight];""",
                selector,
            )
            if inside:
                return list(spot)
            self.sleep(0.1)
        raise AssertionError(f"{selector} is not inside the viewport at {spot}")

    def tap(self, spot: list[int]) -> None:
        actions = ActionBuilder(self.driver)
        actions.pointer_action.move_to_location(*spot).click()
        actions.perform()

    def box(self, selector: str) -> dict[str, float]:
        return dict(
            self.execute_script(
                "return document.querySelector(arguments[0]).getBoundingClientRect().toJSON()",
                selector,
            )
        )

    def double_tap(self, selector: str, then: str, saves: int, more: bool = True) -> None:
        spot = self.centre(selector)
        self.tap(spot)
        self.tap(spot)
        self.wait_for_text(then, "#ai-status", timeout=10)
        if more:
            self.tap(spot)
            # Past the pause after a save: the layout alone protects the spot. Undo's
            # place gets "I still need help" back, so Undo is only tapped twice.
            self.sleep(1)
            self.tap(spot)
        self.sleep(2)
        self.assertEqual(saves, self.saves())

    def status_is(self, status: str) -> None:
        self.ticket.refresh_from_db()
        self.assertEqual(status, self.ticket.status)

    def test_asker_sees_both_parts_and_solves_with_undo(self) -> None:
        self.reply()
        # A long page, so a jump in scroll position would show.
        for _ in range(8):
            TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="Noted.")
        self.see(self.asker)
        self.assert_text("Hub AI", "#ai-reply-heading")
        self.assert_text(PUBLIC, "#ai-reply")
        self.assert_text(PRIVATE, "#ai-reply-private")
        self.assert_text("Only you and the India Ultimate team can see this", "#ai-reply-private")
        self.assert_element('#ai-reply-private a[href="/dashboard"]')
        self.assert_element('#ai-reply a[href="/about"]')
        self.assert_element_absent('#ai-reply a:contains("Ticket #402")')
        self.assert_text("Ticket #402", "#ai-reply")
        self.assert_element_absent("#ai-details")
        self.assert_element_absent("#ai-rating")
        for button in ["#ai-solved", "#ai-need-help"]:
            self.assertGreaterEqual(self.get_element(button).size["height"], 44)
        original = self.driver.get_window_size()
        for width, height, side_by_side in [
            (390, 844, False),
            (1280, 900, True),
            (390, 844, False),
        ]:
            self.resize(width, height)
            first, second = self.box("#ai-solved"), self.box("#ai-need-help")
            if side_by_side:
                self.assertAlmostEqual(first["top"], second["top"], delta=1)
                self.assertLess(first["left"], second["left"])
            else:
                self.assertLess(first["top"], second["top"])
                self.assertAlmostEqual(first["left"], second["left"], delta=1)
        if self.browser == "firefox":
            self.resize(original["width"], original["height"])
        else:
            self.driver.execute_cdp_cmd("Emulation.clearDeviceMetricsOverride", {})
        self.shot("ai-asker", 1280, 900)
        self.shot("ai-asker-phone", 390, 844)
        self.shot("ai-asker-375", 375, 812)

        self.execute_script("window.__same = true")
        # Clicked from the page's own script: Selenium's click scrolls first.
        self.execute_script(
            "document.getElementById('ai-solved').scrollIntoView({block: 'center'})"
        )
        top = "return document.getElementById('ai-reply').getBoundingClientRect().top"
        before = self.execute_script(top)
        card, first, second = (self.box(s) for s in ["#ai-reply", "#ai-solved", "#ai-need-help"])
        self.execute_script("document.getElementById('ai-solved').click()")
        self.wait_for_text("Ticket resolved", "#ai-status", timeout=10)
        self.assert_element_absent("#ai-toast")
        self.assert_attribute("#ai-status", "aria-live", "polite")
        self.assert_text("Resolved", "#ticket-header")
        self.assert_element_not_visible("#ai-solved")
        self.assert_element_not_visible("#ai-need-help")
        self.wait_for_focus("ai-undo")
        # The solved state takes the two buttons' own places, and no more room.
        said, undo = self.box("#ai-status"), self.box("#ai-undo")
        self.assertAlmostEqual(first["left"], said["left"], delta=1)
        self.assertAlmostEqual(first["height"], said["height"], delta=1)
        self.assertGreaterEqual(said["width"], first["width"] - 1)
        self.assertAlmostEqual(second["left"], undo["left"], delta=1)
        if self.execute_script("return innerWidth") >= SIDE_BY_SIDE:
            self.assertAlmostEqual(said["top"], undo["top"], delta=1)
        else:
            self.assertLess(said["top"], undo["top"])
        self.assertLessEqual(self.box("#ai-reply")["height"], card["height"])
        self.assert_element("#ai-status svg")
        self.assertTrue(self.execute_script("return window.__same"))
        self.assertAlmostEqual(before, self.execute_script(top), delta=5)
        self.status_is("RES")
        self.shot("ai-asker-solved", 1280, 900)
        self.shot("ai-asker-solved-phone", 390, 844)

        self.open(f"{APP_URL}/tickets/{self.ticket.id}")
        self.wait_for_element("#ai-undo", timeout=10)
        self.click("#ai-undo")
        self.wait_for_element("#ai-solved", timeout=10)
        self.wait_for_focus("ai-solved")
        self.assert_element_absent("#ai-undo")
        self.assert_text("Ticket reopened", "#ai-status")
        self.status_is("PRG")
        self.shot("ai-asker-reopened-phone", 390, 844)

    def later(self, row: Any, minutes: int, field: str = "created_at") -> None:
        """Set `row`'s time to `minutes` after the ticket was opened."""
        when = self.ticket.created_at + timedelta(minutes=minutes)
        type(row).objects.filter(pk=row.pk).update(**{field: when})

    def timeline(self) -> list[str]:
        return list(
            self.execute_script(
                "return [...document.querySelectorAll('#timeline > li')].map(li => li.id)"
            )
        )

    def text_of(self, selector: str) -> str:
        return str(self.get_attribute(selector, "textContent"))

    def change_ticket_json(self, js: str) -> None:
        """From the next page load on, run `js` on each ticket page response's `data`."""
        script = f"""(() => {{
          const original = window.fetch.bind(window);
          window.fetch = async (...args) => {{
            const response = await original(...args);
            const input = args[0];
            const url = new URL(input instanceof Request ? input.url : String(input), location.href);
            if (!/^\\/api\\/ticket\\/\\d+\\/?$/.test(url.pathname)) return response;
            const data = await response.clone().json();
            {js}
            return new Response(JSON.stringify(data), {{
              status: response.status, headers: response.headers
            }});
          }};
        }})();"""
        preload(self, script)

    def test_the_asker_sees_hub_ai_coming_and_then_its_reply(self) -> None:
        # The test server's agent is off, so the page is told a live reply is on its way
        self.change_ticket_json("data.ai_reply_pending = !data.ai_reply;")
        self.see(self.asker)
        self.wait_for_element("#timeline #ai-reply-pending")
        self.assert_attribute("#ai-reply-pending", "aria-busy", "true")
        self.assert_text("Hub AI is reading your ticket.", "#ai-reply-pending")
        self.assert_element('#ai-reply-pending h3 span:contains("AI")')
        self.assert_text_not_visible("No replies yet.")
        self.shot("timeline-pending-1280", 1280, 1200, "#ticket-header")
        self.shot("timeline-pending-390", 390, 1800, "#ticket-header")
        self.reply()
        self.wait_for_element("#ai-reply", timeout=30)
        self.assert_element_absent("#ai-reply-pending")
        self.assertEqual("Hub AI replied.", self.text_of("#ai-news"))
        # No human replies yet: just the count
        self.assertEqual("Conversation (1)", self.get_text("#conversation-heading").strip())

    def test_handlers_are_told_hub_ai_is_reading_this_ticket(self) -> None:
        self.change_ticket_json("data.ai_reply_pending = !data.ai_reply;")
        self.see(self.staff)
        self.wait_for_element("#ai-reply-pending")
        self.assert_text(
            "Hub AI is reading this ticket. Its reply shows here when it's ready.",
            "#ai-reply-pending",
        )
        self.assert_text_not_visible("your ticket", "#ai-reply-pending")

    def test_a_reply_taking_too_long_says_so(self) -> None:
        # Six minutes pass three seconds after the page opens
        preload(
            self,
            """(() => {
                  const real = Date.now.bind(Date), start = real();
                  Date.now = () => real() + (real() - start > 3000 ? 6 * 60_000 : 0);
                })();""",
        )
        self.change_ticket_json("data.ai_reply_pending = !data.ai_reply;")
        self.see(self.asker)
        self.wait_for_element("#ai-reply-pending")
        self.wait_for_text(
            "Hub AI is taking longer than usual. The team can see your ticket too.",
            "#ai-reply-pending",
            timeout=30,
        )
        self.assert_attribute("#ai-reply-pending", "aria-busy", "false")
        self.shot("timeline-late-390", 390, 1200, "#ticket-header")

    def test_the_reply_email_link_lands_on_the_reply(self) -> None:
        Ticket.objects.filter(pk=self.ticket.pk).update(description="Line\n" * 80)
        self.reply()
        self.sign_in_as(self.asker)
        self.open(f"{APP_URL}/tickets/{self.ticket.id}#ai-reply")
        self.wait_for_element("#ai-reply", timeout=20)
        # Scrolled so the reply's top shows, as near the top as the page allows
        shows = """const top = document.getElementById('ai-reply').getBoundingClientRect().top;
            return scrollY > 0 && top >= 0 && top < innerHeight / 2;"""
        for _ in range(30):
            if self.execute_script(shows):
                break
            self.sleep(0.1)
        self.assertTrue(self.execute_script(shows))

    def test_a_refetch_keeps_focus_on_an_event_link(self) -> None:
        question = TicketQuestion.objects.create(
            ticket=self.ticket,
            intro="Which college?",
            fields=[{"key": "college", "label": "College", "help": "", "kind": "text"}],
            status=TicketQuestion.Status.ANSWERED,
            answers={"college": "COEP"},
            answered_at=timezone.now(),
        )
        # A queued run keeps the staff page looking again
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.see(self.staff)
        link = f"#event-answered-{question.id} a"
        self.wait_for_element(link)
        self.execute_script("document.querySelector(arguments[0]).focus()", link)
        # Something new arrives, so the page's data changes under the link
        message = TicketMessage.objects.create(
            ticket=self.ticket, sender=self.asker, message="It's COEP."
        )
        self.wait_for_element(f"#message-{message.id}", timeout=45)
        self.assertTrue(
            self.execute_script(
                "return document.activeElement === document.querySelector(arguments[0])", link
            )
        )

    def test_a_card_in_the_conversation_keeps_its_state_through_a_refetch(self) -> None:
        card = self.roster_card(source="staff", by=self.staff, asker=None)
        entry = f"#timeline > #action-{card.id}"
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.see(self.staff)
        self.wait_for_element(entry)
        self.click(f"{entry} label:contains('Charge the late fee')")
        self.wait_for_text("Late fee waived", entry, timeout=10)
        self.click(f"{entry} button:contains('Edit details')")
        self.wait_for_element(f"{entry} input[name='until']")
        message = TicketMessage.objects.create(
            ticket=self.ticket, sender=self.asker, message="Thanks!"
        )
        self.wait_for_element(f"#message-{message.id}", timeout=45)
        # Still the same card: its open edit and its untick stay
        self.assert_element(f"{entry} input[name='until']")
        self.click(f"{entry} button:contains('Cancel')")
        self.assertFalse(self.is_selected(f"{entry} input[type='checkbox']"))

    def test_the_asker_is_told_of_a_change_for_the_team_without_jargon(self) -> None:
        card = TicketAction.objects.create(ticket=self.ticket, kind="remove_player")
        # Cards Hub AI prepares reach the asker only once its cards are live
        self.change_ticket_json("data.actions.forEach(a => { a.source = 'ai'; });")
        self.see(self.asker)
        entry = f"#timeline > #action-{card.id}"
        self.wait_for_element(entry)
        self.assert_text("Hub AI", entry)
        self.assert_text("A change for the team to check", entry)
        self.assert_text("Waiting for staff", entry)
        for jargon in ["card", "Only staff"]:
            self.assertNotIn(jargon, self.get_text(entry))

    def test_reply_is_one_hub_ai_entry_in_the_conversation(self) -> None:
        before = TicketMessage.objects.create(
            ticket=self.ticket, sender=self.asker, message="It's my second year."
        )
        reply = self.reply()
        after = TicketMessage.objects.create(
            ticket=self.ticket, sender=self.staff, message="Did that help?"
        )
        for minutes, row in enumerate([before, reply, after], start=1):
            self.later(row, minutes)
        self.see(self.asker)
        self.wait_for_element("#timeline #ai-reply #ai-solved")
        self.assertEqual(
            [f"message-{before.id}", "ai-reply", f"message-{after.id}"], self.timeline()
        )
        # Once, in the conversation, and never as a person
        body = "return document.body.innerText.split(arguments[0]).length - 1"
        self.assertEqual(1, self.execute_script(body, PUBLIC))
        self.assert_element('#ai-reply-heading span:contains("AI")')
        self.assertIn("AI assistant, replied on", self.text_of("#ai-reply-heading"))
        self.assert_element("#ai-reply-heading time")
        self.assert_text("Conversation (3)", "#conversation-heading")
        self.assert_text("· 1 from Hub AI", "#conversation-heading")
        self.click("#ai-solved")
        self.wait_for_text("Ticket resolved", "#ai-status", timeout=10)
        self.status_is("RES")

    def test_a_reply_that_arrives_is_announced_once(self) -> None:
        # A queued run keeps the staff page looking again
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.see(self.staff)
        self.assert_element_absent("#ai-reply")
        self.assertEqual("", self.text_of("#ai-news"))
        self.reply(mode="shadow")
        self.wait_for_element("#ai-reply", timeout=30)
        self.assertEqual("Hub AI replied.", self.text_of("#ai-news"))
        # One region says it, not each entry
        self.assert_element_absent("#timeline > li[aria-live], #timeline > li[role=status]")
        self.assert_text("Staff only · not shown to the asker", "#ai-reply-heading")

    def test_events_show_each_viewer_only_what_they_may_see(self) -> None:
        self.later(self.reply(), 1)
        fields = [
            {"key": "college", "label": "College", "help": "", "kind": "text"},
            {"key": "year", "label": "Year", "help": "", "kind": "text"},
        ]
        question = TicketQuestion.objects.create(
            ticket=self.ticket, intro="Two things", fields=fields
        )
        self.later(question, 2)
        # The agent is off on the test server, so its card is for staff only
        card = TicketAction.objects.create(ticket=self.ticket, kind="remove_player", source="ai")
        self.later(card, 3)
        gone = TicketAction.objects.create(
            ticket=self.ticket, kind="remove_player", status="dismissed"
        )
        self.later(gone, 4)
        self.later(gone, 5, "updated_at")

        self.see(self.asker)
        self.wait_for_element(f"#timeline > #question-{question.id} form")
        self.assert_element_absent("[data-event]")
        self.assertEqual(["ai-reply", f"question-{question.id}"], self.timeline())

        self.see(self.reader)
        self.wait_for_element("#ai-reply")
        self.assert_element_absent("[data-event]")

        TicketQuestion.objects.filter(pk=question.pk).update(
            status="answered", answers={"college": "COEP"}
        )
        self.later(question, 6, "answered_at")
        self.see(self.staff)
        self.wait_for_element(f"#event-answered-{question.id}")
        self.assertEqual(
            [
                "ai-reply",
                f"question-{question.id}",
                f"action-{card.id}",
                f"action-{gone.id}",
                f"event-dismissed-{gone.id}",
                f"event-answered-{question.id}",
            ],
            self.timeline(),
        )
        self.assert_text("A card was dismissed", f"#event-dismissed-{gone.id}")
        self.assert_text("Asha answered Hub AI's questions", f"#event-answered-{question.id}")
        self.click(f"#event-dismissed-{gone.id} a")
        self.wait_for_focus(f"action-{gone.id}")

        self.see(self.asker)
        self.assert_text("You answered Hub AI's questions", f"#event-answered-{question.id}")

    def closed_roster(self) -> None:
        """KA State Open's rostering closed yesterday; Asha runs Sloppy Discs."""
        day = timedelta(days=1)
        self.event = open_event(
            player_registration_start_date=today() - 20 * day,
            player_registration_end_date=today() - day,
            player_late_penalty=10000,
        )
        self.team = Team.objects.create(name="Sloppy Discs")
        self.team.admins.add(self.asker)
        Tournament.objects.create(event=self.event).teams.add(self.team)
        self.staff = grant(self.staff, "change_event")
        Ticket.objects.filter(pk=self.ticket.pk).update(
            title="Add a player to our roster after the deadline",
            description="Our team Sloppy Discs needs to add Ravi to the KA State Open "
            "roster. The roster closed yesterday.",
        )

    def roster_card(self, days: int = 5, **who: Any) -> TicketAction:
        if not hasattr(self, "event"):
            self.closed_roster()
        until = (today() + timedelta(days=days)).isoformat()
        params = {"event": self.event.id, "team": self.team.id, "until": until}
        return prepare(self.ticket, "roster_exception", params, **who)

    def fits(self, who: str, widths: list[tuple[int, int]]) -> None:
        for width, height in widths:
            self.shot(f"timeline-{who}-{width}", width, height, "#ticket-header")
            self.resize(width, height)
            scroll, inner = self.execute_script(
                "return [document.documentElement.scrollWidth, innerWidth]"
            )
            # Chrome's phone emulation zooms out to fit wide content, so check the
            # width itself; Firefox won't size a window below 500px, so there the
            # page must fit the window it has
            limit = width if self.browser == "chrome" else inner
            self.assertLessEqual(scroll, limit, (scroll, inner))
        self.resize(1280, 1000)

    def test_a_whole_ticket_reads_as_one_conversation(self) -> None:
        self.closed_roster()
        # Rostering has closed, so Hub AI asks for the details straight away
        question = TicketQuestion.objects.create(
            ticket=self.ticket, intro="Who should join, and for how long?", fields=ROSTER_FIELDS
        )
        entry = f"#timeline > #question-{question.id}"
        self.see(self.asker)
        self.wait_for_element(f"{entry} form")
        self.assert_text("Hub AI", entry)
        self.assert_text("Who should join, and for how long?", f"{entry} h3")
        self.fits("question", [(1280, 1400), (390, 2400)])
        # On a phone, Send details takes the bubble's width, like the card's buttons
        self.phone()
        send, form = self.box(f"{entry} button[type=submit]"), self.box(f"{entry} form")
        self.assertEqual(round(form["width"]), round(send["width"]))
        self.resize(1280, 1000)
        self.type(f"{entry} input[name='player']", "ravi@example.com")
        # Leaving a field empty shows its error...
        until = f"{entry} input[name='until']"
        self.find_element(until).click()
        self.find_element(f"{entry} h3").click()
        self.assert_text("Open it until is needed.", entry)
        # ...which goes as soon as it's filled in, so the button doesn't jump
        # away when the field loses focus on the press of Send details
        self.find_element(until).send_keys("5 Jan")
        self.assert_text_not_visible("Open it until is needed.", entry)
        self.find_element(f"{entry} button[type=submit]").click()
        self.wait_for_element(f"#event-answered-{question.id}", timeout=20)
        self.assert_text("ravi@example.com", entry)
        # The line under it says when; the bubble doesn't repeat it
        self.assert_text_not_visible("Answered", entry)

        card = self.roster_card(source="ai", by=None, asker=self.asker)
        steps = [f"question-{question.id}", f"event-answered-{question.id}", f"action-{card.id}"]
        # The test server's agent is off, so the asker is sent the card as staff's
        TicketAction.objects.filter(pk=card.pk).update(source="staff")
        self.change_ticket_json(
            f"data.actions.forEach(a => {{ if (a.id === {card.id}) a.source = 'ai'; }});"
        )
        self.see(self.asker)
        self.wait_for_element(f"#timeline > #action-{card.id}")
        self.assertEqual(steps, self.timeline())
        self.assert_text("Waiting for staff", f"#action-{card.id}")
        self.assert_element_absent("#cards-waiting")
        self.fits("asker", [(1280, 1600), (390, 2800)])
        TicketAction.objects.filter(pk=card.pk).update(source="ai")

        self.see(self.staff)
        self.wait_for_element(f"#timeline > #action-{card.id} [data-run]")
        self.assertEqual(steps, self.timeline())
        self.assert_text("Hub AI", f"#action-{card.id}")
        self.assert_text("Only the team sees these details", f"#action-{card.id}")
        self.assert_text("Ready to run", f"#action-{card.id}")
        self.assert_text_not_visible("Blocked", f"#action-{card.id}")
        self.assert_text(f"Card waiting: {card_title(card)}", "#cards-waiting")
        # Hub AI's question and card are entries too; the centred lines aren't
        self.assertEqual("Conversation (2)", self.get_text("#conversation-heading").strip())
        self.assert_text("Go to it", "#cards-waiting a[href^='#action-']")
        self.click("#cards-waiting a[href^='#action-']")
        self.wait_for_focus(f"action-{card.id}")
        self.fits("staff", [(1280, 1800), (390, 3200)])

        # Sam had prepared one too: Hub AI's runs and his goes
        spare = self.roster_card(6, source="staff", by=self.staff, asker=None)
        run_action(card.id, self.staff, card.options)
        dismiss_action(spare.id, self.staff)
        done = TicketMessage.objects.get(ticket=self.ticket, sender=self.staff)
        self.see(self.staff)
        self.wait_for_element(f"#event-dismissed-{spare.id}")
        self.assertEqual(
            [*steps, f"action-{spare.id}", f"message-{done.id}", f"event-dismissed-{spare.id}"],
            self.timeline(),
        )
        self.assert_text("Done: Sloppy Discs can add players until", f"#message-{done.id}")
        # Once run, the kind of card, with what it did under "Done by"
        self.assert_text("Open rostering for one team", f"#action-{card.id} h3")
        self.assert_text("Sloppy Discs can add players until", f"#action-{card.id} li")
        # The dismissed card isn't counted: the asker never sees it
        self.assertEqual(
            "Conversation (3) · 2 from Hub AI", self.get_text("#conversation-heading").strip()
        )
        self.assert_element_absent("#cards-waiting")
        self.fits("done", [(1280, 2000), (390, 3600)])

    def test_steps_the_asker_can_follow_end_the_ticket(self) -> None:
        Ticket.objects.filter(pk=self.ticket.pk).update(
            title="How do I add a player to our roster?",
            description="We want to add Ravi to Sloppy Discs for KA State Open.",
        )
        guide = [dict(SOURCES[0], label="Hub guide: Adding players to a roster")]
        self.reply(public_text=STEPS, private_text="", sources=guide)
        self.see(self.asker)
        self.click("#ai-solved")
        self.wait_for_text("Ticket resolved", "#ai-status", timeout=10)
        self.assertEqual(["ai-reply"], self.timeline())
        self.fits("selfserve", [(1280, 1200), (390, 2000)])

    def test_toast_only_when_the_card_is_out_of_view(self) -> None:
        self.reply()
        for _ in range(12):
            TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="Noted.")
        self.see(self.asker)
        self.phone()
        self.count_saves(1500)
        self.execute_script("document.getElementById('ai-solved').click()")
        self.execute_script("window.scrollTo(0, document.body.scrollHeight)")
        self.wait_for_element("#ai-toast", timeout=10)
        self.assert_text("Ticket resolved", "#ai-toast")
        self.snap("ai-asker-toast-phone")
        self.sleep(1)
        self.click('#ai-toast button:contains("Undo")')
        self.wait_for_element_absent("#ai-toast", timeout=10)
        self.wait_for_focus("ai-solved")
        self.status_is("PRG")

    def test_a_double_tap_does_one_thing(self) -> None:
        self.reply()
        self.see(self.asker)
        self.phone()
        self.count_saves(1500)

        self.double_tap("#ai-solved", "Ticket resolved", saves=1)
        self.status_is("RES")
        self.double_tap("#ai-undo", "Ticket reopened", saves=2, more=False)
        self.status_is("PRG")
        self.double_tap("#ai-need-help", "Thanks.", saves=3)
        self.status_is("PRG")
        self.assertEqual("need_help", TicketAIReply.objects.get().choice)

    def test_a_press_right_after_a_save_is_ignored(self) -> None:
        self.reply()
        self.see(self.asker)
        self.count_saves(0)
        self.driver.execute_async_script("""const done = arguments[arguments.length - 1];
            document.getElementById("ai-solved").click();
            const timer = setInterval(() => {
              const undo = document.getElementById("ai-undo");
              if (!undo) return;
              clearInterval(timer);
              undo.click();
              setTimeout(done, 100);
            }, 20);""")
        self.assertEqual(1, self.saves())
        self.sleep(1)
        self.click("#ai-undo")
        self.wait_for_text("Ticket reopened", "#ai-status", timeout=10)
        self.assertEqual(2, self.saves())

    def stale(self, button: str) -> None:
        self.wait_for_element(button, timeout=10)
        self.click(button)
        self.wait_for_text("The team has already updated this ticket.", "#ai-status", timeout=10)
        self.wait_for_focus("ai-status")
        self.assert_attribute("#ai-status", "tabindex", "-1")
        self.assert_attribute("#ai-status", "aria-live", "off")
        for gone in ["#ai-solved", "#ai-need-help", "#ai-undo", "#ai-toast"]:
            self.assert_element_not_visible(gone)
        self.status_is("RES")

    def staff_resolves(self) -> None:
        Ticket.objects.filter(id=self.ticket.id).update(status="RES", resolved_at=timezone.now())

    def test_stale_page_solved(self) -> None:
        self.reply()
        self.see(self.asker)
        self.wait_for_element("#ai-solved", timeout=10)
        self.staff_resolves()
        self.stale("#ai-solved")
        self.phone()
        self.shot("ai-asker-stale-phone", 390, 844)

    def test_stale_page_need_help(self) -> None:
        self.reply()
        self.see(self.asker)
        self.wait_for_element("#ai-need-help", timeout=10)
        self.staff_resolves()
        self.stale("#ai-need-help")

    def test_need_help_after_solving_in_another_tab_says_solved(self) -> None:
        self.reply()
        self.see(self.asker)
        self.wait_for_element("#ai-need-help", timeout=10)
        self.staff_resolves()
        self.ticket.refresh_from_db()
        TicketAIReply.objects.update(choice="solved", solved_at=self.ticket.resolved_at)
        self.click("#ai-need-help")
        self.wait_for_element("#ai-undo", timeout=10)
        self.assert_text("Ticket resolved", "#ai-status")
        self.assert_text_not_visible("already updated", "#ai-status")
        self.wait_for_focus("ai-undo")
        self.assert_attribute("#ai-status", "aria-live", "polite")

    def test_stale_page_undo(self) -> None:
        self.staff_resolves()
        self.ticket.refresh_from_db()
        self.reply(choice="solved", solved_at=self.ticket.resolved_at)
        self.see(self.asker)
        self.wait_for_element("#ai-undo", timeout=10)
        self.staff_resolves()
        self.stale("#ai-undo")

    def test_another_ticket_starts_clean(self) -> None:
        self.reply()
        other = Ticket.objects.create(
            title="Another question", description="Hello", created_by=self.asker
        )
        self.reply(ticket=other)
        self.see(self.asker)
        self.click("#ai-solved")
        self.wait_for_element("#ai-undo", timeout=10)
        self.sleep(1)
        self.click("#ai-undo")
        self.wait_for_text("Ticket reopened", "#ai-status", timeout=10)

        self.execute_script(
            """window.__same = true;
            history.pushState({}, "", arguments[0]);
            dispatchEvent(new PopStateEvent("popstate"));""",
            f"/tickets/{other.id}",
        )
        self.wait_for_text("Another question", "#ticket-header", timeout=10)
        self.wait_for_element("#ai-solved", timeout=10)
        self.assertTrue(self.execute_script("return window.__same"))
        # An empty line has no size, so Selenium calls it hidden.
        self.assertEqual(
            "", self.execute_script("return document.getElementById('ai-status').textContent")
        )
        self.assertFalse(
            self.execute_script(
                "return document.getElementById('ai-reply').contains(document.activeElement)"
            )
        )

    def test_source_links(self) -> None:
        self.reply()
        self.see(self.asker)
        for href in ["/about", "/dashboard"]:
            link = f'#ai-reply a[href="{href}"]'
            self.assert_attribute(link, "target", "_blank")
            self.assert_attribute(link, "rel", "noopener noreferrer")
            self.assertIn(
                "(opens in a new tab)", self.get_element(link).get_attribute("textContent")
            )

        self.see(self.staff)
        self.assert_text("Asker's payments", "#ai-reply-private")
        self.assert_element_absent('#ai-reply a[href="/dashboard"]')
        self.assertNotIn("Your payments", self.get_text("#ai-reply"))
        self.assert_element('#ai-reply a[href="/about"]')

    def test_failed_button_says_so_and_changes_nothing(self) -> None:
        self.reply()
        self.slow_requests("/ai-reply/choice", 0, status=500)
        self.see(self.asker)
        self.click("#ai-solved")
        self.wait_for_text("That didn't work. Please try again.", "#ai-reply", timeout=10)
        self.assert_element("#ai-solved")
        self.assert_element("#ai-need-help")
        self.assert_element_absent("#ai-toast")
        self.wait_for_focus("ai-solved")
        self.status_is("OPN")

    def test_buttons_are_disabled_while_saving(self) -> None:
        self.reply()
        self.see(self.asker)
        self.wait_for_element("#ai-solved", timeout=10)
        self.phone()
        self.count_saves(3000)
        self.click("#ai-solved")
        self.assert_text("Saving…", "#ai-solved")
        self.assert_attribute("#ai-solved", "aria-disabled", "true")
        self.assert_attribute("#ai-need-help", "aria-disabled", "true")
        self.snap("ai-asker-saving-phone")
        for button in ["#ai-solved", "#ai-need-help"]:
            self.execute_script("document.querySelector(arguments[0]).click()", button)
        self.wait_for_element("#ai-undo", timeout=10)
        self.assertEqual(1, self.saves())

    def test_rating_says_it_is_saving(self) -> None:
        self.reply(mode="shadow")
        self.see(self.staff)
        self.wait_for_element("#ai-rating", timeout=10)
        self.count_saves(2000)
        self.click('#ai-rating [data-rating="right"]')
        self.assert_text("Saving…", '#ai-rating [data-rating="right"]')
        self.execute_script("document.querySelector('[data-rating=\\'wrong\\']').click()")
        self.wait_for_element('[data-rating="right"][aria-pressed="true"]', timeout=10)
        self.assertEqual(1, self.saves())

    def test_need_help_message(self) -> None:
        self.reply()
        self.see(self.asker)
        self.click("#ai-need-help")
        self.wait_for_text("Thanks. The team will reply here.", "#ai-status", timeout=10)
        self.assert_element_not_visible("#ai-need-help")
        self.assert_element("#ai-solved")
        self.wait_for_focus("ai-solved")
        self.status_is("OPN")
        self.assertEqual("need_help", TicketAIReply.objects.get().choice)
        self.shot("ai-asker-need-help-phone", 390, 844)

        self.see(self.staff)
        self.assert_text("Asker: Still needs help", "#ai-reply")
        self.assert_text(
            "Only the asker and the India Ultimate team can see this", "#ai-reply-private"
        )
        self.assertNotIn("Only you", self.get_text("#ai-reply"))
        self.shot("ai-handler-live", 1280, 900)
        self.shot("ai-handler-live-phone", 390, 844)
        self.assert_element_absent("#ai-solved")
        self.assert_element_absent("#ai-rating")
        self.assert_element("#ai-details")

    def test_resolved_another_way_shows_no_buttons(self) -> None:
        self.reply()
        self.ticket.status = Ticket.Status.RESOLVED
        self.ticket.save()
        self.see(self.asker)
        self.assert_text(PUBLIC, "#ai-reply")
        for absent in ["#ai-solved", "#ai-need-help", "#ai-undo"]:
            self.assert_element_absent(absent)

    def test_other_reader_sees_public_part_only(self) -> None:
        self.reply()
        TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="Looking.")
        self.see(self.reader)
        self.assert_text(PUBLIC, "#ai-reply")
        for absent in [
            "#ai-reply-private",
            "#ai-solved",
            "#ai-need-help",
            "#ai-rating",
            "#ai-details",
        ]:
            self.assert_element_absent(absent)
        card = self.get_text("#ai-reply")
        for hidden in [PRIVATE, "Only you", "Your payments"]:
            self.assertNotIn(hidden, card)
        self.shot("ai-reader", 1280, 900)

    def test_handler_shadow_rates(self) -> None:
        self.reply(mode="shadow")
        self.see(self.asker)
        self.assert_element_absent("#ai-reply")

        self.see(self.staff)
        self.assert_text("Staff only · not shown to the asker", "#ai-reply")
        self.assert_text(PRIVATE, "#ai-reply-private")
        self.assert_text(
            "Private part: the asker would see this, other readers wouldn't", "#ai-reply-private"
        )
        self.assertNotIn("Only you", self.get_text("#ai-reply"))
        self.assert_element_absent("#ai-solved")
        details = self.get_element("#ai-details")
        self.assertIsNone(details.get_attribute("open"))
        for rating in ["right", "wrong", "should_not"]:
            button = self.get_element(f'#ai-rating [data-rating="{rating}"]')
            self.assertGreaterEqual(button.size["height"], 44)
            self.assertEqual("false", button.get_attribute("aria-pressed"))
        self.shot("ai-shadow", 1280, 900)

        self.click('#ai-rating [data-rating="wrong"]')
        self.wait_for_element('[data-rating="wrong"][aria-pressed="true"]', timeout=10)
        self.click('#ai-rating [data-rating="should_not"]')
        self.wait_for_element('[data-rating="should_not"][aria-pressed="true"]', timeout=10)
        self.assert_element('[data-rating="wrong"][aria-pressed="false"]')
        self.assertEqual(
            "should_not", self.execute_script("return document.activeElement.dataset.rating")
        )
        self.assertEqual("should_not", TicketAIReply.objects.get().rating)

        self.click("#ai-details summary")
        self.assert_text("Lookups", "#ai-details")
        self.assert_text("8 seconds", "#ai-details")
        self.assertNotIn("claude", self.get_text("#ai-reply").lower())
        self.shot("ai-shadow-phone", 390, 844)
        self.shot("ai-shadow-phone-rating", 390, 844, "#ai-rating")

    def test_asker_who_handles_sees_one_card(self) -> None:
        self.ticket.created_by = self.staff
        self.ticket.save()
        self.reply(choice="need_help")
        self.see(self.staff)
        self.assertEqual(1, len(self.find_elements("#ai-reply")))
        self.assert_element("#ai-solved")
        self.assert_element("#ai-details")
        self.assert_text("Only you and the India Ultimate team can see this", "#ai-reply-private")
        self.assert_text("Thanks. The team will reply here.", "#ai-reply")
        self.assertNotIn("Asker:", self.get_text("#ai-reply"))

    def test_text_is_plain_and_wraps(self) -> None:
        self.reply(
            public_text="<img src=x onerror=alert(1)> **bold** " + "x" * 120,
            private_text="आपका भुगतान 3 दिसंबर को हो गया था, इसलिए आपकी सदस्यता सक्रिय है। "
            "कॉलेज आईडी अपलोड करने के लिए सदस्यता पेज पर जाएँ।",
        )
        self.see(self.asker)
        self.assert_text("<img src=x onerror=alert(1)> **bold**", "#ai-reply")
        self.assert_element_absent("#ai-reply img")
        self.shot("ai-hindi-phone", 390, 844)

    def test_list_marker(self) -> None:
        self.reply()
        other = Ticket.objects.create(
            title="Jersey number change for the whole team before Sectionals",
            description="Please help",
            created_by=self.asker,
        )
        self.reply(ticket=other, choice="need_help")
        trial = Ticket.objects.create(
            title="Refund for a tournament my team withdrew from",
            description="Please help",
            created_by=self.asker,
        )
        self.reply(ticket=trial, mode="shadow")
        self.sign_in_as(self.staff)
        self.open(f"{APP_URL}/tickets")
        self.wait_for_element("ul.stagger li", timeout=20)
        markers = [m.text for m in self.find_elements("[data-ai-reply]")]
        self.assertEqual(["AI trial reply", "AI replied · needs help", "AI replied"], markers)
        self.shot("ai-list", 1280, 900, "h1")
        self.shot("ai-list-phone", 390, 844, "ul.stagger")

        self.sign_in_as(self.reader)
        self.open(f"{APP_URL}/tickets")
        self.wait_for_element("ul.stagger li", timeout=20)
        self.assert_element_absent("[data-ai-reply]")

    def see_ask_ai(self) -> None:
        self.fake_json("/ai/enabled", {"enabled": True})
        self.see(self.staff)
        self.wait_for_element("#ask-ai-prepare")

    def ask_ai_is_blocked(self, text: str, refusal: str) -> None:
        self.wait_for_text(text, "#staff-note")
        self.assertEqual("true", self.get_attribute("#ask-ai-prepare", "aria-disabled"))
        self.click("#ask-ai-prepare")
        self.sleep(1)
        # A click would have reached the server, which refuses with this
        self.assert_text_not_visible(refusal)
        self.assert_text(text, "#staff-note")

    def test_ask_ai_waits_for_a_queued_run(self) -> None:
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.see_ask_ai()
        self.ask_ai_is_blocked(
            "Hub AI is looking at this ticket.", "The AI is already working on this ticket"
        )
        self.shot("ask-ai-working", 1280, 800, "#staff-tools")

    def test_ask_ai_frees_itself_when_the_run_ends(self) -> None:
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.see_ask_ai()
        self.wait_for_text("Hub AI is looking at this ticket.", "#staff-note")
        # The run ends while the page stays open: no reload
        Task.objects.filter(type=Task.TaskType.TICKET_AGENT_ACTION).update(
            completed_at=timezone.now()
        )
        self.wait_for_text_not_visible(
            "Hub AI is looking at this ticket.", "#staff-note", timeout=20
        )
        self.assertIsNone(self.get_attribute("#ask-ai-prepare", "aria-disabled", hard_fail=False))

    def test_the_click_note_goes_when_the_run_ends(self) -> None:
        self.fake_json("/actions/ask-ai", {"message": "Asked the AI to prepare a card"})
        self.see_ask_ai()
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.click("#ask-ai-prepare")
        self.wait_for_text("Hub AI is looking at this ticket.", "#staff-note")
        # The run ends by asking the asker: the page says so, not that the AI is looking
        Task.objects.update(completed_at=timezone.now())
        TicketQuestion.objects.create(
            ticket=self.ticket,
            intro="Which college are you in?",
            fields=[{"key": "college", "label": "College", "help": "", "kind": "text"}],
        )
        self.wait_for_text("Waiting for the asker's answers…", "#staff-note", timeout=20)
        self.assertEqual("Hub AI asked 1 question.", self.text_of("#ai-news"))
        self.assert_text_not_visible("Hub AI is looking at this ticket.", "#staff-note")

    def test_no_looking_note_when_the_run_ended_before_the_page_looked(self) -> None:
        # Asked, but the run was skipped or done by the time the page looked again
        self.fake_json("/actions/ask-ai", {"message": "Asked the AI to prepare a card"})
        self.see_ask_ai()
        self.click("#ask-ai-prepare")
        self.sleep(3)
        self.assert_text_not_visible("Hub AI is looking at this ticket.", "#staff-note")
        self.assertIsNone(self.get_attribute("#ask-ai-prepare", "aria-disabled", hard_fail=False))

    def test_ask_ai_frees_itself_when_the_asker_answers(self) -> None:
        question = TicketQuestion.objects.create(
            ticket=self.ticket,
            intro="Which college are you in?",
            fields=[{"key": "college", "label": "College", "help": "", "kind": "text"}],
        )
        self.see_ask_ai()
        self.wait_for_text("Waiting for the asker's answers…", "#staff-note")
        # They answer while the page stays open: no reload
        TicketQuestion.objects.filter(pk=question.pk).update(status=TicketQuestion.Status.ANSWERED)
        self.wait_for_text_not_visible(
            "Waiting for the asker's answers…", "#staff-note", timeout=45
        )
        self.assertIsNone(self.get_attribute("#ask-ai-prepare", "aria-disabled", hard_fail=False))

    def test_ask_ai_waits_for_the_askers_answers(self) -> None:
        TicketQuestion.objects.create(
            ticket=self.ticket,
            intro="Which college are you in?",
            fields=[{"key": "college", "label": "College", "help": "", "kind": "text"}],
        )
        self.see_ask_ai()
        self.ask_ai_is_blocked(
            "Waiting for the asker's answers…", "This ticket is waiting for the asker's answers"
        )
        self.shot("ask-ai-asking", 1280, 800, "#staff-tools")

    def test_ask_ai_stays_blocked_after_a_reload(self) -> None:
        # The test server's AI is off, so this stands in for its answer and its queued run
        self.fake_json("/actions/ask-ai", {"message": "Asked the AI to prepare a card"})
        self.see_ask_ai()
        self.assertIsNone(self.get_attribute("#ask-ai-prepare", "aria-disabled", hard_fail=False))
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        self.click("#ask-ai-prepare")
        self.wait_for_text("Hub AI is looking at this ticket.", "#staff-note")
        self.assertEqual("true", self.get_attribute("#ask-ai-prepare", "aria-disabled"))
        self.refresh()
        self.wait_for_element("#ask-ai-prepare")
        self.ask_ai_is_blocked(
            "Hub AI is looking at this ticket.", "The AI is already working on this ticket"
        )
