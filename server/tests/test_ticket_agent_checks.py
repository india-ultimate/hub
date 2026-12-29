import time

from django.test import SimpleTestCase
from pydantic import ValidationError

from server.ticket.agent.checks import MAX_WORDS, Answer, Sentence, check_answer
from server.ticket.agent.guide import GuideSection, guide_sections
from server.ticket.agent.tools import Kind, Lookup

OPERATIONS = "operations@indiaultimate.org"


def lookup(text: str, kind: Kind = "general", ok: bool = True) -> Lookup:
    return Lookup("t1", "Label", kind, "", text, ok)


def check(
    public: str = "",
    source: str = "",
    private: str = "",
    personal: str = "",
    placeholders: set[str] | None = None,
) -> list[str]:
    """One sentence per part: public cites the general source "g", private the personal "p"."""
    answer = Answer(
        public=[Sentence(text=public, sources=["g"])] if public else [],
        private=[Sentence(text=private, sources=["p"])] if private else [],
    )
    sources: dict[str, Lookup | GuideSection] = {
        "g": lookup(source),
        "p": lookup(personal, "personal"),
    }
    return check_answer(answer, sources, placeholders or set())


class CheckAnswerTests(SimpleTestCase):
    def assert_problem(self, problems: list[str], *words: str) -> None:
        self.assertEqual(len(problems), 1, problems)
        for word in words:
            self.assertIn(word, problems[0])

    def test_good_answer_passes(self) -> None:
        guide = GuideSection("fees", "Fees", "/dashboard", "The fee is ₹750 for a season.")
        answer = Answer(
            public=[Sentence(text="The fee is ₹750.", sources=["fees"])],
            private=[Sentence(text="You have not paid yet.", sources=["t1"])],
        )
        sources: dict[str, Lookup | GuideSection] = {
            "fees": guide,
            "t1": lookup("unpaid", "personal"),
        }
        self.assertEqual(check_answer(answer, sources, set()), [])

    def test_extra_fields_are_refused(self) -> None:
        with self.assertRaises(ValidationError):
            Answer.model_validate({"public": [], "private": [], "note": "x"})
        with self.assertRaises(ValidationError):
            Sentence.model_validate({"text": "a", "sources": [], "url": "x"})

    def test_unknown_source_fails(self) -> None:
        answer = Answer(public=[Sentence(text="Pay on Hub.", sources=["t9"])], private=[])
        self.assert_problem(check_answer(answer, {}, set()), "Public sentence 1", "t9")

    def test_failed_lookup_is_an_unknown_source(self) -> None:
        answer = Answer(public=[Sentence(text="Pay on Hub.", sources=["t1"])], private=[])
        failed = lookup("The lookup failed.", ok=False)
        self.assert_problem(check_answer(answer, {"t1": failed}, set()), "t1", "unknown")

    def test_sentence_without_a_source_fails(self) -> None:
        answer = Answer(public=[], private=[Sentence(text="Pay on Hub.", sources=[])])
        self.assert_problem(check_answer(answer, {}, set()), "Private sentence 1", "no source")

    def test_number_must_come_from_source(self) -> None:
        self.assertEqual(check("It costs ₹750.", "Fee: ₹ 750"), [])
        self.assert_problem(check("It costs ₹950.", "Fee: ₹ 750"), "Public sentence 1", "950")

    def test_number_matches_whole_tokens_only(self) -> None:
        self.assert_problem(check("Wait 50 days.", "750 and 2050"), "50")

    def test_rupee_amounts_are_equal_however_written(self) -> None:
        for written in ("₹1,500", "Rs 1500", "Rs. 1500.00", "INR 1500", "1500 rupees"):
            with self.subTest(written):
                self.assertEqual(check(f"Pay {written} now.", "amount ₹1,500.00"), [])

    def test_numbers_as_words_and_list_markers_are_not_checked(self) -> None:
        self.assertEqual(check("1. Ask two admins to sign."), [])
        self.assert_problem(check("1. Ask 3 admins."), "number 3")

    def test_digits_in_a_placeholder_are_not_numbers(self) -> None:
        self.assertEqual(check(private="Ask ⟦PERSON_1⟧ to sign.", placeholders={"⟦PERSON_1⟧"}), [])
        self.assert_problem(check("Wait 1 day.", "Ask ⟦PERSON_1⟧ to sign."), "number 1")

    def test_dates_match_in_any_form(self) -> None:
        sources = ("12 March 2026", "2026-03-12 at 10:00", "12/03/2026", "12th of March, 2026")
        for written in ("12 March", "March 12th", "12th Mar 2026", "2026-03-12"):
            for source in sources:
                with self.subTest(written=written, source=source):
                    self.assertEqual(check(f"It closes on {written}.", source), [])
        self.assertEqual(check("It closes on 12th of March.", "March 12"), [])

    def test_wrong_or_unreadable_date_fails(self) -> None:
        cases = (
            ("13 March", "12 March"),
            ("12 April", "2026-03-12"),
            ("12 March 2025", "2026-03-12"),
            ("12 March", "12 players in March"),
            ("31 February", "31 February"),
            ("12/03/26", "12/03/26"),
        )
        for written, source in cases:
            with self.subTest(written=written, source=source):
                self.assert_problem(check(f"It closes on {written}.", source), "date")

    def test_link_fails(self) -> None:
        for link in (
            "https://example.com",
            "www.example",
            "⟦LINK_1⟧",
            "example.com/x",
            "example.in",
            "[here](/dashboard)",
            "someone@example.com",
        ):
            with self.subTest(link):
                problems = check(private=f"See {link}", placeholders={"⟦LINK_1⟧"})
                self.assert_problem(problems, "Private sentence 1", "link")

    def test_operations_address_needs_a_guide_section_with_it(self) -> None:
        answer = Answer(public=[Sentence(text=f"Email {OPERATIONS}.", sources=["s"])], private=[])
        with_it = GuideSection("s", "Help", "/help", f"Write to {OPERATIONS}.")
        without = GuideSection("s", "Help", "/help", "Write to us.")
        self.assertEqual(check_answer(answer, {"s": with_it}, set()), [])
        self.assert_problem(check_answer(answer, {"s": without}, set()), "link")
        self.assert_problem(check_answer(answer, {"s": lookup(OPERATIONS)}, set()), "link")

    def test_public_sentence_with_personal_source_fails(self) -> None:
        answer = Answer(public=[Sentence(text="You paid.", sources=["t1"])], private=[])
        problems = check_answer(answer, {"t1": lookup("paid", "personal")}, set())
        self.assert_problem(problems, "Public sentence 1", "personal")

    def test_placeholder_in_public_fails(self) -> None:
        for text in ("Ask ⟦PERSON_1⟧.", "Ask ⟦someone.", "Ask them⟧."):
            with self.subTest(text):
                problems = check(text, placeholders={"⟦PERSON_1⟧"})
                self.assert_problem(problems, "Public sentence 1", "placeholder")

    def test_private_placeholder_from_personal_source_passes(self) -> None:
        problems = check(
            private="⟦PERSON_1⟧ has to sign.",
            personal="signer: ⟦PERSON_1⟧",
            placeholders={"⟦PERSON_1⟧"},
        )
        self.assertEqual(problems, [])

    def test_private_placeholder_from_old_ticket_fails(self) -> None:
        for text in ("Ask ⟦PERSON_2⟧.", "Ask ⟦PERSON.", "Ask ⟦PERSON_1⟧⟧."):
            with self.subTest(text):
                problems = check(private=text, placeholders={"⟦PERSON_1⟧"})
                self.assert_problem(problems, "Private sentence 1", "placeholder")

    def test_word_limit(self) -> None:
        half, more = "word " * (MAX_WORDS // 2), "word " * (MAX_WORDS // 2 + 1)
        self.assertEqual(check(half, private=half), [])
        self.assert_problem(check(half, private=more), f"{MAX_WORDS} words")

    def test_the_merge_steps_fit_with_a_private_line(self) -> None:
        """Hub ticket #462: the asker merges the accounts themselves from the guide's steps."""
        merge = guide_sections()["account-merge"]
        steps = [s for s in merge.text.splitlines() if s[:1].isdigit()]
        answer = Answer(
            public=[
                Sentence(text="If you have two accounts, merge them:", sources=["account-merge"]),
                *(Sentence(text=step, sources=["account-merge"]) for step in steps),
                Sentence(
                    text="A merge moves memberships, registrations, payments and teams to the "
                    "account you keep, and it cannot be undone.",
                    sources=["account-merge"],
                ),
                Sentence(
                    text="If both accounts are registered for the same event, only one "
                    "registration is kept.",
                    sources=["account-merge"],
                ),
            ],
            private=[
                Sentence(
                    text="Sign in to the account you want to keep, then enter the other "
                    "account's email in step 3.",
                    sources=["account-merge"],
                )
            ],
        )
        self.assertEqual([], check_answer(answer, {"account-merge": merge}, set()))

    def test_a_button_that_asks_the_team_fails(self) -> None:
        """Each opens another ticket or request, though the asker is on their ticket already."""
        for text in (
            'After rostering ends, press "Request a late change".',
            "Press Request late entry on the tournament page.",
            'Press "Request help" and then "Ask our team".',
            'If the tournament is full, use "Ask organisers".',
        ):
            with self.subTest(text):
                self.assert_problem(check(text, text), "Public sentence 1", "asks the team")
                self.assert_problem(check(private=text, personal=text), "Private sentence 1")

    def test_a_non_breaking_space_hides_no_button_or_ticket(self) -> None:
        for text, problem in (
            ('Press "Request\u00a0help".', "asks the team"),
            ("Please raise\u00a0a ticket for that.", "raise a ticket"),
        ):
            with self.subTest(text):
                self.assert_problem(check(text, text), problem)

    def test_buttons_that_change_hub_pass(self) -> None:
        text = 'Press "Request a discounted subscription", then "+ Add people".'
        self.assertEqual([], check(text, text))

    def test_empty_answer_is_abstain(self) -> None:
        self.assert_problem(check(), "empty")
        self.assert_problem(check("   "), "empty")

    def test_problems_come_in_order_and_quote_no_source(self) -> None:
        answer = Answer(
            public=[Sentence(text="⟦PERSON_1⟧ paid 9 at www.x", sources=["p", "t9"])],
            private=[],
        )
        problems = check_answer(answer, {"p": lookup("secretword", "personal")}, set())
        self.assertEqual(
            [
                next(
                    word
                    for word in ("unknown", "number", "link", "personal", "placeholder")
                    if word in problem
                )
                for problem in problems
            ],
            ["unknown", "number", "link", "personal", "placeholder"],
        )
        self.assertNotIn("secretword", " ".join(problems))

    def test_money_must_match_money(self) -> None:
        self.assert_problem(check("The fee is ₹500.", "Max 500 players"), "500")
        self.assert_problem(check("The fee is ₹4.", "It takes 4 days"), "number 4")
        for written in ("500 INR", "Rs: 500", "500 रुपये", "₹ ५००"):
            with self.subTest(written):
                self.assert_problem(check(f"Fee {written}.", "Max 500 players"), "500")
        self.assertEqual(check("The fee is 500 rupees.", '{"amount": "₹500"}'), [])
        self.assertEqual(check("Max 500 players.", '{"amount": "₹500"}'), [])
        for amount in ("₹12,500", "₹1,25,000"):
            self.assertEqual(check(f"The fee is {amount}.", f'{{"amount": "{amount}"}}'), [])

    def test_magnitude_words_must_match(self) -> None:
        for written in ("5k", "5 lakh", "5 lakhs", "5 lac", "5 crore", "5 cr", "5 लाख"):
            with self.subTest(written):
                self.assert_problem(check(f"Prize {written}.", "Prize 5"), "5")
                self.assertEqual(check(f"Prize {written}.", f"Prize {written}"), [])
        self.assert_problem(check("Prize 5 crore.", "Prize 5 lakh"), "5")
        self.assert_problem(check("Prize ₹5.", "Prize ₹5 lakh"), "5")
        self.assert_problem(check("Prize ₹5 lakh.", "Prize ₹5"), "5")
        self.assertEqual(check("Run 5 km.", "5 km"), [])

    def test_long_answer_is_refused_at_once(self) -> None:
        started = time.monotonic()
        problems = check("1 " * 600, private="₹ " * 30000)
        self.assert_problem(problems, "2,000 characters")
        self.assertLess(time.monotonic() - started, 0.5)

    def test_long_source_is_read_quickly(self) -> None:
        for unit in ("1 ", "1,", "1.", "Rs ", "1 May ", "a.", '"a_'):
            with self.subTest(unit):
                source = (unit * 12000)[:12000]
                started = time.monotonic()
                check("Wait 1 day.", source, private="Wait 1 day.", personal=source)
                self.assertLess(time.monotonic() - started, 0.5)

    def test_hidden_and_control_characters_fail(self) -> None:
        for hidden in ("\u200b", "\u202e", "\x00", "\r", "\u00ad", "a\u200d"):
            with self.subTest(repr(hidden)):
                self.assert_problem(check(f"Pay on{hidden} Hub."), "hidden or control")
        for fine in ("Pay\ton\nHub.", "क्\u200dष और क्\u200cष"):
            with self.subTest(repr(fine)):
                self.assertEqual(check(fine), [])

    def test_text_is_normalised_before_checking_and_left_as_it_was(self) -> None:
        self.assertEqual(check("१२ दिन रुकें।", "12 days"), [])
        self.assertEqual(check("Wait 12 days.", "१२ days"), [])
        self.assert_problem(check("See \uff57\uff57\uff57\uff0ex"), "link")
        self.assert_problem(check("Open ftp://files"), "link")
        answer = Answer(
            public=[Sentence(text="Wait \uff11\uff12 days.", sources=["g"])], private=[]
        )
        self.assertEqual(check_answer(answer, {"g": lookup("12 days")}, set()), [])
        self.assertEqual(answer.public[0].text, "Wait \uff11\uff12 days.")

    def test_badly_grouped_numbers_fail(self) -> None:
        for written in ("₹75 000", "₹75\u202f000", "7,5,0", "₹15,00", "₹75, 000"):
            with self.subTest(written):
                self.assertTrue(check(f"Pay {written}.", "₹75 ₹000 ₹75000 750 ₹1500"))
        for written in ("₹1,50,000", "₹150,000", "₹1,50,000.00"):
            with self.subTest(written):
                self.assertEqual(check(f"Pay {written}.", "₹150000"), [])

    def test_date_ranges_need_both_ends(self) -> None:
        both = "2026-03-12 and 2026-03-14"
        for written in (
            "12 to 14 March 2026",
            "12-14 March 2026",
            "12\u201314 March",
            "March 12-14",
        ):
            with self.subTest(written):
                self.assertEqual(check(f"Play is {written}.", both), [])
                self.assertEqual(check("Play is 12 and then 14 March.", f"{written} 12"), [])
                self.assert_problem(check(f"Play is {written}.", "2026-03-14, team 12"), "date")
                self.assert_problem(check(f"Play is {written}.", "2026-03-12, team 14"), "date")

    def test_month_and_year_alone(self) -> None:
        source = "2026-05-09"
        self.assertEqual(check("It is in May 2026.", source), [])
        self.assertEqual(check("It is the 2026 season.", source), [])
        self.assert_problem(check("It is in June 2026.", source), "date")
        self.assert_problem(check("It is in May 2025.", source), "date")
        self.assert_problem(check("It is the 2025 season.", source), "2025")
        self.assert_problem(check("It is on 9 May.", "May 2026"), "date")
        self.assert_problem(check("The fee is ₹2026.", source), "2026")

    def test_a_year_needs_a_source_with_that_year(self) -> None:
        self.assert_problem(check("It was 12 March 2025.", "12 March"), "date")

    def test_times_match_times_only(self) -> None:
        for source in ("2026-03-12 at 09:00", "starts 09:00:00", "2026-03-12T09:00:00"):
            for written in ("9 am", "9:00", "09:00", "9:00 AM", "9 a.m.", "9.00 am"):
                with self.subTest(written=written, source=source):
                    self.assertEqual(check(f"Play starts at {written} sharp.", source), [])
        self.assert_problem(check("Play starts at 9 am.", "21:00"), "time")
        self.assert_problem(check("Play starts at 9 pm.", "09:00"), "time")
        self.assert_problem(check("Play starts at 9:00.", "9 players, field 00"), "time")
        self.assert_problem(check("Bring 9 discs.", "09:00"), "number 9")
        self.assert_problem(check("Play starts at 13 pm.", "13:00"), "time")
        self.assertEqual(check("It ends at 12 am.", "00:00"), [])

    def test_score_needs_a_match_with_both_numbers(self) -> None:
        source = (
            '[{"match_id": 1, "score_team_1": 15, "score_team_2": 13}, '
            '{"match_id": 2, "score_team_1": 11, "score_team_2": 9}]'
        )
        for written in ("15-13", "13-15", "15 \u2013 13", "9-11"):
            with self.subTest(written):
                self.assertEqual(check(f"It ended {written}.", source), [])
        for written in ("15-11", "13 - 9", "1-2"):
            with self.subTest(written):
                self.assert_problem(check(f"It ended {written}.", source), "score")
        self.assert_problem(check("It ended 15-13.", "15 players, 13 teams"), "score")

    def test_guide_addresses_and_domains_are_allowed(self) -> None:
        guide = GuideSection(
            "s",
            "Help",
            "/help",
            f"Email {OPERATIONS} or operations+hub@indiaultimate.org. See rules.wfdf.sport.",
        )

        def cited(text: str) -> list[str]:
            answer = Answer(public=[Sentence(text=text, sources=["s"])], private=[])
            return check_answer(
                answer, {"s": guide}, set(), lambda t, _: ["EMAIL"] if "@" in t else []
            )

        self.assertEqual(cited("Email operations+hub@indiaultimate.org."), [])
        self.assertEqual(cited("It was on rules.wfdf.sport."), [])
        self.assertEqual(cited("Upload certificate.pdf, not photo.jpg."), [])
        for text in ("rules.wfdf.sport/x", "evil.rules.wfdf.sport", "a@indiaultimate.org"):
            with self.subTest(text):
                self.assertTrue(any("link" in problem for problem in cited(f"See {text}")))
        self.assert_problem(check("See rules.wfdf.sport"), "link")

    def test_leaks_are_asked_about_public_sentences_only(self) -> None:
        asked: list[str] = []

        def leaks(text: str, keys: list[str]) -> list[str]:
            asked.append(text)
            return ["PERSON"] if "Asha" in text else []

        answer = Answer(
            public=[Sentence(text="\uff21sha can play.", sources=["g"])],
            private=[Sentence(text="Asha can play.", sources=["g"])],
        )
        problems = check_answer(answer, {"g": lookup("")}, set(), leaks)
        self.assert_problem(problems, "Public sentence 1", "name or personal detail")
        self.assertEqual(asked, ["Asha can play."])

    def test_many_sentences_read_each_source_once(self) -> None:
        source = " ".join(str(i) for i in range(3000))[:12000]
        answer = Answer(public=[Sentence(text="1", sources=["g"])] * 500, private=[])
        started = time.monotonic()
        check_answer(answer, {"g": lookup(source)}, set())
        self.assertLess(time.monotonic() - started, 1)

    def test_a_range_in_prose_supports_the_same_range(self) -> None:
        for written in ("3-5", "3 \u2013 5"):
            with self.subTest(written):
                self.assertEqual(check(f"Wait {written} days.", "It takes 3-5 working days"), [])
        self.assert_problem(check("Wait 5-3 days.", "It takes 3-5 working days"), "range")
        self.assert_problem(check("Wait 3-6 days.", "It takes 3-5 working days"), "range")
        self.assert_problem(check("Wait 3-5 days.", "3 forms, 5 days"), "range")
        self.assert_problem(check("Wait 3 days.", "It takes 3-5 working days"), "number 3")

    def test_hindi_month_names_are_months(self) -> None:
        self.assertEqual(check("१२ मार्च तक भरें।", "12 March"), [])
        self.assert_problem(check("२० मार्च तक भरें।", "12 March, 20 players"), "date")
        self.assert_problem(check("१२मार्च तक।", "13 March"), "date")
        months = [
            "जनवरी",
            "फरवरी",
            "फ़रवरी",
            "मार्च",
            "अप्रैल",
            "अप्रेल",
            "एप्रिल",
            "मई",
            "जून",
            "जुलाई",
            "अगस्त",
            "सितंबर",
            "सितम्बर",
            "अक्तूबर",
            "अक्टूबर",
            "नवंबर",
            "नवम्बर",
            "दिसंबर",
            "दिसम्बर",
        ]
        english = "Jan Feb Feb Mar Apr Apr Apr May Jun Jul Aug Sep Sep Oct Oct Nov Nov Dec Dec"
        for hindi, month in zip(months, english.split(), strict=True):
            with self.subTest(hindi):
                self.assertEqual(check(f"5 {hindi} को।", f"5 {month}"), [])
                self.assert_problem(check(f"5 {hindi} को।", "5 players"), "date")
        self.assertEqual(check("12 से 14 मार्च।", "12 March, 14 March"), [])

    def test_a_currency_mark_carries_across_a_range(self) -> None:
        for written in (
            "Rs 500 to 700",
            "₹500 - 700",
            "₹500-700",
            "500-700 rupees",
            "₹500 से 700",
        ):
            with self.subTest(written):
                self.assertEqual(check(f"Pay {written}.", "₹500 or ₹700"), [])
                self.assert_problem(check(f"Pay {written}.", "₹500, 700 players"), "700")
                self.assert_problem(check(f"Pay {written}.", "₹700, 500 players"), "500")
        self.assert_problem(check("Prize ₹5-10 lakh.", "₹5 and ₹10 lakh"), "5 lakh")

    def test_time_ranges_are_times(self) -> None:
        for written in ("9 to 10 am", "9-10 am", "9\u201310 a.m.", "09:00-10:00"):
            with self.subTest(written):
                self.assertEqual(check(f"Come {written}.", "09:00 and 10:00"), [])
                self.assert_problem(check(f"Come {written}.", "09:00 and 21:00"), "time")
                self.assert_problem(check(f"Come {written}.", "21:00 and 10:00"), "time")
        self.assertEqual(check("Come 11-1 pm.", "11:00 and 13:00"), [])

    def test_long_runs_stay_quick_for_ranges(self) -> None:
        for unit in ("1,", "1 to ", "₹1-", "1-"):
            with self.subTest(unit):
                started = time.monotonic()
                check("Wait 1 day.", (unit * 12000)[:12000])
                self.assertLess(time.monotonic() - started, 0.5)
