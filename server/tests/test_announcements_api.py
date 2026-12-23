import datetime
import json
from typing import Any
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from server.announcements.access import can_read_members_only, members_only_readers
from server.announcements.emails import (
    send_announcement_to_all_users,
    send_announcement_to_email,
    send_announcement_to_members,
)
from server.announcements.models import Announcement
from server.core.models import Player, User
from server.forms.models import Form
from server.reminders.models import ReminderOptOut
from server.season.models import Season
from server.subscription.models import Subscription
from server.utils import today

SECRET = "<p>Selection trials are on Sunday</p>"


class AnnouncementAccessTestCase(TestCase):
    def setUp(self) -> None:
        self.author = User.objects.create(username="author@example.com", is_staff=True)
        self.members_only = Announcement.objects.create(
            title="Trials",
            content=SECRET,
            author=self.author,
            is_members_only=True,
            is_published=True,
            action_text="Sign up",
            action_url="https://example.com/trials",
        )
        self.public = Announcement.objects.create(
            title="Nationals",
            content="<p>Nationals in March</p>",
            author=self.author,
            is_published=True,
        )

    def _user(self, email: str, *, staff: bool = False, player: bool = True) -> User:
        user = User.objects.create(username=email, email=email, is_staff=staff)
        if player:
            Player.objects.create(user=user, date_of_birth="1990-01-01")
        return user

    def _subscribe(self, user: User, *, active: bool) -> None:
        season = Season.current()
        assert season is not None  # noqa: S101 - the seeded seasons cover today
        Subscription.objects.create(
            player=user.player_profile,
            season=season,
            start_date=season.start_date,
            end_date=season.end_date,
            is_active=active,
        )

    def _detail(self, user: User, slug: str) -> dict[str, object]:
        self.client.force_login(user)
        response = self.client.get(f"/api/announcements/{slug}")
        self.assertEqual(200, response.status_code, response.content)
        data: dict[str, object] = response.json()
        return data

    def _listed(self, user: User) -> dict[str, dict[str, object]]:
        self.client.force_login(user)
        response = self.client.get("/api/announcements/")
        self.assertEqual(200, response.status_code, response.content)
        return {a["slug"]: a for a in response.json()}

    def assert_readable(self, data: dict[str, object]) -> None:
        self.assertTrue(data["can_read"])
        self.assertEqual(SECRET, data["content"])
        self.assertEqual("Sign up", data["action_text"])
        self.assertEqual("https://example.com/trials", data["action_url"])

    def assert_locked(self, data: dict[str, object]) -> None:
        self.assertFalse(data["can_read"])
        self.assertEqual("", data["content"])
        self.assertIsNone(data["action_text"])
        self.assertIsNone(data["action_url"])
        self.assertEqual("Trials", data["title"])

    def test_non_member_gets_members_only_post_without_content(self) -> None:
        user = self._user("nonmember@example.com")
        self.assert_locked(self._detail(user, self.members_only.slug))
        self.assert_locked(self._listed(user)[self.members_only.slug])

    def test_inactive_subscription_is_locked(self) -> None:
        user = self._user("lapsed@example.com")
        self._subscribe(user, active=False)
        self.assert_locked(self._detail(user, self.members_only.slug))

    def test_user_without_player_profile_is_locked(self) -> None:
        user = self._user("noprofile@example.com", player=False)
        self.assert_locked(self._detail(user, self.members_only.slug))

    def test_member_reads_members_only_post(self) -> None:
        user = self._user("member@example.com")
        self._subscribe(user, active=True)
        self.assert_readable(self._detail(user, self.members_only.slug))
        self.assert_readable(self._listed(user)[self.members_only.slug])

    def test_staff_without_membership_reads_members_only_post(self) -> None:
        user = self._user("staff@example.com", staff=True, player=False)
        self.assert_readable(self._detail(user, self.members_only.slug))
        self.assert_readable(self._listed(user)[self.members_only.slug])

    def test_public_post_is_readable_by_non_member(self) -> None:
        user = self._user("reader@example.com")
        data = self._detail(user, self.public.slug)
        self.assertTrue(data["can_read"])
        self.assertEqual("<p>Nationals in March</p>", data["content"])

    def test_anonymous_cannot_fetch_announcements(self) -> None:
        self.assertEqual(
            401, self.client.get(f"/api/announcements/{self.members_only.slug}").status_code
        )
        self.assertEqual(401, self.client.get("/api/announcements/").status_code)

    def test_non_staff_does_not_see_drafts(self) -> None:
        draft = Announcement.objects.create(
            title="Draft", content="<p>Not yet</p>", author=self.author, is_published=False
        )
        user = self._user("reader@example.com")
        self.assertNotIn(draft.slug, self._listed(user))
        self.client.force_login(user)
        self.assertEqual(404, self.client.get(f"/api/announcements/{draft.slug}").status_code)

    def test_staff_sees_drafts(self) -> None:
        draft = Announcement.objects.create(
            title="Draft", content="<p>Not yet</p>", author=self.author, is_published=False
        )
        user = self._user("staff@example.com", staff=True)
        self.assertIn(draft.slug, self._listed(user))
        self.assertEqual("<p>Not yet</p>", self._detail(user, draft.slug)["content"])


class AnnouncementEmailTestCase(TestCase):
    def setUp(self) -> None:
        self.author = User.objects.create(username="author@example.com", is_staff=True)
        user = User.objects.create(username="player@example.com", email="player@example.com")
        Player.objects.create(user=user, date_of_birth="1990-01-01")

    def _announcement(self, *, members_only: bool) -> Announcement:
        return Announcement.objects.create(
            title="Trials",
            content=SECRET,
            author=self.author,
            is_members_only=members_only,
            is_published=True,
        )

    def test_email_to_all_users_leaves_out_members_only_text(self) -> None:
        tasks = send_announcement_to_all_users(self._announcement(members_only=True))
        self.assertEqual(1, len(tasks))
        email = json.dumps(tasks[0].data)
        self.assertNotIn("Selection trials", email)
        self.assertIn("for India Ultimate members", email)

    def test_email_to_all_users_quotes_members_only_text_to_members(self) -> None:
        member = User.objects.create(username="member@example.com", email="member@example.com")
        player = Player.objects.create(user=member, date_of_birth="1990-01-01")
        season = Season.current()
        assert season is not None  # noqa: S101 - the seeded seasons cover today
        Subscription.objects.create(
            player=player,
            season=season,
            start_date=season.start_date,
            end_date=season.end_date,
            is_active=True,
        )

        tasks = send_announcement_to_all_users(self._announcement(members_only=True))

        emails = {t.data["to"][0]: json.dumps(t.data) for t in tasks}
        self.assertEqual({"member@example.com", "player@example.com"}, set(emails))
        self.assertIn("Selection trials", emails["member@example.com"])
        self.assertNotIn("Selection trials", emails["player@example.com"])

    def test_email_to_all_users_quotes_public_text(self) -> None:
        tasks = send_announcement_to_all_users(self._announcement(members_only=False))
        self.assertIn("Selection trials", json.dumps(tasks[0].data))

    def test_single_test_email_quotes_members_only_text(self) -> None:
        tasks = send_announcement_to_email(self._announcement(members_only=True), "m@example.com")
        self.assertIn("Selection trials", json.dumps(tasks[0].data))

    def test_turning_off_announcements_stops_the_emails(self) -> None:
        member = User.objects.get(username="player@example.com")
        season = Season.current()
        assert season is not None  # noqa: S101 - the seeded seasons cover today
        Subscription.objects.create(
            player=member.player_profile,
            season=season,
            start_date=season.start_date,
            end_date=season.end_date,
            is_active=True,
        )
        self.client.force_login(member)
        r = self.client.put(
            "/api/reminders/preferences",
            {"group": "announcements", "on": False},
            content_type="application/json",
        )
        self.assertEqual(200, r.status_code)

        announcement = self._announcement(members_only=False)
        self.assertEqual([], send_announcement_to_all_users(announcement))
        self.assertEqual([], send_announcement_to_members(announcement))

    def test_the_email_unsubscribes_from_announcements_in_one_click(self) -> None:
        (task,) = send_announcement_to_all_users(self._announcement(members_only=False))
        header = task.data["headers"]["List-Unsubscribe"]
        self.assertEqual(
            "List-Unsubscribe=One-Click", task.data["headers"]["List-Unsubscribe-Post"]
        )
        one_click = header[header.index("/api/") : header.index(">")]
        self.assertIn(
            one_click.replace("/api/reminders/unsubscribe/one-click", ""), task.data["html_content"]
        )

        self.assertEqual(200, self.client.post(one_click).status_code)
        player = User.objects.get(username="player@example.com")
        self.assertTrue(ReminderOptOut.objects.filter(user=player, group="announcements").exists())
        self.assertEqual([], send_announcement_to_all_users(self._announcement(members_only=False)))

    def test_email_to_all_users_quotes_members_only_text_to_staff(self) -> None:
        staff = User.objects.create(
            username="staff@example.com", email="staff@example.com", is_staff=True
        )
        Player.objects.create(user=staff, date_of_birth="1990-01-01")

        tasks = send_announcement_to_all_users(self._announcement(members_only=True))

        emails = {t.data["to"][0]: json.dumps(t.data) for t in tasks}
        self.assertIn("Selection trials", emails["staff@example.com"])
        self.assertNotIn("Selection trials", emails["player@example.com"])


class MembersOnlyReadersTestCase(TestCase):
    def test_bulk_rule_matches_per_user_rule(self) -> None:
        season = Season.current()
        assert season is not None  # noqa: S101 - the seeded seasons cover today
        later = Season.objects.create(
            name="Next season",
            start_date=season.end_date + datetime.timedelta(days=1),
            end_date=season.end_date + datetime.timedelta(days=365),
        )

        def player(name: str, *, staff: bool = False) -> User:
            user = User.objects.create(username=name, email=f"{name}@example.com", is_staff=staff)
            Player.objects.create(user=user, date_of_birth="1990-01-01")
            return user

        def subscribe(user: User, on: Season, *, active: bool) -> None:
            Subscription.objects.create(
                player=user.player_profile,
                season=on,
                start_date=on.start_date,
                end_date=on.end_date,
                is_active=active,
            )

        subscribe(player("active"), season, active=True)
        subscribe(player("lapsed"), season, active=False)
        subscribe(player("next_season"), later, active=True)
        lapsed_with_next = player("lapsed_with_next")
        subscribe(lapsed_with_next, season, active=False)
        subscribe(lapsed_with_next, later, active=True)
        player("none")
        player("staff", staff=True)
        User.objects.create(username="staff_no_profile", is_staff=True)
        User.objects.create(username="no_profile")

        users = User.objects.all()
        expected = {u.username for u in users if can_read_members_only(u)}
        actual = set(members_only_readers(users).values_list("username", flat=True))
        self.assertEqual(expected, actual)
        self.assertEqual({"active", "next_season", "staff", "staff_no_profile"}, expected)


FORM_URL = "https://hub.indiaultimate.org/forms/trials"


class KeyDatesTestCase(TestCase):
    def setUp(self) -> None:
        self.staff = User.objects.create(username="kd@example.com", is_staff=True)
        self.client.force_login(self.staff)

    def send(self, method: str, path: str, data: dict[str, object]) -> Any:
        return getattr(self.client, method)(
            f"/api/announcements/{path}", data=json.dumps(data), content_type="application/json"
        )

    def create(self, **fields: object) -> Any:
        return self.send("post", "", {"title": "Trials", "content": "<p>Hi</p>", **fields})

    def make(self, **fields: object) -> Announcement:
        return Announcement.objects.create(
            title="Trials", content="<p>Hi</p>", author=self.staff, is_published=True, **fields
        )

    def make_form(self, **fields: object) -> Form:
        values = {
            "title": "Trials form",
            "slug": "trials",
            "closes_at": datetime.datetime(2026, 12, 9, 18, 29, tzinfo=datetime.UTC),
            **fields,
        }
        return Form.objects.create(**values)

    def detail(self, announcement: Announcement) -> dict[str, Any]:
        data: dict[str, Any] = self.client.get(f"/api/announcements/{announcement.slug}").json()
        return data

    def test_rows_are_stored_sorted_and_trimmed(self) -> None:
        rows = [
            {"date": "2026-12-20", "label": "  Final  "},
            {"date": "2026-12-01", "label": "Registration opens"},
            {"date": "2026-12-10", "label": "Squads due"},
        ]
        response = self.create(key_dates=rows)
        self.assertEqual(201, response.status_code, response.content)
        self.assertEqual(
            [
                {"date": "2026-12-01", "label": "Registration opens", "from_form": False},
                {"date": "2026-12-10", "label": "Squads due", "from_form": False},
                {"date": "2026-12-20", "label": "Final", "from_form": False},
            ],
            response.json()["key_dates"],
        )
        self.assertEqual("2026-12-20", Announcement.objects.get().key_dates[2]["date"])

    def test_bad_rows_are_refused_with_a_message(self) -> None:
        cases = {
            "Key dates need a real date, like 2026-12-31.": [{"date": "2026-02-30", "label": "x"}],
            "Say what happens on this date.": [{"date": "2026-12-31", "label": "  "}],
            "Keep what happens to 80 characters or fewer.": [
                {"date": "2026-12-31", "label": "x" * 81}
            ],
            "Add at most 20 key dates.": [{"date": "2026-12-31", "label": "x"}] * 21,
        }
        for message, rows in cases.items():
            response = self.create(key_dates=rows)
            self.assertEqual(400, response.status_code)
            self.assertEqual(message, response.json()["message"])
        self.assertEqual(0, Announcement.objects.count())

    def test_update_keeps_key_dates_unless_sent(self) -> None:
        post = self.make(key_dates=[{"date": "2026-12-31", "label": "Final"}])
        self.send("put", post.slug, {"title": "Renamed"})
        post.refresh_from_db()
        self.assertEqual(1, len(post.key_dates))
        self.send("put", post.slug, {"key_dates": []})
        post.refresh_from_db()
        self.assertEqual([], post.key_dates)

    def test_a_linked_form_adds_its_closing_day_in_india(self) -> None:
        self.make_form()
        post = self.make(action_url=FORM_URL, key_dates=[{"date": "2026-12-20", "label": "Final"}])
        self.assertEqual(
            [
                {"date": "2026-12-09", "label": "Trials form closes", "from_form": True},
                {"date": "2026-12-20", "label": "Final", "from_form": False},
            ],
            self.detail(post)["key_dates"],
        )

    def test_sending_the_read_rows_back_stores_only_manual_ones(self) -> None:
        self.make_form()
        post = self.make(action_url=FORM_URL, key_dates=[{"date": "2026-12-20", "label": "Final"}])
        rows = self.detail(post)["key_dates"]
        self.assertEqual(2, len(rows))
        self.assertEqual(200, self.send("put", post.slug, {"key_dates": rows}).status_code)
        post.refresh_from_db()
        self.assertEqual([{"date": "2026-12-20", "label": "Final"}], post.key_dates)

    def test_the_form_url_variants(self) -> None:
        self.make_form()
        matching = [
            "https://hub.indiaultimate.org/forms/trials",
            "https://hub.indiaultimate.org/forms/trials/",
            "https://hub.indiaultimate.org/forms/trials?ref=y",
            "/forms/trials",
        ]
        other = [
            "https://hub.indiaultimate.org/forms/trials/edit",
            "https://forms.gle/trials",
            "https://evil.com/forms/trials",
            "http://[x",
        ]
        for url in matching:
            self.assertEqual(1, len(self.detail(self.make(action_url=url))["key_dates"]), url)
        for url in other:
            self.assertEqual([], self.detail(self.make(action_url=url))["key_dates"], url)

    def test_an_inactive_or_open_ended_form_adds_nothing(self) -> None:
        form = self.make_form(is_active=False)
        post = self.make(action_url=FORM_URL)
        self.assertEqual([], self.detail(post)["key_dates"])
        form.is_active = True
        form.closes_at = None
        form.save()
        self.assertEqual([], self.detail(post)["key_dates"])

    def test_a_reader_who_cannot_read_gets_no_dates(self) -> None:
        self.make_form()
        post = self.make(
            is_members_only=True,
            action_url=FORM_URL,
            key_dates=[{"date": str(today() + datetime.timedelta(days=10)), "label": "Final"}],
        )
        user = User.objects.create(username="plain@example.com")
        self.client.force_login(user)
        for data in (self.detail(post), self.client.get("/api/announcements/").json()[0]):
            self.assertEqual([], data["key_dates"])
            self.assertIsNone(data["next_date"])

    def test_the_list_gives_the_next_date_from_india_today(self) -> None:
        post = self.make(
            key_dates=[
                {"date": "2026-12-01", "label": "Opens"},
                {"date": "2026-12-10", "label": "Squads due"},
            ]
        )
        with mock.patch(
            "server.announcements.schema.today", return_value=datetime.date(2026, 12, 2)
        ):
            listed = self.client.get("/api/announcements/").json()
        self.assertEqual("Squads due", listed[0]["next_date"]["label"])
        with mock.patch(
            "server.announcements.schema.today", return_value=datetime.date(2026, 12, 11)
        ):
            self.assertIsNone(self.client.get("/api/announcements/").json()[0]["next_date"])
        self.assertEqual(post.slug, listed[0]["slug"])

    def test_a_hand_written_bad_row_is_skipped(self) -> None:
        post = self.make(
            key_dates=[
                {"date": "soon", "label": "Bad date"},
                {"date": "2026-12-20"},
                {"date": "2026-12-21", "label": "Fine"},
            ]
        )
        self.assertEqual(
            [{"date": "2026-12-21", "label": "Fine", "from_form": False}],
            self.detail(post)["key_dates"],
        )

    def test_a_stored_value_that_is_not_a_list_is_ignored(self) -> None:
        post = self.make()
        for value in (5, {"date": "2026-12-21", "label": "Fine"}):
            Announcement.objects.filter(pk=post.pk).update(key_dates=value)
            self.assertEqual([], self.detail(post)["key_dates"])
            self.assertEqual([], self.client.get("/api/announcements/").json()[0]["key_dates"])

    def test_the_list_runs_the_same_queries_for_any_number_of_linked_forms(self) -> None:
        self.make_form()
        self.make(action_url=FORM_URL)
        with CaptureQueriesContext(connection) as one:
            self.client.get("/api/announcements/")
        self.make(action_url=FORM_URL + "/")
        self.make(action_url=FORM_URL + "?a=b")
        with CaptureQueriesContext(connection) as three:
            self.client.get("/api/announcements/")
        self.assertEqual(len(one), len(three))
