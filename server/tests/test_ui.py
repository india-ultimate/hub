import datetime
import email
import json
import os
import random
import re
import tempfile
import zlib
from contextlib import ExitStack
from email.utils import getaddresses
from importlib import import_module
from pathlib import Path
from typing import Any, cast

import pytest
from django.apps import apps
from django.conf import settings
from django.test import Client
from django.utils.timezone import now
from selenium.webdriver.common.keys import Keys
from seleniumbase import BaseCase

from hub.settings import BASE_DIR
from server.accreditation.models import Accreditation
from server.committee.models import Committee, Role
from server.core.models import Guardianship, OTPAttempt, Player, Team, User
from server.duplicates.players.clusters import close_finished, detect_and_create
from server.duplicates.players.emails import notify
from server.duplicates.players.flow import dismiss, merge_pair, request_merge, request_staff
from server.duplicates.players.identity import mask_email
from server.duplicates.players.models import (
    AccountMerge,
    ClusterEvent,
    ClusterMember,
    DuplicateCluster,
    EmailAlias,
)
from server.forms.models import Form, FormResponse
from server.registration.models import RosterEntry
from server.season.models import Season
from server.servicerequests.models import ServiceRequestStatus
from server.subscription import sponsorship
from server.task.models import Task
from server.tests.base import rules_certificate_pdf, seed_seasons, wfdf_certificate_pdf
from server.tests.localserver import APP_URL, DJANGO_URL, running_test_server
from server.tests.razorpay_checkout import complete_razorpay_test_payment
from server.tests.test_payment_accounts import open_event
from server.tests.utils import create_empty_directory
from server.ticket.actions.runner import prepare
from server.ticket.models import Ticket, TicketAction, TicketMessage, TicketQuestion
from server.tournament.models import Event, Registration, Tournament
from server.transaction.models import (
    RazorpayRefund,
    RazorpayTransaction,
    RazorpayTransactionPlayer,
)
from server.utils import today

MAIL_DIR = BASE_DIR.joinpath("tmp")
# Django's file backend appends each message to the file after a line of 79
# dashes.
MAIL_SEPARATOR = "-" * 79
CODE = re.compile(r"<strong[^>]*>\s*(\d{6})\s*</strong>")
MERGE_PATH = re.compile(r"/merge-accounts/[\w-]+")


def mail_to(address: str) -> list[str]:
    """Bodies of every mail the servers wrote to `address`, newest first.

    Headers are parsed, never searched: the Message-ID holds the server's
    PID, and six digits of it would pass for a code. The To header is
    parsed into addresses and compared whole, so one address is never
    mistaken for another it merely contains (`sharma@x.com` inside
    `rahul.sharma@x.com`).
    """
    found = []
    files = sorted(MAIL_DIR.glob("*"), key=lambda path: (path.stat().st_mtime_ns, path.name))
    for path in files:
        for chunk in path.read_text().split(MAIL_SEPARATOR):
            if not chunk.strip():
                continue
            message = email.message_from_string(chunk.lstrip("\n"))
            recipients = {addr.lower() for _, addr in getaddresses([message.get("To") or ""])}
            if address.lower() not in recipients:
                continue
            found.append(
                "".join(
                    cast(bytes, part.get_payload(decode=True)).decode(
                        part.get_content_charset() or "utf-8"
                    )
                    for part in message.walk()
                    if not part.is_multipart()
                    and part.get_content_type() in ("text/plain", "text/html")
                )
            )
    return list(reversed(found))


def test_mail_to_matches_whole_addresses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One address must never see mail sent to another it is merely a
    substring of. No servers or database needed: a mail file is written
    directly, the way the file-based email backend would write one."""
    monkeypatch.setattr(f"{__name__}.MAIL_DIR", tmp_path)
    (tmp_path / "20260923-000000.log").write_text(
        'Content-Type: text/plain; charset="utf-8"\n'
        "MIME-Version: 1.0\n"
        "Subject: Test\n"
        "From: noreply@example.com\n"
        "To: rahul.sharma@x.com\n"
        "Date: Wed, 23 Sep 2026 00:00:00 -0000\n"
        "Message-ID: <123.456@host>\n"
        "\n"
        "hello\n"
    )

    assert mail_to("sharma@x.com") == []  # noqa: S101 — the check this test exists for
    assert mail_to("rahul.sharma@x.com") == ["hello\n"]  # noqa: S101


def latest_code(address: str) -> str:
    for body in mail_to(address):
        match = CODE.search(body)
        if match:
            return match.group(1)
    raise AssertionError(f"no code in any mail to {address}")


def queued_mail(to: str | None = None) -> list[dict[str, Any]]:
    """Emails queued for the task worker, which never runs in these tests."""
    tasks = Task.objects.filter(type=Task.TaskType.SEND_EMAIL).order_by("id")
    return [task.data for task in tasks if to is None or to in task.data.get("to", [])]


def merge_path(text: str) -> str:
    """The group page a link points at, on whichever host sent it."""
    match = MERGE_PATH.search(text)
    if match is None:
        raise AssertionError("no merge link in the text")
    return match.group(0)


def make_player(
    address: str,
    first: str = "Rahul",
    last: str = "Sharma",
    city: str = "Bengaluru",
    institution: str = "",
) -> User:
    # A phone of its own: phone is a detection rule, and one shared number
    # would pull unrelated people into one (blocked, so unsaved) group.
    phone = f"9{zlib.crc32(address.encode()) % 10**9:09d}"
    user = User.objects.create(
        username=address, email=address, first_name=first, last_name=last, phone=phone
    )
    Player.objects.create(
        user=user,
        date_of_birth=datetime.date(1995, 6, 15),
        gender=Player.GenderTypes.MALE,
        match_up=Player.MatchupTypes.MALE,
        city=city,
        educational_institution=institution,
    )
    return user


def create_login_user() -> tuple[str, str, int]:
    username = "jagdeep@indiaultimate.org"
    password = "password"
    user = User.objects.create(
        username=username,
        email=username,
        first_name="Jagdeep",
        last_name="Chatterjee",
        phone="9898234512",
    )
    user.set_password(password)
    user.save()
    return username, password, user.id


def create_duplicate_accounts() -> tuple[User, User]:
    """Two accounts for one person: same name and date of birth, and one
    detail they disagree about, so the review step has something to ask."""
    keep = make_player("rahul.sharma@gmail.com", city="Chennai")
    absorb = make_player("rahul@iitb.ac.in", city="Bengaluru")
    return keep, absorb


def create_event(title: str) -> Event:
    today = now()
    days = random.randint(30, 100)  # noqa: S311
    start = (datetime.timedelta(days=days) + today).date()
    end = (datetime.timedelta(days=days + 2) + today).date()
    team_reg_start = today - datetime.timedelta(days=14)
    team_reg_end = today - datetime.timedelta(days=7)
    player_reg_start = team_reg_end + datetime.timedelta(days=1)
    player_reg_end = end - datetime.timedelta(days - 1)
    return Event.objects.create(
        title=title,
        start_date=start,
        end_date=end,
        team_registration_start_date=team_reg_start,
        team_registration_end_date=team_reg_end,
        player_registration_start_date=player_reg_start,
        player_registration_end_date=player_reg_end,
    )


FOLLOWING = "You'll get an email when someone replies or the status changes."


@pytest.mark.django_db(transaction=True)
class TestIntegration(BaseCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        # One Django and one webpack server for the whole class: starting them
        # is most of each test's time. The database is still flushed and the
        # mail folder still emptied between tests.
        cls.servers = ExitStack()
        cls.servers.enter_context(running_test_server())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.servers.close()
        super().tearDownClass()

    def setUp(self, masterqa_mode: bool = False) -> None:
        super().setUp()
        create_empty_directory(MAIL_DIR)

    def tearDown(self) -> None:
        super().tearDown()
        create_empty_directory(MAIL_DIR)

    def sign_in_as(self, user: User) -> None:
        """Signed in without the login screens: the session is made in this
        process and handed to the browser, since both use one database."""
        client = Client()
        client.force_login(user)
        self.open(DJANGO_URL)  # the cookie needs a page on the host first
        self.delete_all_cookies()
        self.driver.add_cookie(
            {
                "name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                "path": "/",
            }
        )
        # Pick up a CSRF cookie too, as a real first visit would.
        self.open(DJANGO_URL)

    def slow_requests(self, path_suffix: str, ms: int, status: int | None = None) -> None:
        """From the next page load on, fetches whose path ends in
        `path_suffix` wait `ms`, or answer an empty `status` at once."""
        reply = (
            f"new Response(null, {{status: {status}}})"
            if status is not None
            else "original(...args)"
        )
        js = f"""
        window.__slowed = true;
        const original = window.fetch.bind(window);
        window.fetch = (...args) => {{
          const input = args[0];
          const url = new URL(input instanceof Request ? input.url : String(input), location.href);
          if (!url.pathname.endsWith({path_suffix!r})) return original(...args);
          const signal = args[1] && args[1].signal;
          return new Promise((resolve, reject) => {{
            if (signal && signal.aborted) return reject(signal.reason);
            const timer = setTimeout(() => resolve({reply}), {ms});
            // A fetch with a timeout gives up on its own, as a real one does
            if (signal) signal.addEventListener("abort", () => {{
              clearTimeout(timer);
              reject(signal.reason);
            }});
          }});
        }};
        """
        if self.browser == "firefox":
            self.driver.script.add_preload_script(f"() => {{ {js} }}")
        else:
            self.driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": js})

    def fake_json(self, path_suffix: str, body: dict[str, Any]) -> None:
        """From the next page load on, fetches whose path ends in
        `path_suffix` answer `body` as JSON without reaching the server."""
        reply = (
            f"new Response(JSON.stringify({json.dumps(body)}), "
            '{status: 200, headers: {"Content-Type": "application/json"}})'
        )
        js = f"""(() => {{
        const original = window.fetch.bind(window);
        window.fetch = (...args) => {{
          const input = args[0];
          const url = new URL(input instanceof Request ? input.url : String(input), location.href);
          if (!url.pathname.endsWith({path_suffix!r})) return original(...args);
          return Promise.resolve({reply});
        }};
        }})();
        """
        if self.browser == "firefox":
            self.driver.script.add_preload_script(f"() => {{ {js} }}")
        else:
            self.driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": js})

    def sign_in_with_otp(self, address: str) -> None:
        self.click("button#email-otp-tab")
        self.type("input#otp-email", address)
        self.click("button#send-otp-button")
        self.assert_element("input#email-otp-number")
        self.type("input#email-otp-number", latest_code(address))
        self.click("button#validate-otp-button")

    def admin_sign_in(self, address: str, password: str) -> None:
        self.delete_all_cookies()
        self.open(f"{DJANGO_URL}/admin/login/")
        self.type("input#id_username", address)
        self.type("input#id_password", password)
        self.click('input[type="submit"]')
        self.assert_element("#user-tools")

    @pytest.mark.skipif(
        not os.environ.get("RAZORPAY_KEY_ID"), reason="no Razorpay configuration found"
    )
    def test_new_user_login(self) -> None:
        username, password, user_id = create_login_user()
        names = ["NCS 23-24 SW Sectionals (Bangalore)", "NCS 23-24 North Sectionals (Delhi)"]
        for name in names:
            create_event(name)
        # Prices come from the season's plans now, not columns on Season: the
        # page offers only what the catalog has on sale, so seed it.
        seed_seasons()
        import_module("server.migrations.0148_seed_catalog").seed(apps, None)

        self.open(DJANGO_URL)
        self.click_link("Sign in")
        self.click("button#password-tab")
        self.type("input#email", username)
        self.type("input#current-password", f"{password}\n")
        self.assert_element("summary#accordion-heading-actions")
        self.assert_element('a[href="/registration/me"]')
        print("Successfully logged in!")

        self.click('a[href="/registration/me"]')
        self.type("input#first_name", "Jagdeep")
        self.type("input#last_name", "Chatterjee")
        self.type("input#date_of_birth", "2008-01-01")
        self.assert_element("div#date_of_birth-error")
        self.type("input#date_of_birth", "1985-10-01")
        self.select_option_by_text("select#gender", "Male")
        self.type("input#phone", "+919898234512")
        self.select_option_by_text("select#occupation", "Government")
        self.type("input#city", "Bengaluru")
        self.select_option_by_text("select#state_ut", "Karnataka")
        self.assert_element('button:contains("Submit")')
        self.save_screenshot_to_logs("form.png")

        self.click('button:contains("Submit")')
        self.assert_text("Successful Registration")
        player_id = Player.objects.get(user_id=user_id).id

        self.assert_element(f'a[href="/edit/registration/{player_id}"] svg')
        # self.assert_element(f'a[href="/vaccination/{player_id}"]')
        # self.assert_element(f'a[href="/uc-login/{player_id}"]')
        self.assert_element(f'a[href="/subscription/{player_id}"]')
        self.assert_element(f'a[href="/waiver/{player_id}"]')
        print("Successfully registered!")

        self.click(f'a[href="/subscription/{player_id}"]')
        self.assert_element('button:contains("Pay")')

        # Redirect to Razorpay modal (card flow; UPI Collect was removed in 2026)
        complete_razorpay_test_payment(self)
        self.wait_for_element("div#subscription-exist", timeout=45)
        self.assertEqual(
            Player.objects.get(id=player_id).subscriptions.get(is_active=True).tier,
            "regular",
        )
        self.save_screenshot_to_logs("pay-clicked.png")

        self.click("#my-account", timeout=45)
        # self.click(f'a[href="/vaccination/{player_id}"]')
        # self.select_option_by_text("select#name", "Covishield")
        # self.choose_file("input#certificate", "frontend/assets/favico.png")
        # self.click('button:contains("Submit")')
        # self.click("div#root section div")
        self.click(f'a[href="/waiver/{player_id}"]')
        self.js_click("input#waiver")
        self.js_click("input#legal")
        self.click('button:contains("I Agree")')

        self.click("#my-account")
        self.assert_element("div#accordion-body-player dl > div:nth-of-type(7)")
        self.assert_element("div#accordion-body-player dl > div:nth-of-type(8)")
        self.assert_element("div#accordion-body-player dl > div:nth-of-type(9)")

        self.click("summary#accordion-heading-transactions")
        self.assert_element("summary#accordion-heading-transactions")

    # Breaks if: the page stops reading tiers from /api/seasons/{id}/plans,
    # drops a tier, or stops showing the IU ID.
    def test_a_member_can_see_the_four_tiers_and_their_number(self) -> None:
        # An earlier transactional test may have flushed what migrations
        # seeded, so seed the seasons and tiers again (both get_or_create).
        seed_seasons()
        import_module("server.migrations.0148_seed_catalog").seed(apps, None)
        user = make_player("tiers@example.com")
        Player.objects.filter(user=user).update(iu_id="IU-26-0001")
        player_id = Player.objects.get(user=user).id

        self.sign_in_as(user)
        self.open(f"{APP_URL}/subscription/{player_id}")
        self.assert_text("Patron Subscription")
        self.assert_text("Regular Subscription")
        self.assert_text("Community Subscription")
        # Regular starts selected, but nothing is labelled as the one to buy.
        self.assert_text("Selected")
        self.assert_text_not_visible("Recommended")
        # Without a grant, the discounted tier is not shown at all.
        self.assert_text_not_visible("Discounted Subscription")
        self.assert_text("IU-26-0001", "[data-testid='iu-id']")
        self.assert_element_absent("select#year")

        # With one, it takes Regular's place.
        sponsorship.grant(
            Player.objects.get(user=user), Season.objects.get(name="Season 2026-2027")
        )
        self.open(f"{APP_URL}/subscription/{player_id}")
        self.assert_text("Discounted Subscription")
        self.assert_text("Approved for you")
        self.assert_text_not_visible("Regular Subscription")

        self.open(f"{APP_URL}/dashboard")
        self.assert_text("IU-26-0001", "[data-testid='iu-id']")

    # Breaks if: a captain buying for a roster player loses the age warning
    # or the IU ID, which come from fields standing in for the hidden birth date.
    def test_a_captain_sees_the_age_warning_and_iu_id_of_a_roster_player(self) -> None:
        seed_seasons()
        import_module("server.migrations.0148_seed_catalog").seed(apps, None)
        captain = make_player("captain-sub@example.com")
        child = make_player("child-sub@example.com", first="Tiny")
        Player.objects.filter(user=child).update(
            iu_id="IU-26-0099", date_of_birth=now().date() - datetime.timedelta(days=3650)
        )
        child_player = Player.objects.get(user=child)
        team = Team.objects.create(name="Captain Team", slug="captain-team")
        team.admins.add(captain)
        RosterEntry.objects.create(event=create_event("Open"), team=team, player=child_player)

        self.sign_in_as(captain)
        self.open(f"{APP_URL}/subscription/{child_player.id}")
        self.assert_text("IU-26-0099", "[data-testid='iu-id']")
        self.assert_text("atleast 12 years old")

    # Breaks if: saving a minor's profile goes anywhere but the edit endpoint.
    def test_a_guardian_edits_their_child_s_profile(self) -> None:
        guardian = make_player("parent@example.com")
        child = make_player("kid@example.com", first="Tiny", institution="DPS")
        Player.objects.filter(user=child).update(
            date_of_birth=now().date() - datetime.timedelta(days=12 * 366),
            occupation=Player.OccupationTypes.STUDENT,
            state_ut="KA",
        )
        User.objects.filter(id=child.id).update(phone="+919812345678")
        child_player = Player.objects.get(user=child)
        Guardianship.objects.create(relation="LG", user=guardian, player=child_player)

        self.sign_in_as(guardian)
        self.open(f"{APP_URL}/edit/registration/{child_player.id}")
        self.type("input#city", "Mysuru")
        self.click('button:contains("Submit")')
        self.assert_text("Successful Registration")
        child_player.refresh_from_db()
        self.assertEqual("Mysuru", child_player.city)

    # Breaks if: the form stops sending the PDF on its own, stops showing
    # why one was refused, or the details stop showing what was read.
    def test_adding_a_wfdf_academy_certificate(self) -> None:
        user = make_player("player@example.com")
        player = Player.objects.get(user=user)
        folder = Path(tempfile.mkdtemp())
        (folder / "other.pdf").write_bytes(wfdf_certificate_pdf("Rahul Sharma", code="none"))
        issued = datetime.date(2026, 10, 1)
        certificate = folder / "certificate.pdf"
        certificate.write_bytes(
            wfdf_certificate_pdf("Rahul Sharma", issued=issued, expires=datetime.date(2028, 3, 31))
        )

        self.sign_in_as(user)
        self.open(f"{APP_URL}/accreditation/{player.id}")
        self.choose_file("input#certificate", str(folder / "other.pdf"))
        self.click('button:contains("Submit")')
        self.assert_text("We couldn't read this certificate")
        self.assertFalse(Accreditation.objects.exists())

        self.choose_file("input#certificate", str(certificate))
        self.click('button:contains("Submit")')
        self.assert_text("5905130059NR", "dl")
        self.assert_text("31 Mar 2028", "dl")
        self.save_screenshot_to_logs("accreditation-saved.png")
        self.assertEqual(issued, Accreditation.objects.get(player=player).date)

    # Breaks if: a certificate from the old rules.wfdf.sport site stops being
    # read, or its details stop showing without a Certificate Code.
    def test_adding_an_old_rules_wfdf_sport_certificate(self) -> None:
        user = make_player("player@example.com")
        player = Player.objects.get(user=user)
        certificate = Path(tempfile.mkdtemp()) / "certificate.pdf"
        certificate.write_bytes(
            rules_certificate_pdf(
                "Rahul", issued=datetime.date(2026, 5, 20), expires=datetime.date(2027, 11, 20)
            )
        )

        self.sign_in_as(user)
        self.open(f"{APP_URL}/accreditation/{player.id}")
        self.choose_file("input#certificate", str(certificate))
        self.click('button:contains("Submit")')
        self.assert_text("20 Nov 2027", "dl")
        self.assert_text_not_visible("Certificate code", "dl")
        self.save_screenshot_to_logs("old-certificate-saved.png")
        self.assertIsNone(Accreditation.objects.get(player=player).certificate_code)

    # Breaks if: a gap in the season timeline stops being a real answer and
    # starts looking like a failure, or starts offering tiers anyway.
    def test_a_gap_in_the_timeline_offers_nothing(self) -> None:
        seed_seasons()
        import_module("server.migrations.0148_seed_catalog").seed(apps, None)
        user = make_player("gap@example.com")
        player_id = Player.objects.get(user=user).id

        # Move every season into the past, so none covers today, and put them
        # back afterwards: seed_seasons is get_or_create, so it matches on name
        # and would leave shifted dates in place for every test after this one.
        original = {s.pk: (s.start_date, s.end_date) for s in Season.objects.all()}
        shift = datetime.timedelta(days=365 * 20)
        try:
            for pk, (start, end) in original.items():
                Season.objects.filter(pk=pk).update(start_date=start - shift, end_date=end - shift)

            self.sign_in_as(user)
            self.open(f"{APP_URL}/subscription/{player_id}")
            self.assert_text("no subscription season running")
            self.assert_text_not_visible("Regular Subscription")
            self.assert_element_absent("select#year")
        finally:
            for pk, (start, end) in original.items():
                Season.objects.filter(pk=pk).update(start_date=start, end_date=end)

    def test_login_with_otp(self) -> None:
        username, _password, _user_id = create_login_user()

        self.open(DJANGO_URL)
        self.click_link("Sign in")
        self.sign_in_with_otp(username)
        self.assert_element("summary#accordion-heading-actions")
        self.assert_element('a[href="/registration/me"]')

        print("Successfully logged in!")

    def test_login_opened_directly_says_why_a_password_was_refused(self) -> None:
        username, _password, _user_id = create_login_user()
        self.open(f"{APP_URL}/login")
        self.click("button#password-tab")
        self.type("input#email", username)
        self.type("input#current-password", "not-the-password\n")
        self.assert_text("Invalid credentials", '[role="alert"]')

    def test_login_shows_why_a_code_was_refused(self) -> None:
        username, _password, _user_id = create_login_user()
        too_many = "Too many attempts. Try again in 60 minutes."
        # From elsewhere, up to each per-email ceiling.
        for _ in range(10):
            OTPAttempt.objects.create(kind=OTPAttempt.Kind.SEND, email="sent@x.com", ip="1.2.3.4")
        for _ in range(30):
            OTPAttempt.objects.create(kind=OTPAttempt.Kind.GUESS, email=username, ip="1.2.3.4")

        self.open(DJANGO_URL)
        self.click_link("Sign in")
        self.click("button#email-otp-tab")
        self.type("input#otp-email", "sent@x.com")
        self.click("button#send-otp-button")
        self.assert_text(too_many)
        self.assert_element_absent("input#email-otp-number")

        self.type("input#otp-email", username)
        self.click("button#send-otp-button")
        self.assert_element("input#email-otp-number")
        self.type("input#email-otp-number", latest_code(username))
        self.click("button#validate-otp-button")
        self.assert_text(too_many)
        self.assert_element_absent('a[href="/registration/me"]')

    def test_login_explains_a_request_the_server_could_not_read(self) -> None:
        username, _password, _user_id = create_login_user()
        self.open(DJANGO_URL)
        self.click_link("Sign in")
        self.click("button#email-otp-tab")
        self.type("input#otp-email", username)
        self.click("button#send-otp-button")
        self.assert_element("input#email-otp-number")
        # A 422 carries {"detail": ...} and no message.
        self.execute_script("""const fetch = window.fetch;
            window.fetch = (url, options) => url === "/api/otp-login"
              ? Promise.resolve(new Response('{"detail": []}', {status: 422}))
              : fetch(url, options);""")
        self.type("input#email-otp-number", latest_code(username))
        self.click("button#validate-otp-button")
        self.assert_text("Something went wrong. Please try again.")

    # Breaks if: same-inbox verification, the per-keeper code check, the
    # resend wait, or attempt counting; the default field choice, or
    # `resolved` being applied; close_if_done; alias writing (Task 1) or
    # alias sign-in through /otp-login; the kept and merged emails; the
    # `mine` endpoint, the login redirect, or the "merged" headline (Task 3);
    # the confirm dialog appearing before any merge, with or without a
    # conflicting field to choose; the code dialog sending the code as it
    # opens, keeping its own errors and closing once the code is right
    # (redesign).
    def test_merging_three_accounts_end_to_end(self) -> None:
        keeper = make_player("rahul.sharma.demo@gmail.com", city="Chennai")
        # Gmail ignores dots: the same inbox, so signing in proves it.
        same_inbox = make_player("rahulsharmademo@gmail.com", city="")
        other = make_player("rahul.demo@iitb.example", city="Bengaluru", institution="IIT Bombay")
        [group] = detect_and_create()
        rows = {row.user_id: row for row in group.members.all()}
        self.assertEqual(len(rows), 3)
        mine, b, c = rows[keeper.id], rows[same_inbox.id], rows[other.id]

        # Signed out: statuses only, every other address masked.
        self.open(DJANGO_URL)
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        self.assert_element("div#merge-sign-in-prompt")
        self.assert_text_not_visible(same_inbox.email)
        self.assert_text_not_visible(other.email)

        # The login link comes back to the group, not the Dashboard.
        self.click("a#merge-login-link")
        self.sign_in_with_otp(keeper.email)
        self.assert_element("table#merge-table")

        # The same-inbox account confirmed itself when the page loaded, and
        # says why (spec §3) rather than leaving it unexplained.
        self.assert_attribute(f"span#merge-state-{b.pk}", "data-state", "verified")
        self.assert_text("same inbox", f"span#merge-proof-{b.pk}")
        b.refresh_from_db()
        self.assertEqual(b.state, ClusterMember.State.VERIFIED)
        self.assertEqual(b.proof, ClusterMember.Proof.SAME_INBOX)
        self.assertEqual(b.verified_by_id, keeper.id)
        # Still offered: a merge with a guardian linked is staff's to make.
        self.assert_element(f"button#merge-staff-open-{b.pk}")

        # Confirming opens a dialog rather than acting straight away, even
        # with no conflicting field to choose (owner decision).
        self.click(f"button#merge-confirm-{b.pk}")
        self.assert_element(f"button#merge-modal-confirm-{b.pk}")
        self.assert_text("can't be undone")
        self.assert_attribute(f"span#merge-state-{b.pk}", "data-state", "verified")
        self.click(f"button#merge-modal-confirm-{b.pk}")
        self.assert_attribute(f"span#merge-state-{b.pk}", "data-state", "merged")
        self.assertFalse(User.objects.filter(id=same_inbox.id).exists())
        first_merge = AccountMerge.objects.get(cluster=group)
        self.assertEqual(first_merge.record["proof"]["method"], ClusterMember.Proof.SAME_INBOX)
        group.refresh_from_db()
        self.assertTrue(group.is_open)  # the third account is still to come

        # A code, sent by opening the dialog that asks for it. A second ask
        # inside the minute is refused, in the dialog rather than behind it.
        self.click(f"button#merge-send-code-{c.pk}")
        self.assert_element(f"input#merge-code-{c.pk}")  # the dialog is open
        self.assert_element("p#merge-notice")
        self.click(f"button#merge-code-cancel-{c.pk}")
        self.click(f"button#merge-send-code-{c.pk}")
        self.assert_text("Wait a minute", f"p#merge-code-error-{c.pk}")
        self.assertEqual(
            ClusterEvent.objects.filter(member=c, kind=ClusterEvent.Kind.CODE_SENT).count(), 1
        )

        # The code email names the keeper masked, never in full.
        body = mail_to(other.email)[0]
        self.assertIn(mask_email(keeper.email), body)
        self.assertNotIn(keeper.email, body)

        code = latest_code(other.email)
        wrong = f"{(int(code) + 1) % 10**6:06d}"
        self.type(f"input#merge-code-{c.pk}", wrong)
        self.click(f"button#merge-verify-{c.pk}")
        self.assert_text("isn't right", f"p#merge-code-error-{c.pk}")
        c.refresh_from_db()
        self.assertEqual(c.code_attempts, 1)

        # The right code confirms the row and closes the dialog behind it.
        self.type(f"input#merge-code-{c.pk}", code)
        self.click(f"button#merge-verify-{c.pk}")
        self.assert_attribute(f"span#merge-state-{c.pk}", "data-state", "verified")
        self.assert_element_not_visible(f"input#merge-code-{c.pk}")

        # The confirm dialog shows the conflict; the accounts disagree about
        # the city, and the keeper's is preselected.
        self.click(f"button#merge-confirm-{c.pk}")
        self.assert_element(f"fieldset#merge-field-{c.pk}-city")
        self.assert_element(f"input#merge-option-{c.pk}-city-0:checked")
        self.click(f"input#merge-option-{c.pk}-city-1")
        self.click(f"button#merge-modal-confirm-{c.pk}")
        self.assert_attribute(f"span#merge-state-{c.pk}", "data-state", "merged")
        self.assert_text("These accounts were merged.", "p#merge-finished")

        player = Player.objects.get(user=keeper)
        self.assertEqual(player.city, "Bengaluru")
        self.assertEqual(player.educational_institution, "IIT Bombay")  # a blank filled
        group.refresh_from_db()
        self.assertEqual(group.status, DuplicateCluster.Status.RESOLVED)
        self.assertTrue(group.events.filter(kind=ClusterEvent.Kind.CLOSED).exists())
        self.assertEqual(AccountMerge.objects.filter(cluster=group).count(), 2)
        self.assertEqual(
            set(EmailAlias.objects.filter(user=keeper).values_list("email", flat=True)),
            {"rahulsharmademo@gmail.com", "rahul.demo@iitb.example"},
        )
        self.assertEqual(len(queued_mail(to=keeper.email)), 2)  # one kept notice each
        self.assertEqual(len(queued_mail(to=same_inbox.email)), 1)
        self.assertEqual(len(queued_mail(to=other.email)), 1)

        # Nothing is waiting any more.
        self.open(f"{APP_URL}/dashboard")
        self.assert_element("summary#accordion-heading-actions")
        self.assert_element_not_present("div#merge-groups-notice")

        # The absorbed address still signs in, to the kept account. A fresh
        # CSRF cookie needs a page on the Django host first (see setUp's
        # sign_in_as for the same fallback-routing quirk).
        self.delete_all_cookies()
        self.open(DJANGO_URL)
        self.open(f"{APP_URL}/login")
        self.sign_in_with_otp(other.email)
        self.assert_element("summary#accordion-heading-actions")
        self.assertFalse(User.objects.filter(username=other.email).exists())
        self.assertEqual(User.objects.filter(first_name="Rahul").count(), 1)
        print("Merged three accounts end to end!")

    def test_saying_they_are_not_the_same_person(self) -> None:
        keep, absorb = create_duplicate_accounts()
        cluster = detect_and_create()[0]
        mine = ClusterMember.objects.get(cluster=cluster, user=keep)
        theirs = ClusterMember.objects.get(cluster=cluster, user=absorb)

        self.open(DJANGO_URL)

        # Dismissing now needs a signed-in member, so sign in first.
        self.open(f"{APP_URL}/login")
        self.sign_in_with_otp(keep.email)
        self.assert_element("summary#accordion-heading-actions")

        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        # The irreversible warning now lives in the merge dialog, not here.
        self.assert_text("These accounts look like yours.")
        self.click("button#merge-dismiss-button")
        self.click("button#merge-dismiss-confirm")
        self.assert_element("p#merge-finished")

        # The other account's own link still opens for a signed-out
        # viewer. It renders the same words from a different branch of
        # the component (rows.length is 0, not 1, since an anonymous
        # viewer is nobody's own row) - the table of rows is the part
        # that tells them apart, and only this one hides it.
        self.delete_all_cookies()
        self.open(f"{APP_URL}/merge-accounts/{theirs.claim_token}")
        self.assert_element("p#merge-finished")
        self.assert_element_not_present("table#merge-table")

        self.assertEqual(User.objects.filter(id=absorb.id).count(), 1)
        self.assertEqual(User.objects.filter(id=keep.id).count(), 1)
        print("Successfully refused a group that is not one person!")

    # Breaks if: `find_login_user`, the self-address check, or
    # `MAX_OPEN_REQUESTS`; `/merge-accounts/mine` or the Dashboard notice; or
    # the list's cached query surviving a dismiss instead of being
    # invalidated, which would leave the back link showing a stale status.
    def test_starting_a_merge_request(self) -> None:
        keep, absorb = create_duplicate_accounts()

        self.open(DJANGO_URL)

        self.open(f"{APP_URL}/login")
        self.sign_in_with_otp(keep.email)
        self.assert_element("summary#accordion-heading-actions")

        self.open(f"{APP_URL}/dashboard")
        # Both duplicate accounts already have a player profile, so this
        # accordion section starts collapsed.
        self.click("summary#accordion-heading-actions")
        self.click("a#merge-request-link")
        self.assert_element("div#merge-request-keeper")
        # Nothing to say here: the reason is asked for on the merge page, and
        # only of the people who can't reach an inbox.
        self.assert_element_absent("textarea#merge-request-note")
        self.type("input#merge-request-email", "nobody@x.com")
        self.click("button#merge-request-submit")
        self.assert_text("couldn't find an account", "p#merge-request-error")
        self.type("input#merge-request-email", keep.email)
        self.click("button#merge-request-submit")
        self.assert_text("already belongs to this account", "p#merge-request-error")
        EmailAlias.objects.create(email="old.rahul@x.com", user=keep)
        self.type("input#merge-request-email", "old.rahul@x.com")
        self.click("button#merge-request-submit")
        self.assert_text("already belongs to this account", "p#merge-request-error")
        self.type("input#merge-request-email", absorb.email)
        self.click("button#merge-request-submit")
        self.assert_element("table#merge-table")

        group = DuplicateCluster.objects.get(requested_by_id=keep.id)
        self.assertEqual(group.origin, DuplicateCluster.Origin.REQUESTED)
        self.assertEqual(set(group.members.values_list("user_id", flat=True)), {keep.id, absorb.id})
        token = group.members.get(user=keep).claim_token

        # The Dashboard cached an empty merge list a moment ago, and the list
        # is cached for a minute. Walk there by SPA link, as a person does -
        # a reload would refetch everything and hide a missed invalidation.
        self.click("a#merge-back-to-list")
        self.assert_element("table#merge-list-table")
        self.assert_element(f"tr#merge-list-row-{token}")
        print("Successfully started a merge from the Dashboard!")

        # Three open requests is the most; a fourth is refused and makes nothing.
        extras = [
            request_merge(keep, make_player(f"extra{n}@x.com", first=f"Extra{n}").email, "")
            for n in (1, 2)
        ]
        groups = DuplicateCluster.objects.count()
        self.open(f"{APP_URL}/merge-accounts/new")
        self.type("input#merge-request-email", make_player("fourth@x.com", first="Fourth").email)
        self.click("button#merge-request-submit")
        self.assert_text("You already have 3 merge requests open", "p#merge-request-error")
        self.assertEqual(DuplicateCluster.objects.count(), groups)

        # The Dashboard's notice now opens the list page, which links to each
        # group; the group page itself is one hop further than it was. Pick
        # this group's own row by token, so the click is proven to land on
        # this group and not merely on some row.
        self.open(f"{APP_URL}/dashboard")
        self.assert_element("div#merge-groups-notice")
        self.click("div#merge-groups-notice a")
        self.assert_element("table#merge-list-table")
        self.assert_element(f"tr#merge-list-row-{token}")
        self.assert_text("Ready to review", f"tr#merge-list-row-{token}")
        self.click(f"tr#merge-list-row-{token} a")
        self.assert_element("table#merge-table")
        self.assert_text(absorb.email, "table#merge-table")

        # Cancelling changes what the list should show for this group. The
        # list's query is cached for a minute; the actions on this page must
        # invalidate it, not just refetch their own.
        self.click("button#merge-dismiss-button")
        self.click("button#merge-dismiss-confirm")
        self.assert_element("p#merge-finished")

        # The back link is an SPA link, not a reload - it must show the new
        # state itself, not whatever the list last cached.
        self.click("a#merge-back-to-list")
        self.assert_element("table#merge-list-table")
        self.assert_text("Closed", f"tr#merge-list-row-{token}")

        # A group whose link has expired waits on nobody: the Dashboard stops
        # counting it, and the list says so and points at starting again -
        # a link that must sit above the row's own link to be clickable.
        expired, live = extras
        ClusterMember.objects.filter(pk=expired.pk).update(
            expires_at=now() - datetime.timedelta(days=1)
        )
        self.open(f"{APP_URL}/dashboard")
        self.assert_text("1 account waiting", "div#merge-groups-notice")
        self.click("div#merge-groups-notice a")
        self.assert_text("Link expired", f"tr#merge-list-row-{expired.claim_token}")
        self.assert_text("Ready to review", f"tr#merge-list-row-{live.claim_token}")
        self.click(f"a#merge-list-start-again-{expired.claim_token}")
        self.assert_element("input#merge-request-email")

    # Breaks if: `_visible_rows` or the masking in `_serialize`; `can_act`,
    # Row.actionable() or expiry gating; the wrong-account message (Task 3);
    # the back link showing for anyone but a signed-in member of the group
    # (it keys off `signed_in_as`, not merely being signed in somewhere);
    # the emailed link opening the wrong account's own row once its owner is
    # signed in (step 1b, using the actual link build_messages sent them);
    # a page load that writes state. It does NOT cover build_messages
    # assigning one member's `claim_token` to another's email — nothing on
    # the page renders differently by which token opened it, only by who is
    # signed in — so that mapping bug would show no symptom here.
    def test_who_sees_what(self) -> None:
        keeper = make_player("kiran@x.com", first="Kiran", last="Rao")
        other = make_player("kiran.rao@y.com", first="Kiran", last="Rao")
        outsider = make_player("zoya@x.com", first="Zoya", last="Khan")
        merged_keeper = make_player("arjun@x.com", first="Arjun", last="Mehta")
        merged_other = make_player("arjun.m@y.com", first="Arjun", last="Mehta")
        dismisser = make_player("meera@x.com", first="Meera", last="Iyer")
        make_player("meera.i@y.com", first="Meera", last="Iyer")
        gone_keeper = make_player("farah@x.com", first="Farah", last="Khan")
        gone_other = make_player("farah.k@y.com", first="Farah", last="Khan")
        groups: dict[int, DuplicateCluster] = {}
        for g in detect_and_create():
            first_member = g.members.order_by("id").first()
            assert first_member is not None  # noqa: S101 — every cluster here has 2+ members
            assert first_member.user_id is not None  # noqa: S101 — freshly seeded, never gone
            groups[first_member.user_id] = g
        open_group, done, dismissed, resolved_by_deletion = (
            groups[keeper.id],
            groups[merged_keeper.id],
            groups[dismisser.id],
            groups[gone_keeper.id],
        )

        # A group already merged, and one already dismissed.
        ClusterMember.objects.filter(cluster=done, user=merged_other).update(
            state=ClusterMember.State.VERIFIED,
            verified_by_id=merged_keeper.id,
            verified_at=now(),
            proof=ClusterMember.Proof.EMAIL_CODE,
        )
        merge_pair(done, merged_keeper, merged_other.id, actor=merged_keeper)
        dismiss(dismissed, dismisser)

        # A group resolved because the other account was deleted outside any
        # merge (spec §13) — not the same thing, and must not be shown as one.
        gone_other.delete()
        close_finished()

        notify(open_group)
        mine = open_group.members.get(user=keeper)
        theirs = open_group.members.get(user=other)

        def states() -> list[str]:
            return list(open_group.members.order_by("id").values_list("state", flat=True))

        before = states()

        # 1. The group email's own link, signed out: statuses, masked, no actions.
        [mail] = queued_mail(to=other.email)
        self.open(DJANGO_URL)
        self.open(f"{APP_URL}{merge_path(mail['html_content'])}")
        self.assert_element("table#merge-table")
        self.assert_text_not_visible(keeper.email)
        self.assert_element_not_present("button[id^=merge-send-code-]")
        # No session, so no list of their own to link back to.
        self.assert_element_not_present("a#merge-back-to-list")
        self.assertEqual(states(), before)

        # 1b. The same emailed link works end to end for its owner: signed
        #     in, it shows full details on their own row. (Disclosure is
        #     keyed to who is signed in, not which member's token opened the
        #     page, so this does not prove build_messages paired the right
        #     token with the right recipient — only that the link it sent
        #     actually works for them.)
        self.sign_in_as(other)
        self.open(f"{APP_URL}{merge_path(mail['html_content'])}")
        self.assert_text(other.email, f"tr#merge-row-{theirs.pk}")
        # A signed-in member sees every row's full address now (spec §4).
        self.assert_text(keeper.email, f"tr#merge-row-{mine.pk}")
        self.assertEqual(states(), before)

        # 2. A member: both addresses in full, actions offered on the other.
        self.sign_in_as(keeper)
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        self.assert_text(keeper.email, f"tr#merge-row-{mine.pk}")
        self.assert_text(other.email, f"tr#merge-row-{theirs.pk}")
        self.assert_element(f"button#merge-send-code-{theirs.pk}")
        self.assert_element(f"button#merge-staff-open-{theirs.pk}")
        # Where a help request goes is said on the page, not only in the mail.
        self.assert_text("Ops team", "p#merge-help-note")
        self.assert_text("These aren't the same person", "button#merge-dismiss-button")
        self.assert_element("a#merge-back-to-list")
        self.assertEqual(states(), before)

        # 3. Signed in to an account outside the group: told so, no actions.
        self.sign_in_as(outsider)
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        self.assert_text(outsider.email, "div#merge-wrong-account")
        self.assert_element_not_present("div#merge-sign-in-prompt")
        self.assert_element_not_present("button[id^=merge-send-code-]")
        # Signed in, but to the wrong account: still not a member here.
        self.assert_element_not_present("a#merge-back-to-list")
        self.click("button#merge-sign-out")
        self.assert_element("button#email-otp-tab")  # the login page, not a loop
        self.assertEqual(states(), before)

        # 4. Expired: the member still sees where things stand, can do nothing;
        #    a signed-out visitor gets nothing.
        ClusterMember.objects.filter(cluster=open_group).update(
            expires_at=now() - datetime.timedelta(days=1)
        )
        self.sign_in_as(keeper)
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        self.assert_text("This link has expired")
        self.assert_element_not_present("button[id^=merge-send-code-]")
        self.assert_element_not_present("button[id^=merge-verify-]")
        self.delete_all_cookies()
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        self.assert_element("p#merge-link-invalid")

        # 5. Merged: the keeper sees it done; the absorbed row's link shows
        #    one sentence and no table.
        self.sign_in_as(merged_keeper)
        kept_row = done.members.get(merged_into_id__isnull=True)
        self.open(f"{APP_URL}/merge-accounts/{kept_row.claim_token}")
        self.assert_text("These accounts were merged.", "p#merge-finished")
        self.assert_text("Merged into yours")
        self.open(f"{APP_URL}/merge-accounts")
        self.assert_text("Merged", f"tr#merge-list-row-{kept_row.claim_token}")
        self.delete_all_cookies()
        gone_row = done.members.get(merged_into_id=merged_keeper.id)
        self.open(f"{APP_URL}/merge-accounts/{gone_row.claim_token}")
        self.assert_text("These accounts were merged.", "p#merge-finished")
        self.assert_element_not_present("table#merge-table")

        # 5b. Resolved by a deletion, not a merge (spec §13): the keeper must
        #     not see "These accounts were merged." above a row saying the
        #     other account no longer exists. Revert Finding 1's fix and this
        #     fails, since two rows and status Resolved was the old condition.
        self.sign_in_as(gone_keeper)
        resolved_by_deletion.refresh_from_db()
        self.assertEqual(resolved_by_deletion.status, DuplicateCluster.Status.RESOLVED)
        own_row = resolved_by_deletion.members.get(user=gone_keeper)
        self.open(f"{APP_URL}/merge-accounts/{own_row.claim_token}")
        self.assert_text("These accounts were sorted out.", "p#merge-finished")
        self.assert_text("Account deleted")
        # The list says what the group page says: nothing was merged here.
        self.open(f"{APP_URL}/merge-accounts")
        self.assert_text("Sorted out", f"tr#merge-list-row-{own_row.claim_token}")

        # 5c. Anonymous — no cluster entry at all, so no rows either way — still
        # learns whether a merge happened: "were merged" for the group that
        # really merged, something else for the one deletion resolved.
        # Revert the payload's anything_merged flag and this fails, since
        # every finished, rowless group used to read as merged.
        self.delete_all_cookies()
        self.open(f"{APP_URL}/merge-accounts/{gone_row.claim_token}")
        self.assert_text("These accounts were merged.", "p#merge-finished")
        self.open(f"{APP_URL}/merge-accounts/{own_row.claim_token}")
        self.assert_element("p#merge-finished")
        self.assert_text_not_visible("were merged")

        # 6. Dismissed: the member sees the sentence and only their own row.
        self.sign_in_as(dismisser)
        own = dismissed.members.get(user=dismisser)
        self.open(f"{APP_URL}/merge-accounts/{own.claim_token}")
        self.assert_element("p#merge-finished")
        self.assertEqual(len(self.find_elements("tr[id^=merge-row-]")), 1)
        print("Every viewer sees only what they should!")

    # Breaks if: the admin actions' registration; approve_staff or
    # reject_staff; the approval signal's skip for REQUEST_ACCOUNT_MERGE; the
    # staff emails; the read-only inlines; the rejected state being
    # actionable again; the help dialog collecting the reason and closing
    # once it is sent (redesign).
    def test_our_team_approves_one_and_rejects_another(self) -> None:
        k1 = make_player("anil@x.com", first="Anil", last="Das")
        o1 = make_player("anil.d@y.com", first="Anil", last="Das")
        k2 = make_player("bina@x.com", first="Bina", last="Roy")
        o2 = make_player("bina.r@y.com", first="Bina", last="Roy")
        User.objects.create_superuser("staff@x.com", "staff@x.com", "staff-pass")
        groups: dict[int, DuplicateCluster] = {}
        for g in detect_and_create():
            first_member = g.members.order_by("id").first()
            assert first_member is not None  # noqa: S101 — every cluster here has 2 members
            assert first_member.user_id is not None  # noqa: S101 — freshly seeded, never gone
            groups[first_member.user_id] = g
        ga, gb = groups[k1.id], groups[k2.id]
        row1, row2 = ga.members.get(user=o1), gb.members.get(user=o2)

        # A member asks our team, through the page's help dialog.
        self.sign_in_as(k1)
        self.open(f"{APP_URL}/merge-accounts/{ga.members.get(user=k1).claim_token}")
        self.assert_element_not_visible(f"textarea#merge-staff-note-{row1.pk}")
        self.click(f"button#merge-staff-open-{row1.pk}")
        self.type(f"textarea#merge-staff-note-{row1.pk}", "I lost that inbox when I left college")
        self.click(f"button#merge-staff-send-{row1.pk}")
        self.assert_attribute(f"span#merge-state-{row1.pk}", "data-state", "pending-staff")
        self.assert_element_not_visible(f"textarea#merge-staff-note-{row1.pk}")  # dialog closed
        self.assert_element_not_present(f"button#merge-staff-open-{row1.pk}")
        row1.refresh_from_db()
        first_request = row1.staff_request
        assert first_request is not None  # noqa: S101 — just requested above
        self.assertEqual(first_request.status, ServiceRequestStatus.PENDING)
        self.assertEqual(first_request.user_id, k1.id)
        self.assertEqual(
            [m["subject"] for m in queued_mail(to=k1.email)], ["We're reviewing your merge request"]
        )
        [to_other] = queued_mail(to=o1.email)
        self.assertIn(row1.claim_token, to_other["html_content"])  # their own link

        # The other group's request, made directly: its UI path is the one above.
        second_request = request_staff(gb, k2, o2.id, "phone number changed")

        # Staff approve one and reject the other, in the admin.
        self.admin_sign_in("staff@x.com", "staff-pass")
        self.open(f"{DJANGO_URL}/admin/server/servicerequest/")
        self.click(f"input[name=_selected_action][value='{first_request.pk}']")
        self.select_option_by_value("select[name=action]", "approve_and_merge")
        self.click("button[name=index]")
        self.assert_text("Approve this merge?")
        self.assert_text("Date of birth")
        self.assertTrue(User.objects.filter(id=o1.id).exists())
        self.click("input[value='Approve and merge']")
        # The admin's own message confirms the action ran and its redirect
        # finished, before this checks the database it wrote to directly.
        self.assert_text(f"Request {first_request.pk} merged")
        self.assertFalse(User.objects.filter(id=o1.id).exists())
        first_request.refresh_from_db()
        self.assertEqual(first_request.status, ServiceRequestStatus.APPROVED)
        merge = AccountMerge.objects.get(cluster=ga)
        self.assertEqual(merge.record["proof"]["method"], ClusterMember.Proof.STAFF)
        self.assertEqual(merge.actor_email, "staff@x.com")

        self.open(f"{DJANGO_URL}/admin/server/servicerequest/")
        self.click(f"input[name=_selected_action][value='{second_request.pk}']")
        self.select_option_by_value("select[name=action]", "reject_merge")
        self.click("button[name=index]")
        self.assert_text(f"Request {second_request.pk} rejected")
        row2.refresh_from_db()
        self.assertEqual(row2.state, ClusterMember.State.REJECTED)
        self.assertIn(
            "We couldn't confirm an account for your merge",
            [m["subject"] for m in queued_mail(to=k2.email)],
        )

        # The history pages, read-only.
        self.open(f"{DJANGO_URL}/admin/server/duplicatecluster/{ga.pk}/change/")
        self.assert_text(o1.email)
        self.assert_element_not_present("input[name=_save]")
        self.open(f"{DJANGO_URL}/admin/server/accountmerge/{merge.pk}/change/")
        self.assert_text(o1.email)
        # A staff-approved merge aliases the absorbed address like any other
        # (the owner's call, see merge_accounts), so it signs in to the keeper.
        self.open(f"{DJANGO_URL}/admin/server/emailalias/?q={o1.email}")
        self.assert_text(o1.email)
        self.assertEqual(EmailAlias.objects.get(email=o1.email).user_id, k1.id)
        users = User.objects.count()
        self.delete_all_cookies()
        self.open(DJANGO_URL)
        self.open(f"{APP_URL}/login")
        self.sign_in_with_otp(o1.email)
        self.assert_element("summary#accordion-heading-actions")
        self.assertEqual(User.objects.count(), users)
        self.assertFalse(User.objects.filter(username=o1.email).exists())

        # Back as the second keeper: rejected, and a code can be tried again.
        self.sign_in_as(k2)
        self.open(f"{APP_URL}/merge-accounts/{gb.members.get(user=k2).claim_token}")
        self.assert_attribute(f"span#merge-state-{row2.pk}", "data-state", "rejected")
        self.assert_element(f"button#merge-send-code-{row2.pk}")
        print("Our team approved one merge and rejected another!")

    # Breaks if: the code email's link; `dismiss` permissions; the
    # cancel-versus-dismiss wording or event kind; opening the dismiss link
    # acting before the person confirms.
    def test_the_other_owner_says_no_and_a_requester_cancels(self) -> None:
        keeper = make_player("kavya@x.com", first="Kavya", last="Nair")
        other = make_player("dev@y.com", first="Dev", last="Patel")
        third = make_player("tara@z.com", first="Tara", last="Bose")
        mine = request_merge(keeper, other.email, "")
        group = mine.cluster
        theirs = group.members.get(user=other)

        # Opening the old dismiss link only asks; it never acts on load.
        self.sign_in_as(keeper)
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}?dismiss=1")
        self.assert_element("button#merge-dismiss-confirm")
        group.refresh_from_db()
        self.assertTrue(group.is_open)

        # The keeper sends a code; the other owner opens that email's link.
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        # The person who asked is told so; a detected group reads differently.
        self.assert_text("You asked to merge these accounts", "p#merge-intro")
        self.assert_text("Cancel this request", "button#merge-dismiss-button")
        self.click(f"button#merge-send-code-{theirs.pk}")
        self.assert_element("p#merge-notice")
        link = merge_path(mail_to(other.email)[0])

        self.sign_in_as(other)
        self.open(f"{APP_URL}{link}")
        # The recipient did not ask for this - a stranger named them, the
        # system did not match them - so this must read differently from
        # both the requester's line above and a detected group's.
        self.assert_text("Someone asked to merge these accounts", "p#merge-intro")
        self.assert_text("These aren't the same person", "button#merge-dismiss-button")
        self.click("button#merge-dismiss-button")
        self.click("button#merge-dismiss-confirm")
        self.assert_element("p#merge-finished")
        group.refresh_from_db()
        self.assertEqual(group.status, DuplicateCluster.Status.DISMISSED)
        self.assertEqual(group.dismissed_by_id, theirs.pk)
        event = group.events.get(kind=ClusterEvent.Kind.DISMISSED)
        self.assertEqual(event.actor_id, other.id)

        # The keeper now sees the sentence and their own row only. They are
        # the requester (is_requester is true), but the OTHER owner said no,
        # not them — so this must still be the plain dismissal sentence, not
        # a claim that the keeper cancelled anything. This is the case an
        # is_requester-only fix would get wrong.
        self.sign_in_as(keeper)
        self.open(f"{APP_URL}/merge-accounts/{mine.claim_token}")
        self.assert_text(
            "Someone in this group said these aren't the same person.", "p#merge-finished"
        )
        self.assertEqual(len(self.find_elements("tr[id^=merge-row-]")), 1)

        # A requester cancelling their own request is recorded as a cancel,
        # and worded as one.
        second = request_merge(keeper, third.email, "")
        self.open(f"{APP_URL}/merge-accounts/{second.claim_token}")
        self.click("button#merge-dismiss-button")
        self.assert_text("Cancel this merge request?")
        self.click("button#merge-dismiss-confirm")
        # The click fires an async POST; wait for its refetch to land before
        # reading the database, or this races the request that writes it.
        self.assert_text("You cancelled this merge request.", "p#merge-finished")
        cancelled = second.cluster
        self.assertTrue(cancelled.events.filter(kind=ClusterEvent.Kind.CANCELLED).exists())
        self.assertFalse(cancelled.events.filter(kind=ClusterEvent.Kind.DISMISSED).exists())

        # The other owner says no while the keeper has the page open. Send
        # code is refused, and the dialog keeps its error until the keeper
        # closes it; then the page shows where things stand, not the same
        # button again. Refresh only on success and the button stays;
        # refresh while the dialog is open and the error goes with it.
        ravi = make_player("ravi@w.com", first="Ravi", last="Iyer")
        third_request = request_merge(keeper, ravi.email, "")
        ravis = third_request.cluster.members.get(user=ravi)
        self.open(f"{APP_URL}/merge-accounts/{third_request.claim_token}")
        self.assert_element(f"button#merge-send-code-{ravis.pk}")
        dismiss(third_request.cluster, ravi)
        self.click(f"button#merge-send-code-{ravis.pk}")
        self.assert_text("already been sorted out", f"p#merge-code-error-{ravis.pk}")
        self.click(f"button#merge-code-cancel-{ravis.pk}")
        self.assert_element("p#merge-finished")
        self.assert_element_absent(f"button#merge-send-code-{ravis.pk}")
        print("The other owner said no, and a request was cancelled!")

    # Breaks if: the private box stops reaching the API, or a private ticket
    # still shows in someone else's list.
    def test_a_private_ticket_is_seen_only_by_its_creator(self) -> None:
        creator = make_player("private@example.com")
        other = make_player("other@example.com", first="Asha")
        Ticket.objects.create(title="Scores not updating", description="-", created_by=other)

        self.sign_in_as(creator)
        self.open(f"{APP_URL}/tickets/new")
        self.type("input#title", "My new address")
        self.type("textarea#description", "Please change it to ...")
        self.click("label[for='is_private']")
        self.click('button[type="submit"]')
        self.assert_attribute("#privacy-switch", "aria-checked", "true")
        self.assert_element("#private-badge")
        self.open(f"{APP_URL}/tickets")
        self.assert_text("My new address")

        self.sign_in_as(other)
        self.open(f"{APP_URL}/tickets")
        self.assert_text("Scores not updating")
        self.assert_text_not_visible("My new address")
        self.type("#ticket-search", "address")
        self.assert_element("#tickets-empty")
        self.open(f"{APP_URL}/tickets/new")
        self.type("#title", "My new address please")
        self.sleep(1)  # past the suggestions' 400ms debounce
        self.assert_element_absent("#ticket-suggestions")

    # Breaks if: staff can't prepare a card through the form's pickers or run
    # it, an irreversible card runs without its confirm, focus is lost after
    # a card changes, a dismissed card hides what it would have done, the
    # creator sees money, names, buttons or the staff form, the question form
    # stops checking a field on blur or sending its answers, or a phone
    # scrolls sideways.
    def test_ticket_staff_action_cards(self) -> None:
        staff = make_player("staff@example.com", first="Sana")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        creator = make_player("asker@example.com", first="Cara")
        day = datetime.timedelta(days=1)
        event = open_event(
            player_registration_start_date=today() - 20 * day,
            player_registration_end_date=today() - 4 * day,
            player_late_penalty=10000,
        )
        team = Team.objects.create(name="Sloppy Discs")
        Tournament.objects.create(event=event).teams.add(team)
        ticket = Ticket.objects.create(
            title="Add a player late", description="-", created_by=creator
        )
        TicketQuestion.objects.create(
            ticket=ticket,
            intro="Who should join the roster?",
            fields=[
                {"key": "email", "label": "Player's email", "help": "", "kind": "email"},
                {
                    "key": "div",
                    "label": "Division",
                    "help": "",
                    "kind": "choice",
                    "options": ["Open", "Women"],
                },
            ],
        )
        player = make_player("ravi@example.com", first="Ravi").player_profile
        registration = Registration.objects.create(event=event, team=team, player=player)
        params = {"registration": registration.id}
        removal = prepare(ticket, "remove_player", params, source="staff", by=staff, asker=None)
        removal_card = f"#action-{removal.id}"
        focused = "return document.activeElement"

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Not answered yet")  # staff see the question read-only
        self.assert_text("Sana Sharma", removal_card)
        # An irreversible card says so, then asks first, with Go back in the run button's place
        self.assert_text("Can't be undone. You'll confirm first.", removal_card)
        self.click(f"{removal_card} [data-run]")
        self.assert_text("Remove? This can't be undone.", removal_card)
        self.assert_text("Yes, remove", f"{removal_card} [data-run]")
        self.assertEqual("Go back", self.execute_script(f"{focused}.textContent"))
        described = self.execute_script(
            f"{focused}.getAttribute('aria-describedby')"
            " && document.getElementById(document.activeElement"
            ".getAttribute('aria-describedby')).textContent"
        )
        self.assertEqual("Remove? This can't be undone.", described)
        self.click(f"{removal_card} button:contains('Go back')")
        self.assert_text_not_visible("This can't be undone.", removal_card)
        self.click(f"{removal_card} button:contains('Dismiss')")
        self.wait_for_element(f"{removal_card}[data-status='dismissed']")
        self.assertEqual(
            f"action-{removal.id}",
            self.execute_script(f"{focused}.closest('[id^=action-]')?.id"),
        )
        self.click(f"{removal_card} summary")
        self.assert_text("Ravi Sharma on Sloppy Discs", removal_card)
        self.assertTrue(Registration.objects.filter(pk=registration.id).exists())

        self.click("#prepare-action")
        self.assertEqual("Prepare an action", self.execute_script(f"{focused}.textContent"))
        self.click("button:contains('Cancel')")
        self.assertEqual("prepare-action", self.execute_script(f"{focused}.id"))
        self.click("#prepare-action")
        self.click("button:contains('Prepare card')")
        self.assert_text("Choose an action.")
        self.select_option_by_text("select[id$='-kind']", "Open rostering for one team")
        self.click("button:contains('Prepare card')")
        event_error = "#" + self.get_attribute("input[name='event']", "id") + "-error"
        self.assert_element_visible(event_error)
        self.type("input[name='event']", "State")
        self.click("[role='option']:contains('KA State Open')")
        # Picking clears its error at once: left for the field's blur, its going
        # would move Prepare card away on the press
        self.assert_element_absent(event_error)
        self.type("input[name='team']", "Sloppy")
        self.click("[role='option']:contains('Sloppy Discs')")
        until = (today() + 5 * day).isoformat()
        self.execute_script(f"document.querySelector(\"input[name='until']\").value = '{until}'")
        self.click("button:contains('Prepare card')")
        self.wait_for_element("[data-status='pending']")
        self.assert_text("Late fee ₹400 per player", "[data-status='pending']")
        self.assert_text("No one.", "[data-status='pending']")
        self.set_window_size(375, 812)
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
        )
        self.set_window_size(1280, 1000)
        self.click("[data-status='pending'] [data-run]")
        self.wait_for_element("[data-status='done']")
        self.assert_text("Done by Sana Sharma", "[data-status='done']")
        self.assert_text("Sloppy Discs can add players until", "[data-status='done']")
        self.assertEqual("H3", self.execute_script(f"{focused}.tagName"))

        later = {"event": event.id, "team": team.id, "until": (today() + 6 * day).isoformat()}
        prepare(ticket, "roster_exception", later, source="staff", by=staff, asker=None)
        self.sign_in_as(creator)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Waiting for staff", "[data-status='pending']")
        self.assert_text("Done ·", "[data-status='done']")
        self.assert_text_not_visible("Sana", "[data-status='done']")  # no staff names
        self.assert_element_absent(removal_card)  # nor dismissed cards
        self.assert_element_absent("[data-run]")
        self.assert_element_absent("#prepare-action")
        self.assert_text_not_visible("Late fee")
        self.type("input[name='email']", "not-an-email")
        self.click("select[name='div']")  # leaving the field checks it
        self.assert_text("Enter an email address like name@example.com.")
        self.click("button:contains('Send details')")
        self.assert_text("Division is needed.")
        self.type("input[name='email']", "player@example.com")
        self.select_option_by_text("select[name='div']", "Women")
        self.click("button:contains('Send details')")
        self.assert_text("Thanks, we're preparing this for staff.")
        self.set_window_size(375, 812)
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
        )
        answers = TicketQuestion.objects.get().answers
        self.assertEqual({"email": "player@example.com", "div": "Women"}, answers)

    def paid_place(self, team: Team, first: str, last: str = "Sharma") -> Registration:
        """`first` on `team` at an open event, with a completed order for the place."""
        event = Tournament.objects.get(teams=team).event
        player = make_player(f"{first.lower()}@example.com", first=first, last=last)
        order = RazorpayTransaction.objects.create(
            order_id=f"order_{first.lower()}",
            payment_id=f"pay_{first.lower()}",
            amount=event.player_fee,
            currency="INR",
            status="completed",
            user=player,
            event=event,
            team=team,
            type="player-reg",
        )
        RazorpayTransactionPlayer.objects.create(
            transaction=order, player=player.player_profile, amount=event.player_fee
        )
        return Registration.objects.create(event=event, team=team, player=player.player_profile)

    # Breaks if: a card the AI prepared for ticket #457 (a paid player on the
    # wrong team) stops showing staff the move and where the payment stays,
    # stops fitting a phone, stops moving the player, or the creator stops
    # getting the "Done:" message or sees the AI's card while the agent is off.
    def test_staff_runs_a_move_card(self) -> None:
        staff = make_player("staff@example.com", first="Sana")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        captain = make_player("captain@example.com", first="Cara")
        source = Team.objects.create(name="Sloppier")
        target = Team.objects.create(name="Sloppy Discs")
        for team in (source, target):
            team.admins.add(captain)
        Tournament.objects.create(event=open_event()).teams.add(source, target)
        registration = self.paid_place(source, "Hema", "Rao")
        ticket = Ticket.objects.create(
            title="Wrong team",
            description="Hema Rao is on Sloppier but plays for Sloppy Discs. Move her.",
            created_by=captain,
            is_private=True,
        )
        params = {"registration": registration.id, "team": target.id}
        move = prepare(ticket, "move_player", params, source="ai", by=None, asker=captain)
        card = f"#action-{move.id}"

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Move Hema Rao from Sloppier to Sloppy Discs", f"{card} h3")
        self.assert_text("Hub AI", card)
        self.assert_text("Team", f"{card} dt")
        self.assert_text("Sloppier", f"{card} dd span:first-child")
        self.assert_text("Sloppy Discs", f"{card} dd span.font-semibold")
        self.assert_text("No money moves. The payment stays with order_hema.", card)
        self.assert_text("Hema Rao (the player)", card)
        self.assert_text_not_visible("Blocked", card)
        # Editing starts from the card's details, not an empty form
        self.click(f"{card} button:contains('Edit details')")
        self.assertIn(
            "Hema Rao on Sloppier",
            self.get_attribute(f"{card} input[name='registration']", "value"),
        )
        self.assertEqual("Sloppy Discs", self.get_attribute(f"{card} input[name='team']", "value"))
        self.click(f"{card} button:contains('Cancel')")
        self.set_window_size(375, 812)
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
        )
        self.set_window_size(1280, 1000)
        self.click(f"{card} [data-run]")  # a move can be undone, so no confirm
        self.wait_for_element(f"{card}[data-status='done']")
        self.assert_text("Done by Sana Sharma", card)
        self.assert_text("Hema Rao was moved from Sloppier to Sloppy Discs.", card)
        self.assert_text("Move a paid player to another team", f"{card} h3")
        registration.refresh_from_db()
        self.assertEqual(target, registration.team)

        self.sign_in_as(captain)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Done: Hema Rao was moved from Sloppier to Sloppy Discs.")
        self.assert_element_absent(card)  # the AI's cards reach the creator only when live

    # Breaks if: a removal that refunds stops saying how much goes back, stops
    # following the refund tick, runs without its confirm, or Go back stops
    # cancelling it.
    def test_refund_asks_to_confirm(self) -> None:
        staff = make_player("staff@example.com", first="Sana")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        team = Team.objects.create(name="Sloppy Discs")
        Tournament.objects.create(event=open_event()).teams.add(team)
        registration = self.paid_place(team, "Ravi")
        ticket = Ticket.objects.create(
            title="Leaving the team", description="-", created_by=registration.player.user
        )
        params = {"registration": registration.id}
        removal = prepare(ticket, "remove_player", params, source="staff", by=staff, asker=None)
        card = f"#action-{removal.id}"

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Refund ₹1,000 from order_ravi", card)
        self.assertTrue(self.is_selected(f"{card} input[type='checkbox']"))
        self.click(f"{card} label:contains('Refund the payment')")
        self.assert_text("No refund", card)
        self.click(f"{card} label:contains('Refund the payment')")
        self.assert_text("Refund ₹1,000 from order_ravi", card)
        self.assertTrue(self.is_selected(f"{card} input[type='checkbox']"))
        self.click(f"{card} [data-run]")
        self.assert_text("Remove? This can't be undone.", card)
        self.click(f"{card} button:contains('Go back')")
        self.assert_text_not_visible("This can't be undone.", card)
        self.assert_element(f"{card}[data-status='pending'] [data-run]")
        self.assertTrue(Registration.objects.filter(pk=registration.id).exists())
        self.assertFalse(RazorpayRefund.objects.exists())

    # Breaks if: staff can't pick several registrations for one card, remove
    # one they picked by mistake, or the card stops listing each removal and
    # refund, or a phone scrolls sideways.
    def test_staff_prepare_one_card_removing_several_players(self) -> None:
        staff = make_player("staff@example.com", first="Sana")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        team = Team.objects.create(name="Sloppy Discs")
        Tournament.objects.create(event=open_event()).teams.add(team)
        ravi, nina, omar = (self.paid_place(team, first) for first in ("Ravi", "Nina", "Omar"))
        ticket = Ticket.objects.create(
            title="Over the roster limit", description="-", created_by=staff
        )

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.click("#prepare-action")
        self.select_option_by_text("select[id$='-kind']", "Remove paid players from a roster")
        self.click("button:contains('Prepare card')")
        self.assert_text("Registrations is needed.")
        for first in ("Ravi", "Omar", "Nina"):
            self.type("input[name='registrations']", first)
            self.click(f"[role='option']:contains('{first} Sharma')")
        self.assertEqual("", self.get_attribute("input[name='registrations']", "value"))
        self.assert_text_not_visible("Registrations is needed.")
        self.click("button[aria-label^='Remove Omar Sharma']")
        self.assertEqual("registrations", self.execute_script("return document.activeElement.name"))
        self.assert_element_absent("button[aria-label^='Remove Omar Sharma']")
        # Text typed but never picked isn't dropped silently, even with rows picked
        self.type("input[name='registrations']", "Zed")
        self.click("button:contains('Prepare card')")
        self.assert_text("Pick one from the list.")
        self.assertFalse(TicketAction.objects.exists())
        self.clear("input[name='registrations']")
        self.click("button:contains('Prepare card')")
        card = "[data-status='pending']"
        self.wait_for_element(card)
        self.assert_text("Remove 2 players from Sloppy Discs's roster", f"{card} h3")
        for first in ("Ravi", "Nina"):
            self.assert_text(f"{first} Sharma on Sloppy Discs", card)
            self.assert_text(f"Refund ₹1,000 from order_{first.lower()}", card)
        self.assert_text("Total refund ₹2,000", card)
        self.assert_text_not_visible("Omar", card)
        params = TicketAction.objects.get().params
        self.assertEqual({"registrations": sorted([ravi.id, nina.id])}, params)
        self.set_window_size(375, 812)
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
        )
        self.set_window_size(1280, 1000)
        self.assertTrue(Registration.objects.filter(pk=omar.id).exists())

    # Breaks if: an override option on a blocked card can't be ticked, so the
    # "Tick ... to override" block is a dead end and the card never runs.
    def test_ticket_override_option_unblocks_a_card(self) -> None:
        staff = make_player("staff@example.com", first="Sana")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        team = Team.objects.create(name="Sloppy Discs")
        Tournament.objects.create(event=open_event()).teams.add(team)
        registration = self.paid_place(team, "Ravi")
        # Ravi holds a cheaper non-player's place, so taking it needs the override
        Event.objects.filter(pk=registration.event_id).update(non_player_fee=30000)
        Registration.objects.filter(pk=registration.pk).update(is_playing=False)
        newcomer = make_player("nina@example.com", first="Nina").player_profile
        ticket = Ticket.objects.create(
            title="Give my place to Nina", description="-", created_by=registration.player.user
        )
        params = {"registration": registration.id, "player": newcomer.id}
        swap = prepare(ticket, "swap_place", params, source="staff", by=staff, asker=None)
        card = f"#action-{swap.id}"

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Tick Swap anyway to override.", card)
        self.assert_element_absent(f"{card} [data-run]")
        self.click(f"{card} label:contains('Swap anyway')")
        self.wait_for_element(f"{card} [data-run]")
        self.assert_text_not_visible("Blocked", card)
        self.assert_text("Warning", card)
        self.click(f"{card} [data-run]")
        self.wait_for_element(f"{card}[data-status='done']")
        registration.refresh_from_db()
        self.assertEqual(newcomer, registration.player)

    # Breaks if: the upvote button stops reaching the API, stops showing the
    # count it gets back, lets someone upvote their own ticket, or stops
    # telling an upvoter they'll get the ticket's emails.
    def test_upvoting_a_ticket(self) -> None:
        creator = make_player("asker@example.com")
        voter = make_player("voter@example.com", first="Asha")
        ticket = Ticket.objects.create(
            title="Scores not updating", description="-", created_by=creator
        )
        pill = f"button#ticket-upvote-{ticket.id}"

        self.sign_in_as(voter)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("0", f"{pill} [data-testid='upvote-count']")
        self.assert_text_not_visible(FOLLOWING, "#upvote-following")
        # A hidden live region is out of the accessibility tree, so nothing is announced
        display = "return getComputedStyle(document.querySelector('#upvote-following')).display"
        self.assertNotEqual("none", self.execute_script(display))
        self.click(pill)
        self.assert_attribute(pill, "aria-pressed", "true")
        self.assert_text("1", f"{pill} [data-testid='upvote-count']")
        self.assert_text(FOLLOWING, "#upvote-following")
        # The pill changes before the server answers, so reload to see what saved
        self.refresh()
        self.assert_attribute(pill, "aria-pressed", "true")
        self.assert_text(FOLLOWING, "#upvote-following")
        self.assertEqual([voter], list(ticket.upvoters.all()))

        self.sign_in_as(creator)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("1", f"{pill} [data-testid='upvote-count']")
        self.assert_attribute(pill, "disabled")
        self.assert_text_not_visible(FOLLOWING, "#upvote-following")

    # Breaks if: upvoting from a list row opens the ticket instead, a double
    # click counts twice, or the pill doesn't show the vote.
    def test_upvoting_from_the_list(self) -> None:
        creator = make_player("asker@example.com")
        voter = make_player("voter@example.com", first="Asha")
        ticket = Ticket.objects.create(
            title="Scores not updating", description="-", created_by=creator
        )
        pill = f"button#ticket-upvote-{ticket.id}"

        self.sign_in_as(voter)
        self.open(f"{APP_URL}/tickets")
        self.double_click(pill)
        self.assert_attribute(pill, "aria-pressed", "true")
        self.assert_text("1", f"{pill} [data-testid='upvote-count']")
        self.assertTrue(self.get_current_url().endswith("/tickets"))
        # The pill changes before the server answers, so reload to see what saved
        self.refresh()
        self.assert_text("1", f"{pill} [data-testid='upvote-count']")
        self.assertEqual([voter], list(ticket.upvoters.all()))

        self.click(pill)
        self.assert_attribute(pill, "aria-pressed", "false")
        self.refresh()
        self.assert_text("0", f"{pill} [data-testid='upvote-count']")

        # A keyboard vote leaves focus on the pill, not lost with its row
        self.execute_script(f"document.querySelector('{pill}').focus()")
        self.find_element(pill).send_keys(Keys.ENTER)
        self.assert_attribute(pill, "aria-pressed", "true")
        self.sleep(1)  # past the refetch that follows the vote
        self.assertEqual(
            f"ticket-upvote-{ticket.id}",
            self.execute_script("return document.activeElement.id"),
        )

    # Breaks if: the search box stops reaching the URL or the API, pages stop
    # at 20, Back loses the page, or a long title makes a phone scroll sideways.
    def test_searching_and_paging_the_help_center(self) -> None:
        user = make_player("reader@example.com")
        for n in range(25):
            Ticket.objects.create(title=f"Ticket number {n}", description="-", created_by=user)
        Ticket.objects.create(
            title="Scores not updating " + "x" * 120, description="-", created_by=user
        )

        self.sign_in_as(user)
        self.open(f"{APP_URL}/tickets")
        self.assert_text("Showing 1\u201320 of 26", "#ticket-count")
        self.click("#page-2")
        self.assert_text("Showing 21\u201326 of 26", "#ticket-count")
        self.assertIn("page=2", self.get_current_url())
        self.go_back()
        self.assert_attribute("#page-1", "aria-current", "page")

        self.type("#ticket-search", "scores")
        self.assert_text("Showing 1\u20131 of 1", "#ticket-count")
        self.assertIn("q=scores", self.get_current_url())
        self.assert_text_not_visible("Ticket number 3")

        # The long title is on screen here, so these are the checks that count.
        # The list clips what overflows it, so each row is checked as well as
        # the page: clipped text never shows up as the page scrolling.
        self.set_window_size(375, 812)
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
        )
        self.assertTrue(
            self.execute_script(
                "return [...document.querySelectorAll('li')]"
                ".every(li => li.scrollWidth <= li.clientWidth)"
            )
        )
        self.set_window_size(1280, 900)

        # Back from the first search returns to the list, not out of it
        self.go_back()
        self.assert_text("Showing 1\u201320 of 26", "#ticket-count")
        self.assertNotIn("q=", self.get_current_url())

        # A pause after a space keeps the space
        self.type("#ticket-search", "ticket ")
        self.sleep(1)
        self.add_text("#ticket-search", "number")
        self.assertEqual("ticket number", self.get_value("#ticket-search"))

        self.open(f"{APP_URL}/tickets?category=Payment")
        self.assert_element("#tickets-empty")
        self.assertEqual("Payment", self.get_value("#filter-category"))

    # Breaks if: the chip stops reaching the API or the URL, or shows to
    # someone no ticket can be assigned to.
    def test_assigned_to_me_in_the_help_center(self) -> None:
        asker = make_player("asker@example.com")
        staff = make_player("staff@example.com", first="Sita")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        Ticket.objects.create(
            title="Card declined", description="-", created_by=asker
        ).assignees.add(staff)
        Ticket.objects.create(title="Scores not updating", description="-", created_by=asker)

        self.sign_in_as(asker)
        self.open(f"{APP_URL}/tickets")
        self.assert_text("Scores not updating")
        self.assert_element_absent("#filter-assigned")
        self.open(f"{APP_URL}/tickets?assigned=1")
        self.assert_attribute("#filter-assigned", "aria-pressed", "true")

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/tickets")
        self.click("#filter-assigned")
        self.assert_attribute("#filter-assigned", "aria-pressed", "true")
        self.assert_text("Showing 1\u20131 of 1", "#ticket-count")
        self.assert_text("Card declined")
        self.assert_text_not_visible("Scores not updating")
        self.assertIn("assigned=1", self.get_current_url())

        self.click("#filter-assigned")
        self.assert_text("Showing 1\u20132 of 2", "#ticket-count")

        self.open(f"{APP_URL}/tickets?assigned=1&status=resolved")
        self.assert_text("Nothing assigned to you", "#tickets-empty")

    # Breaks if: replying, changing status or the privacy switch stops
    # reaching the API from the redesigned ticket page.
    def test_managing_a_ticket(self) -> None:
        creator = make_player("asker@example.com")
        ticket = Ticket.objects.create(
            title="Card declined",
            description="-",
            created_by=creator,
            status=Ticket.Status.IN_PROGRESS,
        )

        self.sign_in_as(creator)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        # The menu shows the ticket's own status, not its first option
        self.assertEqual("PRG", self.get_value("#ticket-status"))
        self.type("#reply", "It happened again today")
        self.click("#send-reply")
        self.assert_text("It happened again today")
        self.select_option_by_value("#ticket-status", "RES")
        # The header badge changes only once the server has saved it
        self.assert_text("Resolved", "#ticket-header")
        self.click("#privacy-switch")
        self.assert_element("#private-badge")
        self.refresh()
        self.assert_attribute("#privacy-switch", "aria-checked", "true")

        ticket.refresh_from_db()
        self.assertEqual((Ticket.Status.RESOLVED, True), (ticket.status, ticket.is_private))

    # Breaks if: whoever opened a ticket can no longer fix its title and description.
    def test_editing_a_ticket(self) -> None:
        creator = make_player("asker@example.com")
        ticket = Ticket.objects.create(
            title="Card declind", description="Twice on 18 Oct", created_by=creator
        )

        self.sign_in_as(creator)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.click("#edit-ticket")
        self.assertEqual("Card declind", self.get_value("#edit-title"))
        self.type("#edit-title", "Card declined")
        self.type("#edit-description", "Twice on 18 Oct, please refund one")
        self.click('form:has(#edit-title) button[type="submit"]')
        self.assert_text("Card declined", "#ticket-header")
        self.assert_text("Twice on 18 Oct, please refund one")
        self.assert_text("Edited")
        self.assert_element("#edit-ticket")

        ticket.refresh_from_db()
        self.assertEqual("Card declined", ticket.title)
        self.assertIsNotNone(ticket.edited_at)

    # Breaks if: someone can no longer fix or take back their own reply.
    def test_editing_and_deleting_a_reply(self) -> None:
        creator = make_player("asker@example.com")
        ticket = Ticket.objects.create(title="Card declined", description="-", created_by=creator)
        reply = TicketMessage.objects.create(
            ticket=ticket, sender=creator, message="My emial is asker@example.com"
        )
        item = f"#message-{reply.id}"

        self.sign_in_as(creator)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Conversation (1)")
        self.click(f'{item} button[aria-label="Edit your reply"]')
        self.type(f"#edit-message-{reply.id}", "My email is asker@example.com")
        self.click(f'{item} button[type="submit"]')
        self.assert_text("My email is asker@example.com", item)
        self.assert_text("edited", item)

        self.click(f'{item} button[aria-label="Delete your reply"]')
        self.wait_for_element_visible('dialog:contains("Delete this reply?")', timeout=3)
        self.click("#confirm-delete-reply")
        self.assert_text("Message deleted", item)
        self.assert_text("Conversation (0)")
        self.assert_element_absent(f'{item} button[aria-label="Edit your reply"]')

        reply.refresh_from_db()
        self.assertEqual((True, ""), (reply.is_deleted, reply.message))

    # Breaks if: a long email on the ticket page makes a phone scroll sideways
    # for staff, who see everyone's address.
    def test_long_emails_fit_on_a_phone(self) -> None:
        creator = make_player("firstnamemiddlenamelastnamefortesting@someorganisationexample.com")
        staff = make_player("staff@example.com")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        ticket = Ticket.objects.create(title="Card declined", description="-", created_by=creator)
        TicketMessage.objects.create(ticket=ticket, sender=creator, message="Still failing")

        self.sign_in_as(staff)
        self.set_window_size(375, 812)
        self.open(f"{APP_URL}/tickets/{ticket.id}")
        self.assert_text("Still failing")
        self.assertTrue(
            self.execute_script("return document.documentElement.scrollWidth <= window.innerWidth")
        )

    # Breaks if: suggestions stop following the title, stop including resolved
    # tickets, or stop hiding while the ticket being written is private.
    def test_similar_tickets_while_writing_one(self) -> None:
        asker = make_player("asker@example.com")
        writer = make_player("writer@example.com", first="Asha")
        Ticket.objects.create(
            title="Live scores stuck after half time",
            description="-",
            created_by=asker,
            status=Ticket.Status.RESOLVED,
        )

        self.sign_in_as(writer)
        self.open(f"{APP_URL}/tickets/new")
        # The menu shows the form's default, not its first option
        self.assertEqual("MED", self.get_value("#priority"))
        # Nothing to match on, so nothing is suggested
        self.type("#title", "How do I get")
        self.sleep(1)
        self.assert_element_absent("#ticket-suggestions")
        self.type("#title", "live scores")
        self.assert_text("Live scores stuck after half time", "#ticket-suggestions")
        self.assert_text("Resolved", "#ticket-suggestions")

        self.click("label[for='is_private']")
        self.assert_element_absent("#ticket-suggestions")

    # Breaks if: staff stop seeing where each payment's refund stands, the
    # refund buttons show for a row that is refunded or has no payment, the
    # confirm stops naming the count and total or needing a reason, or a
    # committee creator who isn't staff gets the buttons.
    def test_staff_refund_everyone_on_a_cancelled_form(self) -> None:
        staff = make_player("staff@example.com", first="Staff")
        staff.is_staff = staff.is_superuser = True
        staff.save()
        form = Form.objects.create(
            title="U24 tryouts", slug="u24-tryouts", payment_amount=50000, created_by=staff
        )

        def paid(first: str, refund: str | None) -> FormResponse:
            user = make_player(f"{first.lower()}@example.com", first=first)
            order = RazorpayTransaction.objects.create(
                order_id=f"order_{first}",
                payment_id=f"pay_{first}",
                amount=50000,
                currency="INR",
                status="refunded" if refund == "pending" else "completed",
                user=user,
                type="form-payment",
            )
            if refund:
                RazorpayRefund.objects.create(
                    transaction=order,
                    amount=50000,
                    reason="earlier",
                    status=refund,
                    razorpay_refund_id=f"rfnd_{first}",
                )
            return FormResponse.objects.create(
                form=form, user=user, is_paid=True, transaction=order
            )

        paid("Asha", None)
        paid("Bina", "pending")
        paid("Chitra", "failed")
        FormResponse.objects.create(
            form=form, user=make_player("dev@example.com", first="Dev"), is_paid=True
        )

        self.sign_in_as(staff)
        self.open(f"{APP_URL}/forms/{form.slug}/responses")
        row = "tr:contains('Bina')"
        self.assert_text("Refund pending", row)
        self.assert_element_absent(f"{row} button:contains('Refund')")
        self.assert_text("Refund failed", "tr:contains('Chitra')")
        self.assert_element("tr:contains('Chitra') button:contains('Refund')")
        self.assert_element("tr:contains('Asha') button:contains('Refund')")
        self.assert_element_absent("tr:contains('Dev') button:contains('Refund')")
        self.assert_text("pay_Asha", "tr:contains('Asha')")
        self.assert_text("rfnd_Bina", row)

        self.click("button:contains('Refund everyone who paid')")
        dialog = "dialog[open]"
        self.assert_text("Refund 2 people ₹1,000?", dialog)
        self.assert_text("Hub doesn't email them", dialog)
        confirm = f"{dialog} button:contains('Refund ₹1,000')"
        self.assertFalse(self.find_element(confirm).is_enabled())
        self.type(f"{dialog} textarea", "Tryouts cancelled")
        self.assertTrue(self.find_element(confirm).is_enabled())
        self.save_screenshot_to_logs("form-refund-dialog.png")
        self.click(f"{dialog} button:contains('Keep payments')")
        self.assert_element_absent(dialog)
        self.assertEqual(2, RazorpayRefund.objects.count())

        self.click("tr:contains('Asha') button:contains('Refund')")
        self.assert_text("Refund Asha Sharma ₹500?", dialog)
        self.click(f"{dialog} button:contains('Keep payments')")
        self.save_screenshot_to_logs("form-refund-badges.png")

        creator = make_player("creator@example.com", first="Creator")
        Role.objects.create(
            committee=Committee.objects.create(name="Selection", slug="selection", order=99),
            user=creator,
            title="Member",
            can_create_forms=True,
            start_date=today() - datetime.timedelta(days=30),
        )
        form.created_by = creator
        form.save()
        self.sign_in_as(creator)
        self.open(f"{APP_URL}/forms/{form.slug}/responses")
        self.assert_text("Refund pending", "tr:contains('Bina')")
        self.assert_element_absent("button:contains('Refund everyone who paid')")
        self.assert_element_absent("tr:contains('Asha') button:contains('Refund')")

    def test_a_committee_member_creates_a_form_and_sees_its_responses(self) -> None:
        member = make_player("member@example.com")
        other = make_player("other@example.com")
        committee = Committee.objects.create(name="Zonal", slug="zonal", order=99)
        Role.objects.create(
            committee=committee,
            user=member,
            title="Member",
            can_create_forms=True,
            start_date=today() - datetime.timedelta(days=30),
        )
        theirs = Form.objects.create(title="Theirs", slug="theirs", created_by=other)
        self.sign_in_as(member)
        self.open(f"{APP_URL}/forms")
        self.click("a:contains('New form')")
        self.type("#form-title", "Club signup")
        first = "[data-section='0']"
        self.type(f"{first} input[placeholder='Question']", "Name?")
        self.click("button:contains('Create form')")
        self.assert_element("h1:contains('Club signup')")
        self.click("a:contains('Responses')")
        self.assert_element("h1:contains('Responses')")

        self.open(f"{APP_URL}/forms")
        self.assert_element("li:contains('Club signup') a:contains('Edit')")
        self.assert_element_absent("li:contains('Theirs') a:contains('Edit')")
        self.open(f"{APP_URL}/forms/{theirs.slug}/responses")
        self.assert_text("Only this form's creator or staff can view its responses")
        self.assert_element_absent("button:contains('Download CSV')")
        self.assert_element_absent("button:contains('Stop accepting responses')")
        self.assert_text_not_visible("No responses yet.")
        self.open(f"{APP_URL}/forms/{theirs.slug}/edit")
        self.assert_text("Only this form's creator or staff can edit it.")
        self.assert_element_absent("#form-title")
        self.assert_element_absent("button:contains('Save changes')")

    def test_staff_build_a_form_with_a_branch(self) -> None:
        staff = make_player("staff@example.com")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/forms/new")

        self.type("#form-title", "Trial signup")
        first = "[data-section='0']"
        self.type(f"{first} input[placeholder='Question']", "Playing?")
        self.select_option_by_text(f"{first} select[aria-label='Question type']", "Single choice")
        self.type(f"{first} textarea[placeholder='Options (one per line)']", "Yes\nNo")

        self.click("button:contains('+ Add section')")
        second = "[data-section='1']"
        self.type(f"{second} input[placeholder='Section title']", "Team details")
        self.type(f"{second} input[placeholder='Question']", "Position")

        self.click(f"{first} button:contains('+ Add question')")
        self.find_elements(f"{first} input[placeholder='Question']")[1].send_keys("Shirt size")

        self.select_option_by_text(f"{first} select[data-next]", "Submit form")
        self.click(f"{first} label:contains('Go to section based on answer')")
        self.assert_text("No answer leads to this section yet.", second)
        self.select_option_by_text(f"{first} select[data-option='No']", "Submit form")
        self.click("button:contains('Create form')")
        self.assert_element("h1:contains('Trial signup')")

        form = Form.objects.get(title="Trial signup")
        self.assertEqual(2, len(form.sections))
        radio = form.fields[0]
        self.assertEqual({"Yes": "", "No": "submit"}, radio["goto"])
        self.assertEqual(
            [form.sections[0]["key"], form.sections[0]["key"], form.sections[1]["key"]],
            [f["section"] for f in form.fields],
        )
        self.assertEqual(["Playing?", "Shirt size", "Position"], [f["label"] for f in form.fields])

        self.open(f"{APP_URL}/forms/{form.slug}/edit")
        self.wait_for_element("[data-section='1']")
        self.assertEqual(
            "Team details", self.get_value("[data-section='1'] input[placeholder='Section title']")
        )

    def test_form_pages_fit_a_phone(self) -> None:
        staff = make_player("staff@example.com")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        field = {"required": True, "options": []}
        form = Form.objects.create(
            title="Annual inter-university trial signup and kit order for every playing member",
            slug="long-signup",
            payment_amount=50000,
            sections=[
                {"key": "s_a", "title": "About you", "description": "", "next": ""},
                {"key": "s_b", "title": "Playing", "description": "", "next": ""},
            ],
            fields=[
                {
                    **field,
                    "key": "playing",
                    "label": "Are you available for the whole tournament?",
                    "type": "radio",
                    "options": ["Yes", "No"],
                    "section": "s_a",
                    "goto": {"No": "s_b"},
                },
                {**field, "key": "pos", "label": "Position", "type": "text", "section": "s_b"},
            ],
            created_by=staff,
        )
        for address in ("one@example.com", "two@example.com"):
            FormResponse.objects.create(
                form=form,
                user=make_player(address),
                answers={"playing": "Yes", "pos": "Handler"},
                is_paid=True,
            )
        self.sign_in_as(staff)
        self.open(f"{APP_URL}/forms")

        # Headless Firefox is no narrower than about 450px, so each page loads
        # in a 360px frame of its own.
        pages = {
            "/forms": 4,
            f"/forms/{form.slug}": 3,
            f"/forms/{form.slug}/edit": 10,
            f"/forms/{form.slug}/responses": 2,
        }
        check = """
            const d = document.querySelector('iframe').contentDocument;
            const card = el => el.closest('[data-question], li, form > div, [data-section], [data-testid]');
            const right = el => el.getBoundingClientRect().right;
            const controls = [...d.querySelectorAll('section.grow button, section.grow a')]
                .filter(el => el.offsetParent);
            const stray = controls
                .filter(el => el.offsetParent && !el.closest('.overflow-x-auto'))
                .filter(el => right(el) > d.documentElement.clientWidth ||
                    (card(el) && right(el) > right(card(el)) + 0.5))
                .map(el => el.textContent.trim());
            const rows = [...d.querySelectorAll('section.grow label:has(input[type=radio]), '
                + 'section.grow label:has(input[type=checkbox])')]
                .filter(el => el.offsetParent && !el.closest('[data-section]'));
            const small = [...d.querySelectorAll('section.grow a, section.grow button')]
                .filter(el => /^(New form|Edit|Responses)$/.test(el.textContent.trim()))
                .filter(el => el.getBoundingClientRect().height < 44 ||
                    el.getBoundingClientRect().width < 44)
                .concat(rows.filter(el => el.getBoundingClientRect().height < 44))
                .map(el => el.textContent.trim());
            return [d.documentElement.scrollWidth <= d.documentElement.clientWidth, stray, small,
                controls.length, rows.length];
        """
        for path, minimum in pages.items():
            self.execute_script(
                'document.body.innerHTML = \'<iframe style="width:360px;height:900px" '
                f'src="{APP_URL}{path}"></iframe>\';'
            )
            self.wait_for_element("iframe")
            for _ in range(40):
                if self.execute_script(
                    "const d = document.querySelector('iframe').contentDocument;"
                    "return !!d.querySelector('h1') && !d.body.innerText.includes('Loading')"
                ):
                    break
                self.sleep(0.25)
            else:
                self.fail(f"{path} did not finish rendering")
            fits, stray, small, found, rows = self.execute_script(check)
            self.assertGreaterEqual(found, minimum, f"{path} shows too few controls to check")
            if path == f"/forms/{form.slug}":
                self.assertEqual(2, rows, "the radio answers were not checked")
            self.assertTrue(fits, f"{path} scrolls sideways")
            self.assertEqual([], stray, f"{path} has controls outside their box")
            self.assertEqual([], small, f"{path} has small tap targets")
            crumbs = self.execute_script(
                "const d = document.querySelector('iframe').contentDocument;"
                "return d.querySelector('nav[aria-label=Breadcrumb]').offsetHeight"
            )
            self.assertLess(crumbs, 48, f"{path} breadcrumb wraps onto several lines")
            if path.endswith("/responses"):
                cards = self.execute_script(
                    "const d = document.querySelector('iframe').contentDocument;"
                    "return [...d.querySelectorAll('[data-testid=response-card]')]"
                    ".filter(el => el.offsetParent).length"
                )
                self.assertEqual(2, cards)

    def test_a_form_skips_sections_by_answer(self) -> None:
        field = {"required": True, "options": []}
        form = Form.objects.create(
            title="Trial signup",
            slug="trial-signup",
            sections=[
                {"key": "s_a", "title": "About you", "description": "", "next": ""},
                {"key": "s_b", "title": "Playing", "description": "", "next": ""},
                {"key": "s_c", "title": "Wrap up", "description": "", "next": ""},
            ],
            fields=[
                {
                    **field,
                    "key": "playing",
                    "label": "Playing?",
                    "type": "radio",
                    "options": ["Yes", "No"],
                    "section": "s_a",
                    "goto": {"No": "s_c"},
                },
                {**field, "key": "nick", "label": "Nickname", "type": "text", "section": "s_a"},
                {**field, "key": "pos", "label": "Position", "type": "text", "section": "s_b"},
                {**field, "key": "age", "label": "Age", "type": "number", "section": "s_b"},
                {**field, "key": "note", "label": "Comments", "type": "text", "section": "s_c"},
            ],
        )
        self.sign_in_as(make_player("forms@example.com"))
        self.open(f"{APP_URL}/forms/{form.slug}")

        self.assert_text("Section 1")
        self.type("#nick", "Rahul")
        self.click("label:contains('Yes')")
        self.click("button:contains('Next')")
        self.assert_text("Section 2")
        self.assert_element("label:contains('Position')")

        self.type("#age", "1e")
        self.send_keys("#age", "1")
        self.assertEqual("1e1", self.get_value("#age"))
        self.click("button:contains('Back')")
        self.assert_text("Section 1")
        self.assertTrue(self.is_selected("input[value='Yes']"))
        self.click("button:contains('Next')")
        self.assertEqual("1e1", self.get_value("#age"))

        self.open(f"{APP_URL}/forms/{form.slug}?section=s_b")
        self.assert_element_absent("label:contains('Position')")
        self.assert_element("label:contains('Nickname')")
        self.assertIn("section=s_a", self.get_current_url())
        self.type("#nick", "Rahul")
        self.click("label:contains('Yes')")
        self.click("button:contains('Next')")
        self.assert_element("label:contains('Position')")
        self.click("button:contains('Back')")
        self.assert_element("label:contains('Nickname')")
        self.assertIn(f"/forms/{form.slug}", self.get_current_url())

        self.click("label:contains('No')")
        self.click("button:contains('Next')")
        self.assert_element("label:contains('Comments')")
        self.assert_element_absent("label:contains('Position')")
        self.assert_text("Section 2")
        self.assert_element("button:contains('Submit')")
        self.type("#note", "Hello")
        self.click("button:contains('Submit')")
        self.assert_text("Submitted successfully")

        answers = FormResponse.objects.get(form=form).answers
        self.assertEqual(answers["note"], "Hello")
        self.assertNotIn("pos", answers)
