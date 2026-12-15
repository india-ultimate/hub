import datetime
from typing import Any
from unittest import mock

import httpx
from dateutil.relativedelta import relativedelta
from django.test import TestCase, override_settings
from django.utils import timezone
from pydantic import BaseModel, ConfigDict

from server.ai import client as ai_client
from server.ai.client import (
    AIUnavailable,
    budget_allows,
    complete_json,
    enabled,
    headers,
    model_trains,
)
from server.ai.limits import allow
from server.ai.models import AISuggestion
from server.ai.privacy import involves_minor
from server.ai.sanitize import Sanitizer, forget_names, name_index
from server.core.models import Guardianship, Player, Team, User
from server.series.models import Series
from server.tests.base import create_event


class Out(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str


ON = override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
BASE = "https://opencode.ai/zen/go/v1"
MODELS_OK = {"data": [{"id": "glm-5.3-flash", "go": {"training": False}}]}


def meters(percent: float = 0, status: str = "ok") -> dict[str, Any]:
    meter = {"status": status, "percent": percent, "resetsAt": "2026-12-23T00:00:00Z"}
    return {"usage": {"rolling": meter, "weekly": {**meter, "percent": 0}, "monthly": meter}}


def answer(body: Any, status: int = 200) -> mock.Mock:
    response = mock.Mock(status_code=status)
    response.json.return_value = body
    return response


def reply(content: str, status: int = 200, allowance: float = 0.0123) -> mock.Mock:
    return answer(
        {
            "choices": [{"message": {"content": content}}],
            "usage": {
                "prompt_tokens": 11,
                "completion_tokens": 7,
                "opencode": {"allowance": allowance},
            },
        },
        status,
    )


def born_years_ago(user: User, years: int) -> Player:
    dob = timezone.now().date() - relativedelta(years=years, days=-1)
    return Player.objects.create(user=user, date_of_birth=dob)


class FakeNetwork(TestCase):
    def setUp(self) -> None:
        ai_client.forget_cached()
        forget_names()
        self.usage: mock.Mock | Exception = answer(meters())
        self.models: mock.Mock | Exception = answer(MODELS_OK)
        self.get = self._patch("httpx.get", side_effect=self._get)
        self.post = self._patch("httpx.post", return_value=reply('{"summary": "x"}'))

    def _patch(self, target: str, **kwargs: Any) -> mock.Mock:
        patcher = mock.patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _get(self, url: str, **kwargs: Any) -> mock.Mock:
        for suffix, response in (("/usage", self.usage), ("/models", self.models)):
            if url == BASE + suffix:
                if isinstance(response, Exception):
                    raise response
                return response
        raise AssertionError(url)


def call(prompt: str = "p") -> tuple[Out, AISuggestion]:
    return complete_json(
        kind="ticket_triage",
        user=None,
        ticket=None,
        system="s",
        prompt=prompt,
        output=Out,
        timeout=5,
    )


class ClientTests(FakeNetwork):
    def test_disabled_without_key_or_flag(self) -> None:
        for flag, key in [(False, "key"), (True, "")]:
            with override_settings(AI_ENABLED=flag, OPENCODE_GO_API_KEY=key):
                self.assertFalse(enabled())
                with self.assertRaises(AIUnavailable):
                    call()
        self.post.assert_not_called()

    @ON
    def test_headers(self) -> None:
        self.assertEqual(
            {
                "Authorization": "Bearer key",
                "User-Agent": "india-ultimate-hub/1.0",
                "x-opencode-session": "abc",
            },
            headers("abc"),
        )

    @ON
    def test_request_shape_and_restoring_names(self) -> None:
        User.objects.create_user(
            username="r", email="r@example.com", first_name="Rahul", last_name="Sharma"
        )
        self.post.return_value = reply('{"summary": "Write to \u27e6PERSON_1\u27e7"}')
        result, row = call("Ticket from Rahul Sharma, mail rahul@example.com")
        sent = self.post.call_args.kwargs
        self.assertEqual(self.post.call_args.args[0], BASE + "/chat/completions")
        body = sent["json"]
        self.assertEqual(body["model"], "glm-5.3-flash")
        self.assertNotIn("Rahul", str(body["messages"]))
        self.assertNotIn("example.com", str(body["messages"]))
        fmt = body["response_format"]
        self.assertEqual(fmt["type"], "json_schema")
        self.assertEqual(
            (fmt["json_schema"]["name"], fmt["json_schema"]["strict"]), ("ticket_triage", True)
        )
        self.assertFalse(fmt["json_schema"]["schema"]["additionalProperties"])
        self.assertEqual(sent["headers"]["Authorization"], "Bearer key")
        self.assertEqual(sent["headers"]["User-Agent"], "india-ultimate-hub/1.0")
        self.assertRegex(sent["headers"]["x-opencode-session"], r"^hub-[0-9a-f-]{36}$")
        self.assertEqual(result.summary, "Write to Rahul Sharma")
        self.assertEqual((row.status, row.prompt_tokens, row.completion_tokens), ("ok", 11, 7))

    @ON
    def test_names_of_user_and_people_are_protected_despite_a_stale_index(self) -> None:
        user = User.objects.create_user(username="s", email="s@example.com")
        other = User.objects.create_user(username="o", email="o@example.com")
        name_index()
        User.objects.filter(pk=user.pk).update(first_name="Yusuf", last_name="Kapoor")
        User.objects.filter(pk=other.pk).update(first_name="Zubin", last_name="Rao")
        user.refresh_from_db()
        other.refresh_from_db()
        complete_json(
            kind="ticket_triage",
            user=user,
            ticket=None,
            system="s",
            prompt="Yusuf Kapoor and Zubin Rao",
            output=Out,
            timeout=5,
            people=[other],
        )
        sent = str(self.post.call_args.kwargs["json"]["messages"])
        self.assertNotRegex(sent, "Yusuf|Kapoor|Zubin|Rao")

    @ON
    def test_allowance_is_stored(self) -> None:
        _, row = call()
        row.refresh_from_db()
        self.assertAlmostEqual(row.allowance, 0.0123)

    @ON
    def test_nothing_is_sent_when_personal_data_would_leak(self) -> None:
        with (
            mock.patch.object(Sanitizer, "protect", side_effect=lambda text: text),
            self.assertRaisesMessage(AIUnavailable, "blocked_pii"),
        ):
            call("write to rahul@example.com")
        self.post.assert_not_called()
        self.assertEqual(list(AISuggestion.objects.values_list("status", flat=True)), ["blocked"])

    @ON
    def test_refused_when_budget_or_training(self) -> None:
        self.usage = answer(meters(percent=60))
        with self.assertRaises(AIUnavailable):
            call()
        self.usage = answer(meters())
        ai_client.forget_cached()
        self.models = answer({"data": [{"id": "glm-5.3-flash", "go": {"training": True}}]})
        with self.assertRaises(AIUnavailable):
            call()
        self.post.assert_not_called()

    @ON
    def test_timeout_logs_failed_and_raises(self) -> None:
        self.post.side_effect = httpx.TimeoutException("slow")
        with self.assertRaises(AIUnavailable):
            call()
        self.assertEqual(list(AISuggestion.objects.values_list("status", flat=True)), ["failed"])

    @ON
    def test_non_200_bad_json_and_wrong_shape_raise(self) -> None:
        for response in [reply("{}", 500), reply("not json"), reply("{}"), reply('{"summary": 3}')]:
            self.post.return_value = response
            with self.assertRaises(AIUnavailable):
                call()
        self.assertEqual(AISuggestion.objects.filter(status="failed").count(), 4)

    @ON
    def test_odd_provider_json_raises_and_logs(self) -> None:
        self.post.return_value = answer(["nope"])
        with self.assertRaises(AIUnavailable):
            call()
        null_tokens = reply('{"summary": "x"}')
        null_tokens.json.return_value["usage"] = {"prompt_tokens": None}
        self.post.return_value = null_tokens
        result, row = call()
        self.assertEqual(("x", 0), (result.summary, row.prompt_tokens))
        self.assertEqual(AISuggestion.objects.filter(status="failed").count(), 1)


class BudgetTests(FakeNetwork):
    def test_thresholds(self) -> None:
        for percent, helper, agent in [
            (59, True, True),
            (60, False, True),
            (89, False, True),
            (90, False, False),
        ]:
            ai_client.forget_cached()
            self.usage = answer(meters(percent=percent))
            self.assertEqual(
                (helper, agent), (budget_allows("helper"), budget_allows("agent")), percent
            )

    def test_rate_limited_refuses_both(self) -> None:
        self.usage = answer(meters(status="rate-limited"))
        self.assertEqual((False, False), (budget_allows("helper"), budget_allows("agent")))

    def test_unreadable_usage_allows(self) -> None:
        for broken in (httpx.TimeoutException("x"), answer({}, 500), answer(["x"])):
            ai_client.forget_cached()
            self.usage = broken
            self.assertTrue(budget_allows("helper"))

    def test_one_malformed_meter_does_not_hide_a_full_one(self) -> None:
        data = meters(percent=95)
        data["usage"]["weekly"] = {"status": "ok", "percent": "n/a"}
        self.usage = answer(data)
        self.assertFalse(budget_allows("agent"))
        data["usage"]["rolling"] = data["usage"]["monthly"] = {"status": "ok", "percent": 1}
        ai_client.forget_cached()
        self.assertTrue(budget_allows("agent"))

    def test_failed_read_is_remembered_for_a_minute(self) -> None:
        self.usage = httpx.TimeoutException("x")
        budget_allows("helper")
        budget_allows("helper")
        self.assertEqual(self.get.call_count, 1)

    def test_usage_is_cached(self) -> None:
        budget_allows("helper")
        budget_allows("agent")
        self.assertEqual(self.get.call_count, 1)


class ModelTrainsTests(FakeNetwork):
    def test_listed_models(self) -> None:
        self.models = answer(
            {
                "data": [
                    {"id": "keeps", "go": {"training": True}},
                    {"id": "private", "go": {"training": False}},
                ]
            }
        )
        self.assertEqual((True, False), (model_trains("keeps"), model_trains("private")))

    def test_unlisted_model_counts_as_training(self) -> None:
        self.assertTrue(model_trains("other"))

    def test_unreadable_list_fails_closed_unless_cached(self) -> None:
        self.models = httpx.TimeoutException("x")
        self.assertTrue(model_trains("glm-5.3-flash"))
        ai_client.forget_cached()
        self.models = answer(MODELS_OK)
        self.assertFalse(model_trains("glm-5.3-flash"))
        self.models = httpx.TimeoutException("x")
        ai_client._cache["models"] = (-1e9, ai_client._cache["models"][1])
        self.assertFalse(model_trains("glm-5.3-flash"))

    def test_list_is_cached(self) -> None:
        model_trains("a")
        model_trains("b")
        self.assertEqual(self.get.call_count, 1)


class SanitizerTests(TestCase):
    def setUp(self) -> None:
        forget_names()
        User.objects.create_user(
            username="r", email="r@example.com", first_name="Rahul", last_name="Sharma"
        )
        User.objects.create_user(
            username="w", email="w@example.com", first_name="Will", last_name="Turner"
        )
        self.minor = User.objects.create_user(
            username="m", email="m@example.com", first_name="Aarav", last_name="Mehta"
        )
        born_years_ago(self.minor, 12)
        Team.objects.create(name="Rahul Rockets")
        create_event("Mehta Memorial Open")
        day = datetime.date(2026, 1, 1)
        Series.objects.create(
            name="Turner Tour",
            start_date=day,
            end_date=day,
            type="MXD",
            category="Club",
            series_roster_max_players=20,
            event_min_players_male=1,
            event_min_players_female=1,
            event_max_players_male=10,
            event_max_players_female=10,
        )
        self.s = Sanitizer()

    def test_each_layer_masks_its_example(self) -> None:
        cases = {
            "rahul SHARMA paid": ("PERSON", "rahul SHARMA"),
            "ask Sharma": ("PERSON", "Sharma"),
            "mail a.b@x.in": ("EMAIL", "a.b@x.in"),
            "upi priya@okbank": ("EMAIL", "priya@okbank"),
            "call +91 98765 43210": ("PHONE", "+91 98765 43210"),
            "aadhaar 123456789012": ("PHONE", "123456789012"),
            "born 2010-05-04": ("DATE", "2010-05-04"),
            "born 04-05-2010": ("DATE", "04-05-2010"),
            "born 4/5/2010": ("DATE", "4/5/2010"),
            "born 22.12.2008": ("DATE", "22.12.2008"),
            "born 22/12/08": ("DATE", "22/12/08"),
            "call +91 (98765) 43210": ("PHONE", "+91 (98765) 43210"),
            "born 4 May 2010": ("DATE", "4 May 2010"),
            "born Sep 4, 2010": ("DATE", "Sep 4, 2010"),
            "PAN ABCDE1234F": ("ID", "ABCDE1234F"),
            "txn pay_Abc123Def456Gh": ("ID", "pay_Abc123Def456Gh"),
            "see https://hub.test/a/b?c=1.": ("LINK", "https://hub.test/a/b?c=1"),
        }
        for text, (kind, original) in cases.items():
            protected = Sanitizer().protect(text)
            self.assertNotIn(original, protected, text)
            self.assertIn(f"\u27e6{kind}_1\u27e7", protected, text)

    def test_only_dates_five_or_more_years_old_are_masked(self) -> None:
        with mock.patch(
            "server.ai.sanitize.timezone.localdate", return_value=datetime.date(2026, 12, 22)
        ):
            for old in (
                "12/03/2008",
                "2008-03-12",
                "12 March 2008",
                "12.03.08",
                "March 12, 2021",
                "12/03/21",
                "12/03/99",
            ):
                protected = Sanitizer().protect(f"on {old}")
                self.assertEqual("on \u27e6DATE_1\u27e7", protected, old)
                self.assertIn("DATE", Sanitizer().leaks(f"on {old}"), old)
            for recent in (
                "12/03/2026",
                "2026-03-12",
                "12 March 2026",
                "12.03.26",
                "March 12th, 2026",
                "12/03/2027",
                "2027-03-12",
                "12 March 2027",
                "12/03/2022",
                "2022-12-22",
                "12/03/22",
            ):
                text = f"on {recent}"
                self.assertEqual(text, Sanitizer().protect(text), recent)
                self.assertEqual([], Sanitizer().leaks(text), recent)

    def test_only_real_recent_dates_skip_the_masks(self) -> None:
        with mock.patch(
            "server.ai.sanitize.timezone.localdate", return_value=datetime.date(2026, 12, 22)
        ):
            for text in ("12-03-2026", "2026-03-12", "12-03-2027", "12-03-2022"):
                self.assertEqual(f"on {text}", Sanitizer().protect(f"on {text}"), text)
                self.assertEqual([], Sanitizer().leaks(f"on {text}"), text)
            for text in (
                "12-34-5678",
                "98-76-5432",
                "22-12-4567",
                "9876-54-32",
                "99-99-2030",
                "12-03-2045",
                "31-02-2026",
            ):
                sanitizer = Sanitizer()
                protected = sanitizer.protect(f"on {text}")
                self.assertNotIn(text, protected, text)
                self.assertTrue(sanitizer.leaks(f"on {text}"), text)
                self.assertEqual(f"on {text}", sanitizer.restore(protected), text)

    def test_ordinal_and_odd_dates(self) -> None:
        with mock.patch(
            "server.ai.sanitize.timezone.localdate", return_value=datetime.date(2026, 12, 22)
        ):
            for text in ("4th May 2010", "1st Sept. 2010"):
                self.assertEqual("on \u27e6DATE_1\u27e7", Sanitizer().protect(f"on {text}"), text)
                self.assertIn("DATE", Sanitizer().leaks(f"on {text}"), text)
            for text in ("12th March 2026", "3rd Feb 2026"):
                self.assertEqual(f"on {text}", Sanitizer().protect(f"on {text}"), text)
                self.assertEqual([], Sanitizer().leaks(f"on {text}"), text)
            odd = (
                "31st Feb 2026",
                "0th Jan 2026",
                "May 2026",
                "12th",
                "Sept. 31, 2026",
                "12th, 2026",
                "1st-2nd May 2026",
                "th 2026",
                "5.5.5",
                "0/0/0000",
                "99th Sept 9999",
            )
            for text in odd:
                Sanitizer().protect(text)
                Sanitizer().leaks(text)

    def test_round_trip_is_exact(self) -> None:
        text = "Rahul Sharma (r@x.in, +91 98765 43210) asked Turner on 4 May 2010 at https://a.b/c, PAN ABCDE1234F"
        protected = self.s.protect(text)
        self.assertNotEqual(text, protected)
        self.assertEqual(text, self.s.restore(protected))

    def test_same_value_same_placeholder_in_order_of_appearance(self) -> None:
        first = self.s.protect("Rahul Sharma then Aarav Mehta then Rahul Sharma")
        self.assertEqual(
            "\u27e6PERSON_1\u27e7 then \u27e6PERSON_2\u27e7 then \u27e6PERSON_1\u27e7", first
        )
        again = Sanitizer()
        self.assertEqual(first, again.protect("Rahul Sharma then Aarav Mehta then Rahul Sharma"))

    def test_unknown_placeholder_is_stripped(self) -> None:
        self.assertEqual("hi  there", self.s.restore("hi \u27e6PERSON_9\u27e7 there"))

    def test_common_words_stay(self) -> None:
        self.assertEqual(
            "Will you come, said \u27e6PERSON_1\u27e7?",
            self.s.protect("Will you come, said Turner?"),
        )

    def test_exempt_phrases_stay_whole(self) -> None:
        text = "Rahul Rockets play at Mehta Memorial Open in the Turner Tour"
        self.assertEqual(text, self.s.protect(text))
        self.assertEqual("\u27e6PERSON_1\u27e7 plays", Sanitizer().protect("Rahul plays"))

    def test_minor_is_masked(self) -> None:
        self.assertNotIn("Aarav", self.s.protect("Aarav Mehta and Aarav"))

    def test_amounts_and_short_numbers_stay(self) -> None:
        text = "Paid \u20b91,200 for #14, pool 3, 2026, kickoff 10:30, score 15-13"
        self.assertEqual(text, self.s.protect(text))

    def test_protect_data_and_restore_data_walk_values_not_keys(self) -> None:
        data = {"Rahul": ["Rahul Sharma", {"n": 3, "who": "Turner"}], "k": None}
        protected = self.s.protect_data(data)
        self.assertEqual(["Rahul", "k"], list(protected))
        self.assertNotIn("Sharma", str(protected))
        self.assertEqual(3, protected["Rahul"][1]["n"])
        self.assertEqual(data, self.s.restore_data(protected))

    def test_hyphenated_and_split_names(self) -> None:
        User.objects.create_user(
            username="a", email="a@example.com", first_name="Anne-Marie", last_name="Dsouza"
        )
        for text in ("Rahul-Sharma", "Rahul - Sharma", "Anne Marie Dsouza", "Anne-Marie", "Marie"):
            protected = self.s.protect(text)
            self.assertEqual([], self.s.leaks(protected), text)
            self.assertNotRegex(protected, r"Rahul|Sharma|Anne|Marie", text)
            self.assertEqual(text, self.s.restore(protected))
        self.assertEqual(["PERSON"], self.s.leaks("Rahul-Sharma"))

    def test_one_word_team_name_does_not_unmask_the_surname(self) -> None:
        Team.objects.create(name="Sharma")
        forget_names()
        self.assertEqual("\u27e6PERSON_1\u27e7", Sanitizer().protect("Sharma"))

    def test_case_variants_round_trip_exactly(self) -> None:
        text = "RAHUL SHARMA and rahul sharma"
        self.assertEqual(text, self.s.restore(self.s.protect(text)))

    def test_user_created_after_the_index_was_built(self) -> None:
        self.s.protect("warm up")
        late = User.objects.create_user(
            username="late", email="l@example.com", first_name="Zubin", last_name="Kapoor"
        )
        self.assertEqual("\u27e6PERSON_1\u27e7", Sanitizer().protect("Zubin Kapoor"))
        User.objects.filter(pk=late.pk).update(first_name="Yusuf", last_name="Nair")  # no post_save
        self.assertEqual("Yusuf Nair", Sanitizer().protect("Yusuf Nair"))
        late.refresh_from_db()
        known = Sanitizer([late])
        self.assertEqual(["PERSON"], known.leaks("Yusuf Nair"))
        self.assertEqual("\u27e6PERSON_1\u27e7", known.protect("Yusuf Nair"))

    def test_typed_placeholders_never_restore_to_a_real_value(self) -> None:
        shown = self.s.restore(self.s.protect("\u27e6PERSON_1\u27e7 and Rahul Sharma"))
        self.assertEqual("[PERSON_1] and Rahul Sharma", shown)
        self.assertEqual("[LINK_1]", self.s.restore(self.s.protect("\u27e6LINK_1\u27e7")))
        model_echo = self.s.protect("Rahul Sharma").replace("PERSON_1", "PERSON_2")
        self.assertEqual("", self.s.restore(model_echo))

    def test_lowercase_single_names_of_five_letters_are_masked(self) -> None:
        self.assertEqual("my friend \u27e6PERSON_1\u27e7", self.s.protect("my friend rahul"))
        self.assertEqual(["PERSON"], self.s.leaks("my friend rahul"))
        self.assertEqual("ask \u27e6PERSON_1\u27e7", Sanitizer().protect("ask sharma"))
        self.assertEqual("so happy today", self.s.protect("so happy today"))
        self.assertEqual("the will", self.s.protect("the will"))
        self.assertEqual("turn", self.s.protect("turn"))
        User.objects.create_user(
            username="h", email="h@example.com", first_name="Happy", last_name="Singh"
        )
        forget_names()
        self.assertEqual("so \u27e6PERSON_1\u27e7 today", Sanitizer().protect("so happy today"))
        self.assertEqual(["PERSON"], Sanitizer().leaks("so happy today"))

    def test_usernames_are_masked_in_any_case(self) -> None:
        User.objects.create_user(username="Night.Owl9", email="n@example.com")
        User.objects.create_user(username="abc", email="abc@example.com")
        User.objects.create_user(username="grace", email="g@example.com")
        forget_names()
        s = Sanitizer()
        protected = s.protect("I am night.owl9, thanks. abc and Grace stay")
        self.assertEqual("I am \u27e6USER_1\u27e7, thanks. abc and Grace stay", protected)
        self.assertEqual("I am night.owl9, thanks. abc and Grace stay", s.restore(protected))
        self.assertEqual(["USER"], s.leaks("I am NIGHT.OWL9"))
        self.assertEqual([], s.leaks(protected))
        self.assertEqual("nightowl9s", s.protect("nightowl9s"))

    def test_a_given_persons_username_is_masked(self) -> None:
        user = User.objects.create_user(username="zed_p77", email="z@example.com")
        forget_names()
        User.objects.filter(pk=user.pk).update(username="late_p88")
        user.refresh_from_db()
        self.assertEqual("hi \u27e6USER_1\u27e7", Sanitizer([user]).protect("hi late_p88"))

    def test_leaks(self) -> None:
        self.assertEqual(["EMAIL", "PERSON"], self.s.leaks("Rahul Sharma a@b.in"))
        self.assertEqual(
            [], self.s.leaks(self.s.protect("Rahul Sharma a@b.in 98765 43210 ABCDE1234F"))
        )


class PrivacyTests(TestCase):
    def test_minor_gate(self) -> None:
        minor = User.objects.create_user(username="minor", email="m@example.com")
        born_years_ago(minor, 15)
        adult = User.objects.create_user(username="adult", email="a@example.com")
        born_years_ago(adult, 30)
        nobody = User.objects.create_user(username="nobody", email="n@example.com")
        parent = User.objects.create_user(username="parent", email="p@example.com")
        Guardianship.objects.create(user=parent, player=minor.player_profile, relation="MO")
        self.assertTrue(involves_minor(minor))
        self.assertFalse(involves_minor(adult))
        self.assertFalse(involves_minor(nobody))
        self.assertTrue(involves_minor(parent))


class LimitTests(TestCase):
    def test_caps(self) -> None:
        user = User.objects.create_user(username="u", email="u@example.com")
        for _ in range(40):
            AISuggestion.objects.create(user=user, kind="ticket_compose", status="ok")
        self.assertFalse(allow(user, "ticket_compose"))
        self.assertTrue(allow(user, "ticket_reply"))
        AISuggestion.objects.update(created_at=timezone.now() - datetime.timedelta(days=1))
        self.assertTrue(allow(user, "ticket_compose"))

    @override_settings(AI_DAILY_LIMIT=1)
    def test_global_cap(self) -> None:
        user = User.objects.create_user(username="u", email="u@example.com")
        AISuggestion.objects.create(kind="ticket_triage", status="ok")
        self.assertFalse(allow(user, "ticket_compose"))


class ApiTests(TestCase):
    def test_enabled_flag(self) -> None:
        user = User.objects.create_user(username="u", email="u@example.com")
        self.client.force_login(user)
        for flag, key in [(True, "key"), (False, "key"), (True, "")]:
            with override_settings(AI_ENABLED=flag, OPENCODE_GO_API_KEY=key):
                self.assertEqual(
                    {"enabled": flag and bool(key)}, self.client.get("/api/ai/enabled").json()
                )
