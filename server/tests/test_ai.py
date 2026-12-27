import datetime
import re
import time
from typing import Any
from unittest import mock

import httpx
from dateutil.relativedelta import relativedelta
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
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
            mock.patch.object(Sanitizer, "protect", side_effect=lambda text, **_: text),
            self.assertRaisesMessage(AIUnavailable, "blocked_pii"),
        ):
            call("write to rahul@example.com")
        self.post.assert_not_called()
        self.assertEqual(list(AISuggestion.objects.values_list("status", flat=True)), ["blocked"])

    @ON
    def test_refused_when_budget_or_training(self) -> None:
        self.usage = answer(meters(percent=60))
        with self.assertRaisesMessage(AIUnavailable, "busy"):
            call()
        self.usage = answer(meters())
        ai_client.forget_cached()
        self.models = answer({"data": [{"id": "glm-5.3-flash", "go": {"training": True}}]})
        with self.assertRaisesMessage(AIUnavailable, "off"):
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

    def test_a_null_training_value_is_unknown(self) -> None:
        self.models = answer({"data": [{"id": "m", "go": {"training": None}}]})
        self.assertTrue(model_trains("m"))
        self.assertFalse(model_trains("m", unknown=False))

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


SPEED_LIMIT = 5


# (text, words that must be masked, words that must stay readable)
CUE_CASES = [
    ("my name is Priya Nandakumar", "Priya Nandakumar", "my name is"),
    ("Hello, I am Meera and I need help", "Meera", "Hello and need help"),
    ("I'm Kavya Iyer Menon Rao.", "Kavya Iyer Menon Rao", ""),
    ("MY NAME IS Zoya Khan", "Zoya Khan", "MY NAME IS"),
    ("his name is Dev Patel, thanks", "Dev Patel", "thanks"),
    ("my son Rohan Gupta played", "Rohan Gupta", "my son played"),
    ("my daughter's name is Tara Bose", "Tara Bose", "my daughter's name is"),
    ("my coach is Imran Sheikh", "Imran Sheikh", "my coach is"),
    ("My name is: Ravi Kumar", "Ravi Kumar", "My name is"),
    ('my name is "Ravi"', "Ravi", "my name is"),
    ("my name is 'Ravi'", "Ravi", "my name is"),
    ("my name is (Ravi)", "Ravi", "my name is"),
    ("I am R. Sharma", "R. Sharma", "I am"),
    ("I am Mary-Anne Iyer", "Mary-Anne Iyer", "I am"),
    ("my name is O\u2019Brien", "O\u2019Brien", "my name is"),
    ("my name is Mr. Verma", "Verma", "my name is Mr"),
    ("My name is Dr. Anita Rao", "Anita Rao", "Dr"),
    ("I am Mrs. Kulkarni", "Kulkarni", "Mrs"),
    ("I am Shri Mohan Lal Gupta Jain", "Mohan Lal Gupta Jain", "Shri"),
    ("myself Ravi Teja", "Ravi Teja", "myself"),
    ("my full name is Anil Kumar Jain", "Anil Kumar Jain", "my full name is"),
    ("my name Ravi", "Ravi", "my name"),
    ("my name is\nRavi Kumar", "Ravi Kumar", "my name is"),
    ("Thanks.\nI am Ravi", "Ravi", "Thanks"),
    ("I am Captain of Pune", "", "I am Captain of Pune"),
    ("I'm Team Manager", "", "I'm Team Manager"),
    ("I am Unable to pay", "", "I am Unable to pay"),
    ("I'm Not able", "", "I'm Not able"),
    ("my son is 15", "", "my son is 15"),
    ("This is Hub's rule", "", "This is Hub's rule"),
    ("this is Dev Patel, thanks", "", "this is Dev Patel, thanks"),
    ("NAME IS Zoya Khan", "", "NAME IS Zoya Khan"),
    ("a format called Swiss", "", "a format called Swiss"),
    ("a player called Ishaan", "", "a player called Ishaan"),
    ("a tournament named Nationals", "", "a tournament named Nationals"),
    ("the team named Vikram Seth", "", "the team named Vikram Seth"),
    ("I am not sure", "", "I am not sure"),
    ("I'm happy to help", "", "I'm happy to help"),
    ("my friend called yesterday", "", "my friend called yesterday"),
    ("my coach is late", "", "my coach is late"),
    ("mera naam ravi kumar hai", "ravi kumar", "mera naam hai"),
    ("Meri beti tara, school jati hai", "tara", "Meri beti school jati hai"),
    ("mere bhai Rohan ko bulao", "Rohan", "mere bhai ko bulao"),
    ("mera beta rohan.", "rohan", "mera beta"),
    ("main Ravi hoon", "Ravi", "main hoon"),
    ("mere bete ka naam Ravi hai", "Ravi", "mere bete ka naam hai"),
    ("mera naam galat hai", "", "mera naam galat hai"),
    ("mera naam badalna hai", "", "mera naam badalna hai"),
    ("mera beta team mein hai", "", "mera beta team mein hai"),
    ("mera beta bimar tha", "", "mera beta bimar tha"),
    ("meri beti khelti hai", "", "meri beti khelti hai"),
    ("मेरा नाम अनिल कुमार है", "अनिल कुमार", "मेरा नाम है"),
    ("मेरा नाम है रवि", "रवि", "मेरा नाम है"),
    ("मेरा नाम: रवि कुमार वर्मा", "रवि कुमार वर्मा", "मेरा नाम"),
    ("मेरे बेटे अनिल, ठीक है", "अनिल", "मेरे बेटे ठीक है"),
    ("मेरी बेटी सीमा वर्मा।", "सीमा वर्मा", "मेरी बेटी"),
    ("मेरे बेटे का नाम राहुल", "राहुल", "मेरे बेटे का नाम"),
    ("मेरी बहन सीमा", "सीमा", "मेरी बहन"),
    ("मेरी पत्नी सीमा वर्मा", "सीमा वर्मा", "मेरी पत्नी"),
    ("मेरे दोस्त रवि", "रवि", "मेरे दोस्त"),
    ("उनका नाम सीमा वर्मा", "सीमा वर्मा", "उनका नाम"),
    ("मेरा भाई अनिल", "अनिल", "मेरा भाई"),
    ("मेरा नाम क्\u200dषमा देवी", "क्\u200dषमा देवी", "मेरा नाम"),
    ("मेरा नाम", "", "मेरा नाम"),
    ("मेरा नाम है", "", "मेरा नाम है"),
    ("मेरे बेटे की उम्र 12 है", "", "मेरे बेटे की उम्र 12 है"),
    ("नाम बदलना", "", "नाम बदलना"),
    ("नाम सुधारें Rohan", "", "नाम सुधारें Rohan"),
    ("भाई साहब रवि जी", "", "भाई साहब रवि जी"),
    ("बेटी सीमा", "", "बेटी सीमा"),
    ("मेरा नाम बदलना है", "", "मेरा नाम बदलना है"),
    ("मेरा बेटा बीमार था", "", "मेरा बेटा बीमार था"),
    ("मेरा नाम ठीक करें", "", "मेरा नाम ठीक करें"),
    ("मेरी बेटी खेलती है", "", "मेरी बेटी खेलती है"),
    ("मेरा नाम जोड़ना है", "", "मेरा नाम जोड़ना है"),
    ("मेरा नाम जो\u095cना है", "", "मेरा नाम है"),
]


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

    def test_dotted_phones_and_spelled_out_birth_dates_are_masked(self) -> None:
        cases = {
            "PHONE": (
                "98765.43210",
                "987.654.3210",
                "+91.98765.43210",
                "+91 98765.43210",
                "987.654-3210",
                "9876.543.210",
            ),
            "DATE": (
                "3rd of March 1995",
                "3 March, 1995",
                "March 3rd, 1995",
                "3-Mar-1995",
            ),
        }
        for kind, originals in cases.items():
            for original in originals:
                protected = Sanitizer().protect(f"it is {original}.")
                self.assertEqual(f"it is \u27e6{kind}_1\u27e7.", protected, original)
                self.assertIn(kind, Sanitizer().leaks(f"it is {original}."), original)

    def test_amounts_scores_times_and_versions_are_not_phones_or_dates(self) -> None:
        with mock.patch(
            "server.ai.sanitize.timezone.localdate", return_value=datetime.date(2026, 12, 22)
        ):
            for text in (
                "\u20b91,25,000",
                "12500.00",
                "\u20b9125000.50",
                "score 15-13, 15-12",
                "at 10:30 or 10.30",
                "version 2.14.3 and 10.15.7",
                "host 192.168.100.200",
                "near 18.52043, 73.85674",
                "3rd of March 2026",
                "3 March, 2026",
                "March 3rd, 2026",
                "3-Mar-2026",
                "12.03.2026",
                "order 4411.22",
                "No.12500.00",
                "Rs.1,25,000.50",
                "v1.987.654",
                "May 12 1500 rupees",
                "March 3 2026",
                "(987) 654 points",
                "022.2345",
                "987654.3210",
                "kickoff 09.00 10.30",
            ):
                self.assertEqual(text, Sanitizer().protect(text), text)
                self.assertEqual([], Sanitizer().leaks(text), text)

    def test_a_seasons_years_are_not_a_phone(self) -> None:
        for text in ("Season 2026-2027", "the 2026\u201327 season", "2025-2026 and 2026-27"):
            self.assertEqual(text, Sanitizer().protect(text), text)
            self.assertEqual([], Sanitizer().leaks(text), text)
        # Eight digits that aren't one year and the next are still a phone
        for text, original in (("call 2026-2028", "2026-2028"), ("call 9876-5432", "9876-5432")):
            self.assertEqual("call \u27e6PHONE_1\u27e7", Sanitizer().protect(text), text)
            self.assertIn("PHONE", Sanitizer().leaks(original), text)

    def test_digits_the_old_phone_pattern_masked_are_still_masked(self) -> None:
        # main's pattern, kept here so a new one can't mask less
        old = re.compile(r"\+?\(?\d(?:[ -]?\)?[ -]?\(?\d){6,}\)?")
        for text in (
            "call 98765 43210",
            "98765 43210 123",
            "1234 567 890 1234",
            "12345 67890 12345",
            "+91 98765 43210",
            "+91 98765.43210",
            "+91-98765-43210 / 98765 43211",
            "+91 (98765) 43210",
            "aadhaar 1234 5678 9012",
            "987 654 3210 99",
            "987 654 3210.5678",
            "flat 12 98765.43210",
            "pin 560001 3-Mar-1995",
            "pin 560001 3 March, 1995",
            "3 March, 1995 123",
            "3rd of March 1995 9876543210",
            "March 3 1995 123",
            "March 10 2000 1234567",
            "98765123.2026)123",
            "2000-2000.98765 -1995",
        ):
            sanitizer = Sanitizer()
            hidden: set[int] = set()
            at = 0
            for piece in re.split("(\u27e6[A-Z]+_\\d+\u27e7)", sanitizer.protect(text)):
                value = sanitizer.restore(piece)
                if piece.startswith("\u27e6"):
                    hidden |= set(range(at, at + len(value)))
                at += len(value)
            for match in old.finditer(text):
                shown = [i for i in range(*match.span()) if text[i].isdigit() and i not in hidden]
                self.assertEqual([], shown, f"{text!r} -> {sanitizer.protect(text)!r}")

    def test_joined_emails_are_masked_and_long_runs_are_quick(self) -> None:
        for text in ("a@x.com+b@y.com", "a@x.com,b@y.com", "write to a.b+c@x.co.in."):
            masked = Sanitizer().protect(text)
            self.assertNotIn("@", masked, text)
        start = time.monotonic()
        for text in ("1" * 50_000, "a." * 25_000, "@." * 25_000):
            Sanitizer().protect(text)
        self.assertLess(time.monotonic() - start, 2)

    def test_phones_after_punctuation_and_a_date_without_a_comma_are_masked(self) -> None:
        for text, kind, original in (
            ("Ph.98765.43210", "PHONE", "98765.43210"),
            ("No.98765.43210", "PHONE", "98765.43210"),
            ("call,98765.43210", "PHONE", "98765.43210"),
            ("at (987) 654.3210 ok", "PHONE", "(987) 654.3210"),
            ("at 022.2345.6789 ok", "PHONE", "022.2345.6789"),
            ("born March 3 1995 ok", "DATE", "March 3 1995"),
            ("12 98765.43210", "PHONE", "12 98765.43210"),
        ):
            protected = Sanitizer().protect(text)
            self.assertEqual(text.replace(original, f"\u27e6{kind}_1\u27e7"), protected, text)
            self.assertIn(kind, Sanitizer().leaks(text), text)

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

    def test_a_user_who_joined_in_another_process_is_masked(self) -> None:
        self.s.protect("warm up")
        with mock.patch("server.ai.sanitize.forget_names"):
            User.objects.create_user(
                username="newbie", email="n2@example.com", first_name="Zubin", last_name="Kapoor"
            )
        self.assertEqual("\u27e6PERSON_1\u27e7", Sanitizer().protect("Zubin Kapoor"))

    def test_one_instance_checks_for_new_users_once(self) -> None:
        s = Sanitizer()
        data = {"a": ["Rahul", "x"] * 20, "b": {"c": "Sharma", "d": "hi"}}
        with CaptureQueriesContext(connection) as queries:
            s.protect_data(data)
            s.leaks("Rahul")
        self.assertLessEqual(sum("MAX(" in q["sql"] for q in queries), 1)

    def test_cue_cases(self) -> None:
        for text, masked, readable in CUE_CASES:
            s = Sanitizer()
            protected = s.protect(text)
            self.assertEqual(text, s.restore(protected), text)
            for word in masked.split():
                self.assertNotRegex(protected, rf"(?<!\w){re.escape(word)}(?!\w)", (text, word))
            for word in readable.split():
                self.assertRegex(protected, rf"(?<!\w){re.escape(word)}(?!\w)", (text, word))
            self.assertEqual(["PERSON"] if masked else [], Sanitizer().leaks(text), text)
            self.assertEqual([], Sanitizer().leaks(protected), text)

    def test_a_cue_span_and_a_member_name_that_overlap_are_masked_as_one(self) -> None:
        User.objects.create_user(
            username="kz", email="kz@example.com", first_name="Kumar", last_name="Zoravar"
        )
        forget_names()
        text = "I am Ravi Teja Anil Kumar Zoravar, hello"
        s = Sanitizer()
        protected = s.protect(text)
        self.assertEqual("I am \u27e6PERSON_1\u27e7, hello", protected)
        self.assertEqual(text, s.restore(protected))

    def test_introducing_phrases_are_quick_on_adversarial_text(self) -> None:
        for text in (
            "I am " * 20_000,
            "my son is " * 10_000,
            "name is Aa " * 9_000,
            "I'm " + " " * 100_000,
            "my name is " + "Abc " * 25_000,
            "this is Abc Def Ghi " * 5_000,
            "नाम " * 25_000,
            "नाम राहुल " * 10_000,
            "मेरा नाम " * 10_000,
            "my name is A. A. " * 10_000,
            "called " + "A" * 100_000,
            " ".join(f"a{i}@b.in Rahul" for i in range(10_000)),
        ):
            start = time.monotonic()
            s = Sanitizer()
            self.assertEqual(text, s.restore(s.protect(text)))
            self.assertLess(time.monotonic() - start, SPEED_LIMIT, text[:20])

    def test_zero_width_characters_do_not_hide_a_name_from_leaks(self) -> None:
        self.assertEqual(["PERSON"], Sanitizer().leaks("Ra\u200bhul"))

    def test_joiners_stay_in_devanagari_and_emoji_and_go_between_latin_letters(self) -> None:
        for text in ("क्\u200dष और क्र\u200cम", "👨\u200d👩\u200d👧"):
            self.assertEqual(text, Sanitizer().protect(text))
        self.assertEqual("⟦PERSON_1⟧", Sanitizer().protect("Ra\u200dhul"))
        self.assertEqual("⟦PERSON_1⟧", Sanitizer().protect("Ra\u200b\u200dhul"))

    def test_a_non_breaking_space_after_a_cue_is_a_space(self) -> None:
        for text in (
            "My name is\u00a0Anil Kapoor",
            "My name is&nbsp;Anil Kapoor",
            "I&nbsp;am Anil",
        ):
            for markup in (False, True):
                s = Sanitizer()
                protected = s.protect(text, markup=markup)
                self.assertNotIn("Anil", protected, (text, markup))
                self.assertEqual([], s.leaks(protected, markup=markup), (text, markup))

    def test_zero_width_characters_do_not_hide_a_name(self) -> None:
        for mark in "\u200b\u200c\u200d\u2060\ufeff\u00ad":
            for text in (f"Ra{mark}hul Sharma", f"Rahul{mark} Sharma", f"Rahul Sha{mark}rma"):
                s = Sanitizer()
                protected = s.protect(text)
                self.assertNotRegex(protected, r"Ra.?hul|Sha.?rma", repr(text))
                self.assertEqual([], s.leaks(protected), repr(text))

    def test_add_masks_more_people_and_issued_lists_placeholders(self) -> None:
        s = Sanitizer()
        self.assertEqual({}, s.issued)
        self.assertEqual("Zed Quill", s.protect("Zed Quill"))
        s.add([User(username="zq", first_name="Zed", last_name="Quill"), None])
        protected = s.protect("Zed Quill wrote to a@b.in")
        self.assertEqual("\u27e6PERSON_1\u27e7 wrote to \u27e6EMAIL_1\u27e7", protected)
        self.assertEqual(
            {"\u27e6PERSON_1\u27e7": "Zed Quill", "\u27e6EMAIL_1\u27e7": "a@b.in"}, s.issued
        )
        s.issued["x"] = "y"
        self.assertNotIn("x", s.issued)

    def test_phone_and_date_patterns_are_quick_on_adversarial_text(self) -> None:
        for text in (
            "1." * 50_000,
            "12 " * 33_000,
            "12-" * 33_000,
            "1/" * 50_000,
            "12.34 " * 16_000,
            "12 March " * 11_000,
            "March 12 " * 11_000,
            "3rd of March " * 8_000,
            "12-Mar-" * 14_000,
            "98765.43210 " * 8_000,
            "(1) " * 25_000,
            "1 2/3-4.5 " * 10_000,
        ):
            start = time.monotonic()
            Sanitizer().protect(text)
            Sanitizer().leaks(text)
            self.assertLess(time.monotonic() - start, 2, text[:20])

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
        self.assertEqual(["USER"], s.leaks("login NIGHT.OWL9"))
        self.assertEqual([], s.leaks(protected))
        self.assertEqual("nightowl9s", s.protect("nightowl9s"))

    def test_a_username_that_is_a_first_name_hides_no_surname(self) -> None:
        User.objects.create(username="zubin", first_name="Zubin", last_name="Mehta")
        self.assertNotIn("Mehta", Sanitizer().protect("Zubin Mehta paid"))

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
        self.assertTrue(allow(user, "announcement_check"))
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
