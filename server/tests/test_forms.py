import csv
import datetime
import io
import json
from typing import Any
from unittest import mock
from zoneinfo import ZoneInfo

import razorpay
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from server.committee.models import Committee, Role
from server.core.models import User
from server.forms.access import can_create_forms, can_manage_form
from server.forms.models import Form, FormResponse
from server.forms.utils import closed_message, mark_form_response_paid
from server.subscription.refunds import RefundRefused
from server.transaction.models import RazorpayRefund, RazorpayTransaction
from server.utils import today

TEST_PASSWORD = "test_password_123"  # nosec B105


class FormsAPITestCase(TestCase):
    def setUp(self) -> None:
        self.client = Client()
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password=TEST_PASSWORD,
            phone="9999999999",
            first_name="Staff",
            last_name="User",
            is_staff=True,
        )
        self.user = User.objects.create_user(
            username="member",
            email="member@example.com",
            password=TEST_PASSWORD,
            phone="8888888888",
            first_name="Member",
            last_name="User",
        )
        self.form = Form.objects.create(
            title="Feedback Form",
            slug="feedback-form",
            description="Tell us what you think",
            fields=[
                {
                    "key": "comments",
                    "label": "Comments",
                    "type": "textarea",
                    "required": True,
                    "options": [],
                },
                {
                    "key": "rating",
                    "label": "Rating",
                    "type": "dropdown",
                    "required": False,
                    "options": ["Good", "Okay", "Bad"],
                },
            ],
            payment_amount=None,
            is_active=True,
            created_by=self.staff,
        )

    def _login(self, user: User) -> None:
        self.client.force_login(user)

    def _payload(self, sections: list[dict[str, Any]], fields: list[dict[str, Any]]) -> Any:
        self._login(self.staff)
        return self.client.post(
            "/api/forms/",
            data=json.dumps({"title": "Sectioned", "sections": sections, "fields": fields}),
            content_type="application/json",
        )

    def test_create_form_with_sections_round_trips(self) -> None:
        sections = [
            {"key": "s1", "title": "One", "description": "", "next": "submit"},
            {"key": "s2", "title": "Two", "description": "", "next": ""},
        ]
        fields = [
            {
                "key": "q",
                "label": "Q",
                "type": "radio",
                "required": True,
                "options": ["Yes", "No"],
                "section": "s1",
                "goto": {"Yes": "s2", "No": ""},
            }
        ]
        response = self._payload(sections, fields)
        self.assertEqual(response.status_code, 200, response.content)
        got = self.client.get(f"/api/forms/{response.json()['slug']}").json()
        self.assertEqual(got["sections"], sections)
        self.assertEqual(got["fields"][0]["goto"], {"Yes": "s2", "No": ""})

    def test_create_legacy_payload_still_works(self) -> None:
        self._login(self.staff)
        response = self.client.post(
            "/api/forms/",
            data=json.dumps(
                {
                    "title": "Old",
                    "fields": [{"key": "a", "label": "A", "type": "text"}],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["sections"], [])

    def test_structure_rejections(self) -> None:
        def sec(key: str, nxt: str = "") -> dict[str, Any]:
            return {"key": key, "title": "", "description": "", "next": nxt}

        def fld(
            section: str = "s1",
            type: str = "radio",
            goto: dict[str, str] | None = None,
            key: str = "q",
        ) -> dict[str, Any]:
            return {
                "key": key,
                "label": key,
                "type": type,
                "options": ["Yes", "No"] if type == "radio" else [],
                "section": section,
                "goto": goto or {},
            }

        two = [sec("s1"), sec("s2")]
        cases = {
            "duplicate key": ([sec("s1"), sec("s1")], [fld()]),
            "empty key": ([sec("")], [fld("")]),
            "unknown field section": (two, [fld("zzz")]),
            "section without sections": ([], [fld("s1")]),
            "goto without sections": ([], [fld("", goto={"Yes": "submit"})]),
            "goto on text": (two, [fld(type="text", goto={"Yes": "s2"})]),
            "goto key not option": (two, [fld(goto={"Maybe": "s2"})]),
            "goto own section": (two, [fld(goto={"Yes": "s1"})]),
            "goto earlier section": (two, [fld("s2", goto={"Yes": "s1"})]),
            "goto unknown": (two, [fld(goto={"Yes": "nope"})]),
            "next backwards": ([sec("s1"), sec("s2", "s1")], [fld("s2")]),
            "two branching in a section": (
                two,
                [fld(goto={"Yes": "s2"}), fld(goto={"No": "s2"}, key="r")],
            ),
        }
        for name, (sections, fields) in cases.items():
            with self.subTest(name):
                response = self._payload(sections, fields)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertTrue(response.json()["message"])

    def test_update_rejects_bad_structure(self) -> None:
        self._login(self.staff)
        sections = [
            {"key": "s1", "title": "", "description": "", "next": ""},
            {"key": "s2", "title": "", "description": "", "next": ""},
        ]
        field = {
            "key": "q",
            "label": "Q",
            "type": "radio",
            "options": ["Yes"],
            "section": "s2",
            "goto": {"Yes": "s1"},
        }
        response = self.client.put(
            f"/api/forms/{self.form.slug}",
            data=json.dumps({"title": "Changed", "sections": sections, "fields": [field]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.form.refresh_from_db()
        self.assertEqual(self.form.title, "Feedback Form")
        self.assertEqual(self.form.sections, [])

    def test_update_form_can_stop_accepting_responses(self) -> None:
        self._login(self.staff)
        payload = {
            "title": self.form.title,
            "description": self.form.description,
            "fields": self.form.fields,
            "payment_amount": None,
            "is_active": False,
        }
        response = self.client.put(
            f"/api/forms/{self.form.slug}",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data["is_active"])
        self.form.refresh_from_db()
        self.assertFalse(self.form.is_active)

    def test_submit_rejected_when_form_inactive(self) -> None:
        self.form.is_active = False
        self.form.save(update_fields=["is_active"])
        self._login(self.user)

        response = self.client.post(
            f"/api/forms/{self.form.slug}/responses",
            data=json.dumps({"answers": {"comments": "Hello"}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("not active", response.json()["message"])
        self.assertEqual(FormResponse.objects.count(), 0)

    def _submit_comment(self) -> Any:
        self._login(self.user)
        return self.client.post(
            f"/api/forms/{self.form.slug}/responses",
            data=json.dumps({"answers": {"comments": "Hello"}}),
            content_type="application/json",
        )

    def _close_at(self, closes_at: datetime.datetime) -> None:
        self.form.closes_at = closes_at
        self.form.save(update_fields=["closes_at"])

    def test_submit_after_closing_is_rejected(self) -> None:
        self._close_at(timezone.now() - datetime.timedelta(minutes=1))
        response = self._submit_comment()
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json()["closed"])
        self.assertEqual(FormResponse.objects.count(), 0)

    def test_submit_at_closing_instant_is_rejected(self) -> None:
        closes = timezone.now() + datetime.timedelta(hours=1)
        self._close_at(closes)
        with mock.patch("server.forms.models.timezone.now", return_value=closes):
            response = self._submit_comment()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(FormResponse.objects.count(), 0)

    def test_submit_before_closing_works(self) -> None:
        self._close_at(timezone.now() + datetime.timedelta(hours=1))
        response = self._submit_comment()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_closed_message_same_day(self) -> None:
        ist = ZoneInfo("Asia/Kolkata")
        self.form.closes_at = datetime.datetime(2026, 12, 9, 23, 59, tzinfo=ist)
        now = datetime.datetime(2026, 12, 9, 23, 59, 30, tzinfo=ist)
        self.assertEqual(
            closed_message(self.form, now),
            "This form closed at 11:59 PM, before your answers arrived.",
        )

    def test_closed_message_other_day(self) -> None:
        ist = ZoneInfo("Asia/Kolkata")
        self.form.closes_at = datetime.datetime(2026, 12, 3, 23, 59, tzinfo=ist)
        now = datetime.datetime(2026, 12, 6, 10, 0, tzinfo=ist)
        self.assertEqual(
            closed_message(self.form, now), "This form closed on Thu 3 Dec at 11:59 PM."
        )

    def test_inactive_form_still_404(self) -> None:
        self.form.is_active = False
        self.form.save(update_fields=["is_active"])
        self.assertEqual(self._submit_comment().status_code, 404)

    def test_list_and_detail_expose_closing(self) -> None:
        closes = timezone.now().replace(microsecond=0) - datetime.timedelta(days=1)
        self._close_at(closes)
        self._login(self.user)
        listed = self.client.get("/api/forms/").json()[0]
        detail = self.client.get(f"/api/forms/{self.form.slug}").json()
        for data in (listed, detail):
            self.assertFalse(data["is_open"])
            self.assertEqual(datetime.datetime.fromisoformat(data["closes_at"]), closes)

    def test_create_and_update_set_closes_at(self) -> None:
        self._login(self.staff)
        payload: dict[str, Any] = {
            "title": self.form.title,
            "fields": self.form.fields,
            "closes_at": "2026-12-09T18:29:00Z",
        }
        url = f"/api/forms/{self.form.slug}"

        def put() -> Any:
            return self.client.put(url, data=json.dumps(payload), content_type="application/json")

        self.assertEqual(put().status_code, 200)
        self.form.refresh_from_db()
        self.assertEqual(
            self.form.closes_at, datetime.datetime(2026, 12, 9, 18, 29, tzinfo=datetime.UTC)
        )
        payload["closes_at"] = None
        self.assertEqual(put().status_code, 200)
        self.form.refresh_from_db()
        self.assertIsNone(self.form.closes_at)
        created = self.client.post(
            "/api/forms/",
            data=json.dumps({**payload, "closes_at": "2026-12-09T18:29:00Z"}),
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(
            Form.objects.get(slug=created.json()["slug"]).closes_at,
            datetime.datetime(2026, 12, 9, 18, 29, tzinfo=datetime.UTC),
        )

    def test_a_save_that_leaves_out_closes_at_keeps_it(self) -> None:
        self._login(self.staff)
        closes = datetime.datetime(2026, 12, 9, 18, 29, tzinfo=datetime.UTC)
        self._close_at(closes)
        payload = {"title": "Renamed", "fields": self.form.fields}
        response = self.client.put(
            f"/api/forms/{self.form.slug}",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.form.refresh_from_db()
        self.assertEqual(self.form.title, "Renamed")
        self.assertEqual(self.form.closes_at, closes)

    def test_a_save_that_leaves_out_sections_keeps_them(self) -> None:
        sections = [{"key": "s1", "title": "One", "description": "", "next": "submit"}]
        fields = [{"key": "q", "label": "Q", "type": "text", "required": True, "section": "s1"}]
        slug = self._payload(sections, fields).json()["slug"]
        url = f"/api/forms/{slug}"

        def put(**extra: Any) -> Any:
            body = {"title": "Renamed", "fields": fields, **extra}
            return self.client.put(url, data=json.dumps(body), content_type="application/json")

        self.assertEqual(put().status_code, 200)
        self.assertEqual(Form.objects.get(slug=slug).sections, sections)
        self.assertEqual(Form.objects.get(slug=slug).title, "Renamed")
        plain = [{"key": "q", "label": "Q", "type": "text", "required": True}]
        self.assertEqual(put(sections=[], fields=plain).status_code, 200)
        self.assertEqual(Form.objects.get(slug=slug).sections, [])

    def test_naive_closing_time_is_rejected(self) -> None:
        self._login(self.staff)
        payload = {"title": self.form.title, "fields": self.form.fields}
        payload["closes_at"] = "2026-12-09T23:59:00"
        for call, url in (
            (self.client.put, f"/api/forms/{self.form.slug}"),
            (self.client.post, "/api/forms/"),
        ):
            response = call(url, data=json.dumps(payload), content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()["message"], "Give the closing time with a timezone.")

    def test_payment_after_closing_still_marks_paid(self) -> None:
        order = RazorpayTransaction.objects.create(
            order_id="order_form",
            amount=100,
            currency="INR",
            status="created",
            user=self.user,
            type="form",
        )
        response = FormResponse.objects.create(
            form=self.form, user=self.user, answers={}, transaction=order
        )
        self._close_at(timezone.now() - datetime.timedelta(minutes=5))
        mark_form_response_paid(order)
        response.refresh_from_db()
        self.assertTrue(response.is_paid)

    def test_submit_allowed_when_form_active(self) -> None:
        self._login(self.user)
        response = self.client.post(
            f"/api/forms/{self.form.slug}/responses",
            data=json.dumps({"answers": {"comments": "Great event", "rating": "Good"}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(FormResponse.objects.filter(is_paid=True).count(), 1)

    def _branching_form(self, a_next: str = "", goto: bool = True) -> Form:
        def text(key: str, label: str, section: str) -> dict[str, Any]:
            return {
                "key": key,
                "label": label,
                "type": "text",
                "required": True,
                "options": [],
                "section": section,
            }

        radio: dict[str, Any] = {
            "key": "route",
            "label": "Route",
            "type": "radio",
            "required": False,
            "options": ["Skip", "All"],
            "section": "s_a",
        }
        if goto:
            radio["goto"] = {"Skip": "s_c", "All": ""}
        return Form.objects.create(
            title="Branching",
            slug="branching",
            sections=[
                {"key": "s_a", "title": "A", "description": "", "next": a_next},
                {"key": "s_b", "title": "B", "description": "", "next": ""},
                {"key": "s_c", "title": "C", "description": "", "next": ""},
            ],
            fields=[
                radio,
                text("a", "A field", "s_a"),
                text("b", "B field", "s_b"),
                text("c", "C field", "s_c"),
            ],
            is_active=True,
            created_by=self.staff,
        )

    def _submit(self, form: Form, answers: dict[str, Any]) -> Any:
        self._login(self.user)
        return self.client.post(
            f"/api/forms/{form.slug}/responses",
            data=json.dumps({"answers": answers}),
            content_type="application/json",
        )

    def test_branch_skips_required_section(self) -> None:
        form = self._branching_form()
        response = self._submit(form, {"route": "Skip", "a": "1", "c": "3"})
        self.assertEqual(response.status_code, 200)

    def test_branch_on_path_still_required(self) -> None:
        form = self._branching_form()
        response = self._submit(form, {"route": "All", "a": "1", "c": "3"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("B field", response.json()["message"])

    def test_abandoned_branch_answers_not_stored(self) -> None:
        form = self._branching_form()
        self._submit(form, {"route": "Skip", "a": "1", "b": "2", "c": "3"})
        self.assertEqual(set(FormResponse.objects.get().answers), {"route", "a", "c"})

    def test_unanswered_optional_branch_falls_through(self) -> None:
        form = self._branching_form()
        response = self._submit(form, {"a": "1", "c": "3"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("B field", response.json()["message"])

    def test_section_next_submit_ends_form(self) -> None:
        form = self._branching_form(a_next="submit", goto=False)
        response = self._submit(form, {"a": "1", "b": "2", "c": "3"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(FormResponse.objects.get().answers, {"a": "1"})

    def test_legacy_form_unchanged(self) -> None:
        self.assertEqual(self._submit(self.form, {"rating": "Good"}).status_code, 400)
        response = self._submit(self.form, {"comments": "Hi", "rating": "Good"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(FormResponse.objects.get().answers, {"comments": "Hi", "rating": "Good"})

    def test_unknown_answer_keys_not_stored(self) -> None:
        self._submit(self.form, {"comments": "Hi", "extra": "x"})
        self.assertEqual(FormResponse.objects.get().answers, {"comments": "Hi"})

    def test_non_string_branch_answer_is_invalid_choice(self) -> None:
        form = self._branching_form()
        response = self._submit(form, {"route": ["Skip"], "a": "1", "b": "2", "c": "3"})
        self.assertEqual(response.status_code, 400)

    def test_inactive_forms_hidden_from_non_staff_list(self) -> None:
        self.form.is_active = False
        self.form.save(update_fields=["is_active"])

        self._login(self.user)
        response = self.client.get("/api/forms/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

        self._login(self.staff)
        response = self.client.get("/api/forms/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertFalse(response.json()[0]["is_active"])

    def test_export_responses_csv(self) -> None:
        FormResponse.objects.create(
            form=self.form,
            user=self.user,
            answers={"comments": "Loved it", "rating": "Good"},
            is_paid=True,
        )
        FormResponse.objects.create(
            form=self.form,
            user=self.user,
            answers={"comments": "Needs work", "rating": ["Okay", "Bad"]},
            is_paid=True,
        )
        # Unpaid responses must not appear in the export.
        FormResponse.objects.create(
            form=self.form,
            user=self.user,
            answers={"comments": "draft"},
            is_paid=False,
        )

        self._login(self.staff)
        response = self.client.get(f"/api/forms/{self.form.slug}/responses/csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("feedback-form-responses.csv", response["Content-Disposition"])

        rows = list(csv.reader(io.StringIO(response.content.decode())))
        self.assertEqual(rows[0], ["Name", "Email", "Phone", "Submitted", "Comments", "Rating"])
        self.assertEqual(len(rows), 3)  # header + 2 paid responses
        # Newest first
        self.assertEqual(rows[1][0], "Member User")
        self.assertEqual(rows[1][1], "member@example.com")
        self.assertEqual(rows[1][2], "8888888888")
        self.assertEqual(rows[1][4], "Needs work")
        self.assertEqual(rows[1][5], "Okay, Bad")
        self.assertEqual(rows[2][4], "Loved it")
        self.assertEqual(rows[2][5], "Good")

    def test_export_responses_csv_requires_staff(self) -> None:
        self._login(self.user)
        response = self.client.get(f"/api/forms/{self.form.slug}/responses/csv")
        self.assertEqual(response.status_code, 401)


class FormAccessTestCase(TestCase):
    def setUp(self) -> None:
        self.committee = Committee.objects.create(name="Media", slug="media")
        self.staff = User.objects.create_user(
            username="staff", email="s@example.com", phone="1", is_staff=True
        )
        self.member = User.objects.create_user(username="m", email="m@example.com", phone="2")
        self.other = User.objects.create_user(username="o", email="o@example.com", phone="3")
        self.form = Form.objects.create(title="F", slug="f", created_by=self.member)

    def give_role(
        self,
        user: User,
        start: datetime.date | None = None,
        end: datetime.date | None = None,
        **switches: bool,
    ) -> Role:
        return Role.objects.create(
            committee=self.committee,
            user=user,
            title="Member",
            start_date=start or today() - datetime.timedelta(days=30),
            end_date=end,
            **switches,
        )

    def test_staff_can_create(self) -> None:
        self.assertTrue(can_create_forms(self.staff))

    def test_a_role_switch_allows_that_person(self) -> None:
        self.give_role(self.member, can_create_forms=True)
        self.give_role(self.other)

        self.assertTrue(can_create_forms(self.member))
        self.assertFalse(can_create_forms(self.other))

    def test_a_committee_switch_allows_its_people(self) -> None:
        Committee.objects.update(can_create_forms=True)
        self.give_role(self.member)

        self.assertTrue(can_create_forms(self.member))
        self.assertFalse(can_create_forms(self.other))

    def test_a_role_without_a_switch_does_not_allow(self) -> None:
        self.give_role(self.member)

        self.assertFalse(can_create_forms(self.member))

    def test_a_past_or_future_role_does_not_allow(self) -> None:
        Committee.objects.update(can_create_forms=True)
        past = self.give_role(
            self.member, today() - datetime.timedelta(days=30), today(), can_create_forms=True
        )
        self.assertFalse(can_create_forms(self.member))

        past.delete()
        self.give_role(self.member, today() + datetime.timedelta(days=1), can_create_forms=True)
        self.assertFalse(can_create_forms(self.member))

    def test_no_role_does_not_allow(self) -> None:
        Committee.objects.update(can_create_forms=True)

        self.assertFalse(can_create_forms(self.member))

    def test_who_can_manage_a_form(self) -> None:
        role = self.give_role(self.member, can_create_forms=True)
        self.give_role(self.other, can_create_forms=True)

        self.assertTrue(can_manage_form(self.staff, self.form))
        self.assertTrue(can_manage_form(self.member, self.form))
        self.assertFalse(can_manage_form(self.other, self.form))

        role.end_date = today()
        role.save()
        self.assertFalse(can_manage_form(self.member, self.form))

    def test_a_form_with_no_creator_is_managed_by_staff_only(self) -> None:
        orphan = Form.objects.create(title="O", slug="o", created_by=None)
        self.give_role(self.member, can_create_forms=True)

        self.assertTrue(can_manage_form(self.staff, orphan))
        self.assertFalse(can_manage_form(self.member, orphan))
        self.assertFalse(can_manage_form(self.other, orphan))

    def test_me_says_whether_the_user_can_create_forms(self) -> None:
        self.give_role(self.member, can_create_forms=True)

        for user, expected in [(self.member, True), (self.other, False), (self.staff, True)]:
            client = Client()
            client.force_login(user)
            self.assertEqual(expected, client.get("/api/me").json()["can_create_forms"])


class FormCreatorAPITestCase(TestCase):
    def setUp(self) -> None:
        committee = Committee.objects.create(name="Media", slug="media")
        self.staff = User.objects.create_user(
            username="staff", email="s@example.com", phone="1", is_staff=True
        )
        self.creator = User.objects.create_user(username="c", email="c@example.com", phone="2")
        self.rival = User.objects.create_user(username="r", email="r@example.com", phone="3")
        self.plain = User.objects.create_user(username="p", email="p@example.com", phone="4")
        self.roles = [
            Role.objects.create(
                committee=committee,
                user=user,
                title="Member",
                start_date=today() - datetime.timedelta(days=30),
                can_create_forms=True,
            )
            for user in (self.creator, self.rival)
        ]
        self.mine = self.make_form("mine", self.creator)
        self.staffs = self.make_form("staffs", self.staff)

    def make_form(self, slug: str, user: User, is_active: bool = True) -> Form:
        return Form.objects.create(
            title=slug,
            slug=slug,
            created_by=user,
            is_active=is_active,
            fields=[{"key": "q", "label": "Q", "type": "text"}],
        )

    def as_user(self, user: User) -> Client:
        client = Client()
        client.force_login(user)
        return client

    def body(self, **extra: Any) -> str:
        data = {"title": "T", "fields": [{"key": "q", "label": "Q", "type": "text"}], **extra}
        return json.dumps(data)

    def put(self, user: User, form: Form, **extra: Any) -> Any:
        return self.as_user(user).put(
            f"/api/forms/{form.slug}", data=self.body(**extra), content_type="application/json"
        )

    def end_creator_role(self) -> None:
        Role.objects.filter(user=self.creator).update(end_date=today())

    def test_creator_creates_a_form_they_own(self) -> None:
        response = self.as_user(self.creator).post(
            "/api/forms/", data=self.body(), content_type="application/json"
        )

        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual(self.creator, Form.objects.get(slug=response.json()["slug"]).created_by)

    def test_plain_member_cannot_create(self) -> None:
        response = self.as_user(self.plain).post(
            "/api/forms/", data=self.body(), content_type="application/json"
        )

        self.assertEqual(401, response.status_code)

    def test_creator_edits_own_form_and_can_deactivate_it(self) -> None:
        response = self.put(self.creator, self.mine, is_active=False)

        self.assertEqual(200, response.status_code, response.content)
        self.mine.refresh_from_db()
        self.assertFalse(self.mine.is_active)

    def test_creator_cannot_edit_staffs_or_a_rivals_form(self) -> None:
        self.assertEqual(401, self.put(self.creator, self.staffs).status_code)
        self.assertEqual(401, self.put(self.rival, self.mine).status_code)

    def test_creator_reads_responses_of_own_form_only(self) -> None:
        client = self.as_user(self.creator)

        for suffix in ("responses", "responses/csv"):
            self.assertEqual(200, client.get(f"/api/forms/mine/{suffix}").status_code)
            self.assertEqual(401, client.get(f"/api/forms/staffs/{suffix}").status_code)

    def test_ended_role_loses_access_but_staff_keeps_it(self) -> None:
        self.end_creator_role()

        self.assertEqual(401, self.put(self.creator, self.mine).status_code)
        client = self.as_user(self.creator)
        self.assertEqual(401, client.get("/api/forms/mine/responses").status_code)
        self.assertEqual(401, client.get("/api/forms/mine/responses/csv").status_code)
        self.assertEqual(200, self.put(self.staff, self.mine).status_code)
        self.assertEqual(200, self.as_user(self.staff).get("/api/forms/mine/responses").status_code)

    def slugs(self, user: User) -> set[str]:
        return {f["slug"] for f in self.as_user(user).get("/api/forms/").json()}

    def test_list_shows_each_person_what_they_may_see(self) -> None:
        self.make_form("mine-hidden", self.creator, is_active=False)
        self.make_form("rival-hidden", self.rival, is_active=False)

        self.assertEqual({"mine", "staffs", "mine-hidden"}, self.slugs(self.creator))
        self.assertEqual({"mine", "staffs", "mine-hidden", "rival-hidden"}, self.slugs(self.staff))
        self.assertEqual({"mine", "staffs"}, self.slugs(self.plain))

    def test_can_manage_on_list_and_detail(self) -> None:
        expected = {
            self.creator: {"mine": True, "staffs": False},
            self.rival: {"mine": False, "staffs": False},
            self.plain: {"mine": False, "staffs": False},
            self.staff: {"mine": True, "staffs": True},
        }
        for user, want in expected.items():
            client = self.as_user(user)
            listed = {f["slug"]: f["can_manage"] for f in client.get("/api/forms/").json()}
            self.assertEqual(want, listed)
            for slug, can in want.items():
                self.assertEqual(can, client.get(f"/api/forms/{slug}").json()["can_manage"])

    def test_list_query_count_does_not_grow_with_forms(self) -> None:
        client = self.as_user(self.creator)

        with CaptureQueriesContext(connection) as two:
            client.get("/api/forms/")
        for i in range(3):
            self.make_form(f"extra-{i}", self.creator)
        with CaptureQueriesContext(connection) as five:
            client.get("/api/forms/")

        self.assertEqual(5, len(client.get("/api/forms/").json()))
        self.assertEqual(len(two), len(five))


REFUND = "server.transaction.client.razorpay.CLIENT.payment.refund"


def accepted(payment_id: str, data: dict[str, Any]) -> dict[str, str]:
    return {"id": f"rfnd_{data['notes']['hub_refund_id']}", "status": "processed"}


class FormRefundTests(TestCase):
    def setUp(self) -> None:
        self.staff = User.objects.create_user(
            username="staff", email="staff@example.com", is_staff=True
        )
        self.form = Form.objects.create(
            title="Worlds tryouts",
            slug="worlds-tryouts",
            fields=[],
            payment_amount=50000,
            created_by=self.staff,
        )
        self.paid = []
        for n in range(2):
            member = User.objects.create_user(
                username=f"member{n}",
                email=f"member{n}@example.com",
                first_name=f"Member{n}",
                last_name="Player",
            )
            order = RazorpayTransaction.objects.create(
                order_id=f"order_form_{n}",
                payment_id=f"pay_form_{n}",
                amount=50000,
                currency="INR",
                status="completed",
                user=member,
                type="form-payment",
            )
            self.paid.append(
                FormResponse.objects.create(
                    form=self.form, user=member, is_paid=True, transaction=order
                )
            )
        by_hand = User.objects.create_user(username="byhand", email="byhand@example.com")
        self.by_hand = FormResponse.objects.create(form=self.form, user=by_hand, is_paid=True)
        self.client.force_login(self.staff)

    def refund_one(self, response: FormResponse, reason: str = "Tryouts cancelled") -> Any:
        return self.client.post(
            f"/api/forms/{self.form.slug}/responses/{response.id}/refund",
            data=json.dumps({"reason": reason}),
            content_type="application/json",
        )

    def refund_all(self, reason: str = "Tryouts cancelled") -> Any:
        return self.client.post(
            f"/api/forms/{self.form.slug}/refund-all",
            data=json.dumps({"reason": reason}),
            content_type="application/json",
        )

    def statuses(self) -> dict[int, Any]:
        rows = self.client.get(f"/api/forms/{self.form.slug}/responses").json()
        return {row["id"]: row["refund_status"] for row in rows}

    def test_staff_refund_one_person(self) -> None:
        with mock.patch(REFUND, side_effect=accepted):
            response = self.refund_one(self.paid[0])

        self.assertEqual(200, response.status_code)
        self.assertEqual("refunded", response.json()["refund_status"])
        refund = RazorpayRefund.objects.get()
        self.assertEqual(50000, refund.amount)
        self.assertEqual(self.paid[0].transaction, refund.transaction)
        self.assertIsNone(self.statuses()[self.paid[1].id])

    def test_refund_all_refunds_everyone_who_paid(self) -> None:
        with mock.patch(REFUND, side_effect=accepted):
            response = self.refund_all()

        self.assertEqual({"refunded": 2, "skipped": 1, "failed": []}, response.json())
        self.assertEqual(2, RazorpayRefund.objects.count())

    def test_refund_all_twice_refunds_nothing_more(self) -> None:
        with mock.patch(REFUND, side_effect=accepted) as razorpay:
            self.refund_all()
            again = self.refund_all()

        self.assertEqual({"refunded": 0, "skipped": 3, "failed": []}, again.json())
        self.assertEqual(2, razorpay.call_count)

    def test_one_refusal_does_not_stop_the_rest(self) -> None:
        with mock.patch(
            REFUND,
            side_effect=[
                razorpay.errors.BadRequestError("nope"),
                {"id": "rfnd_ok", "status": "processed"},
            ],
        ):
            response = self.refund_all()

        body = response.json()
        self.assertEqual(1, body["refunded"])
        self.assertEqual(["Member0 Player"], [f["name"] for f in body["failed"]])
        self.assertIn("nope", body["failed"][0]["error"])
        self.assertEqual("failed", self.statuses()[self.paid[0].id])
        self.assertEqual("refunded", self.statuses()[self.paid[1].id])

    def test_a_creator_who_is_not_staff_cannot_refund(self) -> None:
        creator = User.objects.create_user(username="creator", email="creator@example.com")
        self.form.created_by = creator
        self.form.save()
        Role.objects.create(
            committee=Committee.objects.create(name="Selection", slug="selection"),
            user=creator,
            title="Member",
            start_date=today() - datetime.timedelta(days=30),
            can_create_forms=True,
        )
        self.assertTrue(can_manage_form(creator, self.form))
        self.client.force_login(creator)

        with mock.patch(REFUND, side_effect=accepted) as razorpay:
            self.assertEqual(401, self.refund_one(self.paid[0]).status_code)
            self.assertEqual(401, self.refund_all().status_code)

        razorpay.assert_not_called()

    def test_a_refund_needs_a_reason(self) -> None:
        with mock.patch(REFUND, side_effect=accepted) as razorpay:
            self.assertEqual(400, self.refund_one(self.paid[0], reason="  ").status_code)
            self.assertEqual(400, self.refund_all(reason="  ").status_code)

        razorpay.assert_not_called()

    def test_a_pending_refund_shows_pending(self) -> None:
        with mock.patch(REFUND, return_value={"id": "rfnd_slow", "status": "pending"}):
            self.refund_one(self.paid[0])

        self.assertEqual("pending", self.statuses()[self.paid[0].id])

    def test_no_transaction_cannot_be_refunded(self) -> None:
        with mock.patch(REFUND, side_effect=accepted) as razorpay:
            response = self.refund_one(self.by_hand)

        self.assertEqual(400, response.status_code)
        razorpay.assert_not_called()

    def test_each_row_shows_its_payment_and_refund_ids(self) -> None:
        with mock.patch(REFUND, side_effect=accepted):
            self.refund_one(self.paid[0])

        rows = {
            row["id"]: row
            for row in self.client.get(f"/api/forms/{self.form.slug}/responses").json()
        }
        refund = RazorpayRefund.objects.get()

        self.assertEqual("pay_form_0", rows[self.paid[0].id]["payment_id"])
        self.assertEqual(refund.razorpay_refund_id, rows[self.paid[0].id]["refund_id"])
        self.assertEqual("pay_form_1", rows[self.paid[1].id]["payment_id"])
        self.assertIsNone(rows[self.paid[1].id]["refund_id"])
        self.assertIsNone(rows[self.by_hand.id]["payment_id"])

    def test_an_order_marked_refunded_by_hand_is_not_refunded_again(self) -> None:
        RazorpayTransaction.objects.filter(order_id="order_form_0").update(status="refunded")

        with mock.patch(REFUND, side_effect=accepted) as razorpay:
            response = self.refund_one(self.paid[0])

        self.assertEqual(400, response.status_code)
        razorpay.assert_not_called()

    def test_a_refund_another_tab_just_made_counts_as_skipped(self) -> None:
        def other_tab_won(order: RazorpayTransaction, by: User, reason: str) -> None:
            RazorpayRefund.objects.create(
                transaction=order, amount=order.amount, reason="other tab", status="processed"
            )
            raise RefundRefused("This order has already been refunded.")

        with mock.patch("server.forms.api.refund_order", side_effect=other_tab_won):
            body = self.refund_all().json()

        self.assertEqual({"refunded": 0, "skipped": 3, "failed": []}, body)

    def test_listing_responses_does_not_query_per_row(self) -> None:
        url = f"/api/forms/{self.form.slug}/responses"
        with CaptureQueriesContext(connection) as three:
            self.client.get(url)
        for n in range(3):
            member = User.objects.create_user(username=f"more{n}", email=f"more{n}@example.com")
            order = RazorpayTransaction.objects.create(
                order_id=f"order_more_{n}",
                payment_id=f"pay_more_{n}",
                amount=50000,
                currency="INR",
                status="completed",
                user=member,
                type="form-payment",
            )
            RazorpayRefund.objects.create(transaction=order, amount=50000, reason="r")
            FormResponse.objects.create(
                form=self.form, user=member, is_paid=True, transaction=order
            )
        with CaptureQueriesContext(connection) as six:
            self.client.get(url)

        self.assertEqual(len(three), len(six))

    def test_only_rows_with_a_payment_can_be_refunded(self) -> None:
        rows = self.client.get(f"/api/forms/{self.form.slug}/responses").json()
        has_payment = {row["id"]: row["has_payment"] for row in rows}
        amounts = {row["id"]: row["paid_amount"] for row in rows}

        self.assertEqual(
            {self.paid[0].id: 50000, self.paid[1].id: 50000, self.by_hand.id: None}, amounts
        )

        self.assertEqual(
            {self.paid[0].id: True, self.paid[1].id: True, self.by_hand.id: False}, has_payment
        )
