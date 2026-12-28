import datetime
import json
from typing import Any, cast
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.db import connection
from django.test import Client, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from server.committee.models import Committee, Role
from server.core.models import User
from server.task.manager import TaskManager
from server.task.models import Task
from server.tests.utils import sent_emails
from server.ticket.models import Ticket, TicketMessage, TicketQuestion
from server.ticket.search import search_words
from server.utils import today


def make_user(username: str, is_staff: bool = False) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", is_staff=is_staff
    )


class TicketTestCase(TestCase):
    def setUp(self) -> None:
        self.creator = make_user("creator")
        self.outsider = make_user("outsider")
        self.staff = make_user("staff", is_staff=True)
        self.ticket = Ticket.objects.create(
            title="My address", description="Sensitive", created_by=self.creator
        )

    def as_user(self, user: User) -> Client:
        client = Client()
        client.force_login(user)
        return client

    def sent(self) -> list[mail.EmailMessage]:
        return sent_emails()

    def post_message(self, user: User) -> None:
        response = self.as_user(user).post(
            f"/api/ticket/{self.ticket.id}/message",
            data={"message_details": json.dumps({"message": "Still broken"})},
        )
        self.assertEqual(201, response.status_code, response.content)

    def put(self, user: User, data: dict[str, Any]) -> Any:
        return self.as_user(user).put(
            f"/api/ticket/{self.ticket.id}", data=json.dumps(data), content_type="application/json"
        )

    def listed_ids(self, user: User, query: str = "") -> list[int]:
        response = self.as_user(user).get(f"/api/ticket/{query}")
        self.assertEqual(200, response.status_code)
        return [ticket["id"] for ticket in response.json()["items"]]


class TestCreateValidation(TicketTestCase):
    def create(self, **fields: Any) -> Any:
        data = {"title": "Help", "description": "Please", **fields}
        return self.as_user(self.outsider).post(
            "/api/ticket/", data=json.dumps(data), content_type="application/json"
        )

    def test_a_title_over_the_limit_is_refused(self) -> None:
        response = self.create(title="x" * 201)

        self.assertEqual(400, response.status_code)
        self.assertEqual("The title can be at most 200 characters", response.json()["message"])
        self.assertEqual(1, Ticket.objects.count())

    def test_a_title_at_the_limit_is_kept(self) -> None:
        self.assertEqual(201, self.create(title="x" * 200).status_code)

    def test_an_unknown_priority_is_refused(self) -> None:
        response = self.create(priority="SOON")

        self.assertEqual(400, response.status_code)
        self.assertEqual(
            "The priority must be one of LOW, MED, HIG, URG", response.json()["message"]
        )
        self.assertEqual(1, Ticket.objects.count())

    def test_each_known_priority_is_kept(self) -> None:
        for priority in ("LOW", "MED", "HIG", "URG"):
            with self.subTest(priority=priority):
                self.assertEqual(201, self.create(priority=priority).status_code)


class TestPrivateTickets(TicketTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ticket.is_private = True
        self.ticket.save()

    def test_create_private_ticket(self) -> None:
        response = self.as_user(self.outsider).post(
            "/api/ticket/",
            data=json.dumps({"title": "Mine", "description": "Private", "is_private": True}),
            content_type="application/json",
        )
        self.assertEqual(201, response.status_code)
        self.assertTrue(response.json()["is_private"])
        self.assertTrue(Ticket.objects.get(id=response.json()["id"]).is_private)

    def test_tickets_are_public_by_default(self) -> None:
        response = self.as_user(self.outsider).post(
            "/api/ticket/",
            data=json.dumps({"title": "Mine", "description": "Public"}),
            content_type="application/json",
        )
        self.assertFalse(response.json()["is_private"])

    def test_list_hides_private_ticket_from_others(self) -> None:
        self.assertNotIn(self.ticket.id, self.listed_ids(self.outsider))

    def test_list_shows_private_ticket_to_creator_and_staff(self) -> None:
        self.assertIn(self.ticket.id, self.listed_ids(self.creator))
        self.assertIn(self.ticket.id, self.listed_ids(self.staff))

    def test_detail_is_not_found_for_others(self) -> None:
        response = self.as_user(self.outsider).get(f"/api/ticket/{self.ticket.id}")
        self.assertEqual(404, response.status_code)

    def test_detail_is_visible_to_creator_and_staff(self) -> None:
        for user in (self.creator, self.staff):
            response = self.as_user(user).get(f"/api/ticket/{self.ticket.id}")
            self.assertEqual(200, response.status_code)
            self.assertTrue(response.json()["is_private"])

    def test_others_cannot_reply(self) -> None:
        response = self.as_user(self.outsider).post(
            f"/api/ticket/{self.ticket.id}/message",
            data={"message_details": json.dumps({"message": "Snooping"})},
        )
        self.assertEqual(404, response.status_code)
        self.assertFalse(TicketMessage.objects.filter(ticket=self.ticket).exists())

    def test_others_cannot_update(self) -> None:
        response = self.put(self.outsider, {"is_private": False})
        self.assertEqual(404, response.status_code)
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.is_private)

    def test_creator_can_make_it_public_again(self) -> None:
        response = self.put(self.creator, {"is_private": False})
        self.assertEqual(200, response.status_code)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_private)

    def test_staff_can_change_privacy(self) -> None:
        self.assertEqual(200, self.put(self.staff, {"is_private": False}).status_code)
        self.ticket.refresh_from_db()
        self.assertFalse(self.ticket.is_private)
        self.assertEqual(200, self.put(self.staff, {"is_private": True}).status_code)
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.is_private)

    def test_leaving_privacy_out_of_an_update_keeps_it(self) -> None:
        self.assertEqual(200, self.put(self.creator, {"status": "RES"}).status_code)
        self.ticket.refresh_from_db()
        self.assertTrue(self.ticket.is_private)

    def test_reply_is_not_emailed_to_someone_who_replied_while_it_was_public(self) -> None:
        # The outsider replied back when the ticket was public; staff too.
        TicketMessage.objects.create(ticket=self.ticket, sender=self.outsider, message="Me too")
        TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="On it")

        response = self.as_user(self.creator).post(
            f"/api/ticket/{self.ticket.id}/message",
            data={"message_details": json.dumps({"message": "My new address is ..."})},
        )

        self.assertEqual(201, response.status_code)
        recipients = {address for email in self.sent() for address in email.to}
        self.assertIn(self.staff.email, recipients)
        self.assertNotIn(self.outsider.email, recipients)

    def test_reply_is_not_emailed_to_an_assignee_who_cannot_open_it(self) -> None:
        # The API lets staff assign anyone, but only staff can open a private ticket.
        self.ticket.assignees.add(self.outsider)

        self.as_user(self.creator).post(
            f"/api/ticket/{self.ticket.id}/message",
            data={"message_details": json.dumps({"message": "My new address is ..."})},
        )

        recipients = {address for email in self.sent() for address in email.to}
        self.assertNotIn(self.outsider.email, recipients)


UPVOTED = "You get this because you upvoted this ticket. Remove your upvote to stop these emails."


class TestFollowerEmails(TicketTestCase):
    def emails_to(self, user: User) -> list[mail.EmailMessage]:
        return [email for email in self.sent() if user.email in email.to]

    def test_an_upvoter_gets_each_new_message(self) -> None:
        self.ticket.upvoters.add(self.outsider)

        self.post_message(self.staff)

        [email] = self.emails_to(self.outsider)
        self.assertIsInstance(email, EmailMultiAlternatives)
        self.assertEqual([self.outsider.email], email.to)
        self.assertIn(UPVOTED, email.body)
        self.assertIn(UPVOTED, str(cast(EmailMultiAlternatives, email).alternatives[0][0]))

    def test_each_recipient_gets_their_own_email(self) -> None:
        voter = make_user("voter")
        self.ticket.upvoters.add(voter)
        TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="On it")

        self.post_message(self.outsider)

        emails = self.sent()
        self.assertEqual(3, len(emails))
        self.assertEqual(
            {self.creator.email, voter.email, self.staff.email},
            {address for email in emails for address in email.to},
        )
        for email in emails:
            self.assertEqual(1, len(email.to))
            self.assertEqual([], email.cc + email.bcc)

    def test_the_footer_says_why_each_person_gets_it(self) -> None:
        TicketMessage.objects.create(ticket=self.ticket, sender=self.staff, message="On it")

        self.post_message(self.outsider)

        [to_creator] = self.emails_to(self.creator)
        [to_staff] = self.emails_to(self.staff)
        self.assertIn("You get this because you raised this ticket.", to_creator.body)
        self.assertIn("You get this because you replied on this ticket.", to_staff.body)

    def test_an_upvoter_who_replied_gets_one_email_saying_replied(self) -> None:
        self.ticket.upvoters.add(self.outsider)
        TicketMessage.objects.create(ticket=self.ticket, sender=self.outsider, message="Me too")

        self.post_message(self.staff)

        [email] = self.emails_to(self.outsider)
        self.assertIn("You get this because you replied on this ticket.", email.body)
        self.assertNotIn(UPVOTED, email.body)

    def test_removing_the_upvote_stops_the_emails(self) -> None:
        self.ticket.upvoters.add(self.outsider)
        self.as_user(self.outsider).delete(f"/api/ticket/{self.ticket.id}/upvote")

        self.post_message(self.staff)

        self.assertEqual([], self.emails_to(self.outsider))

    def test_an_upvoter_of_a_private_ticket_gets_nothing(self) -> None:
        self.ticket.upvoters.add(self.outsider)
        self.ticket.is_private = True
        self.ticket.save()

        self.post_message(self.staff)

        self.assertEqual([], self.emails_to(self.outsider))
        self.assertEqual(1, len(self.emails_to(self.creator)))

    def test_the_plain_text_keeps_the_message_line_breaks(self) -> None:
        self.as_user(self.staff).post(
            f"/api/ticket/{self.ticket.id}/message",
            data={"message_details": json.dumps({"message": "Step one\n\nStep two"})},
        )

        [email] = self.emails_to(self.creator)
        self.assertIn("Step one\n\nStep two\n", email.body)
        self.assertIn(f"View Ticket: {settings.PUBLIC_URL}/tickets/{self.ticket.id}\n", email.body)

    def test_the_sender_gets_no_copy(self) -> None:
        self.ticket.upvoters.add(self.outsider)

        self.post_message(self.outsider)

        self.assertEqual([], self.emails_to(self.outsider))


class TestStatusEmails(TicketTestCase):
    def subjects_to(self, user: User) -> list[str]:
        return [str(email.subject) for email in self.sent() if user.email in email.to]

    def test_a_status_change_emails_everyone_following(self) -> None:
        self.ticket.upvoters.add(self.outsider)

        self.assertEqual(200, self.put(self.staff, {"status": "RES"}).status_code)

        subject = f"Ticket #{self.ticket.id} is now Resolved: My address"
        self.assertEqual([subject], self.subjects_to(self.creator))
        self.assertEqual([subject], self.subjects_to(self.outsider))
        self.assertEqual([], self.subjects_to(self.staff))
        [to_voter] = [email for email in self.sent() if self.outsider.email in email.to]
        self.assertIn(UPVOTED, to_voter.body)
        self.assertIn(
            f"View Ticket: {settings.PUBLIC_URL}/tickets/{self.ticket.id}\n", to_voter.body
        )

    def test_saving_the_same_status_sends_nothing(self) -> None:
        self.ticket.upvoters.add(self.outsider)

        self.put(self.staff, {"status": "OPN"})

        self.assertEqual([], self.sent())

    def test_a_priority_change_sends_nothing(self) -> None:
        self.ticket.upvoters.add(self.outsider)

        self.put(self.staff, {"priority": "HIG"})

        self.assertEqual([], self.sent())

    def test_a_creator_reply_that_reopens_sends_only_the_message_email(self) -> None:
        self.ticket.upvoters.add(self.outsider)
        self.put(self.staff, {"status": "RES"})
        self.sent().clear()

        self.post_message(self.creator)

        self.assertEqual(
            [f"New message on Ticket #{self.ticket.id}: My address"],
            self.subjects_to(self.outsider),
        )

    def test_an_upvoter_of_a_private_ticket_hears_no_status(self) -> None:
        self.ticket.upvoters.add(self.outsider)
        self.ticket.is_private = True
        self.ticket.save()

        self.put(self.staff, {"status": "RES"})

        self.assertEqual([], self.subjects_to(self.outsider))
        self.assertEqual(1, len(self.subjects_to(self.creator)))


class TestUpvotes(TicketTestCase):
    def upvote(self, user: User, method: str = "post") -> Any:
        client = self.as_user(user)
        return getattr(client, method)(f"/api/ticket/{self.ticket.id}/upvote")

    def test_upvoting_counts_once_per_person(self) -> None:
        self.assertEqual(200, self.upvote(self.outsider).status_code)
        response = self.upvote(self.outsider)  # a double click

        self.assertEqual(200, response.status_code)
        self.assertEqual(1, response.json()["upvote_count"])
        self.assertTrue(response.json()["has_upvoted"])
        self.assertEqual(200, self.upvote(self.staff).status_code)
        self.assertEqual(2, self.ticket.upvoters.count())

    def test_taking_an_upvote_back(self) -> None:
        self.upvote(self.outsider)
        response = self.upvote(self.outsider, "delete")

        self.assertEqual(200, response.status_code)
        self.assertEqual(0, response.json()["upvote_count"])
        self.assertFalse(response.json()["has_upvoted"])
        self.assertEqual(200, self.upvote(self.outsider, "delete").status_code)

    def test_cannot_upvote_own_ticket(self) -> None:
        self.assertEqual(400, self.upvote(self.creator).status_code)
        self.assertEqual(0, self.ticket.upvoters.count())

    def test_private_ticket_cannot_be_upvoted(self) -> None:
        self.ticket.is_private = True
        self.ticket.save()

        self.assertEqual(404, self.upvote(self.outsider).status_code)
        self.assertEqual(400, self.upvote(self.staff).status_code)
        self.assertEqual(0, self.ticket.upvoters.count())

    def test_detail_says_whether_you_upvoted(self) -> None:
        self.upvote(self.outsider)

        mine = self.as_user(self.outsider).get(f"/api/ticket/{self.ticket.id}").json()
        theirs = self.as_user(self.staff).get(f"/api/ticket/{self.ticket.id}").json()

        self.assertEqual((1, True), (mine["upvote_count"], mine["has_upvoted"]))
        self.assertEqual((1, False), (theirs["upvote_count"], theirs["has_upvoted"]))

    def test_list_counts_upvotes_and_messages_separately(self) -> None:
        # Two counts over two joins multiply each other unless kept distinct.
        for user in (self.outsider, self.staff, make_user("third")):
            self.ticket.upvoters.add(user)
        for text in ("One", "Two"):
            TicketMessage.objects.create(ticket=self.ticket, sender=self.creator, message=text)

        [listed] = self.as_user(self.outsider).get("/api/ticket/").json()["items"]

        self.assertEqual(3, listed["upvote_count"])
        self.assertEqual(2, listed["message_count"])
        self.assertTrue(listed["has_upvoted"])

    def test_list_sorted_by_upvotes(self) -> None:
        popular = Ticket.objects.create(title="Popular", description="-", created_by=self.creator)
        popular.upvoters.add(self.outsider, self.staff)
        self.ticket.upvoters.add(self.outsider)
        newest = Ticket.objects.create(title="Newest", description="-", created_by=self.creator)

        ids = self.listed_ids(self.outsider, "?sort=upvotes")

        self.assertEqual([popular.id, self.ticket.id, newest.id], ids)
        self.assertEqual(newest.id, self.listed_ids(self.outsider)[0])

    def test_unknown_sort_is_rejected(self) -> None:
        response = self.as_user(self.outsider).get("/api/ticket/?sort=upvote")
        self.assertEqual(422, response.status_code)


class TestSearchWords(SimpleTestCase):
    def test_drops_short_filler_and_repeated_words(self) -> None:
        self.assertEqual(
            ["renew", "subscription"],
            search_words("Can't I renew the subscription, subscription?"),
        )

    def test_keeps_at_most_eight_words(self) -> None:
        words = search_words("one1 two2 three3 four4 five5 six6 seven7 eight8 nine9")
        self.assertEqual(
            ["one1", "two2", "three3", "four4", "five5", "six6", "seven7", "eight8"], words
        )

    def test_wildcards_are_split_away(self) -> None:
        self.assertEqual(["100"], search_words("100% a_b"))

    def test_joiners_do_not_split_a_word(self) -> None:
        self.assertEqual(["क्\u200dष", "क्\u200cष"], search_words("क्\u200dष क्\u200cष"))

    def test_hindi_words_stay_whole(self) -> None:
        self.assertEqual(["भुगतान", "विफल"], search_words("भुगतान, विफल!"))

    def test_mixed_hindi_and_english(self) -> None:
        self.assertEqual(["भुगतान", "failed"], search_words("भुगतान failed?"))

    def test_only_filler_punctuation_or_emoji_is_no_search(self) -> None:
        for q in ("how can you", "   ", "?!", "\U0001f642\U0001f642"):
            self.assertEqual([], search_words(q), q)


class TestListing(TicketTestCase):
    def page(self, user: User, query: str = "") -> dict[str, Any]:
        response = self.as_user(user).get(f"/api/ticket/?{query}")
        self.assertEqual(200, response.status_code, response.content)
        return response.json()

    def titles(self, user: User, query: str = "") -> list[str]:
        return [ticket["title"] for ticket in self.page(user, query)["items"]]

    def make(self, title: str, description: str = "-", **fields: Any) -> Ticket:
        fields.setdefault("created_by", self.creator)
        return Ticket.objects.create(title=title, description=description, **fields)

    def test_pages_hold_twenty_and_count_them_all(self) -> None:
        for n in range(25):
            self.make(f"Ticket {n}")

        first = self.page(self.outsider)
        second = self.page(self.outsider, "page=2")

        self.assertEqual((20, 26), (len(first["items"]), first["count"]))
        self.assertEqual((6, 26), (len(second["items"]), second["count"]))

    def test_a_page_past_the_end_is_empty_not_an_error(self) -> None:
        page = self.page(self.outsider, "page=99")
        self.assertEqual(([], 1), (page["items"], page["count"]))

    def test_newest_first_by_default(self) -> None:
        self.make("Newer")
        self.assertEqual(["Newer", "My address"], self.titles(self.outsider))

    def test_title_hits_rank_above_description_hits(self) -> None:
        self.make("Payment failed")
        self.make("Help", "my payment failed twice")  # newer, but a weaker match

        self.assertEqual(["Payment failed", "Help"], self.titles(self.outsider, "q=payment"))

    def test_score_says_whether_it_was_a_search(self) -> None:
        # The create page only suggests tickets that actually matched
        self.make("Payment failed")
        self.assertEqual(2, self.page(self.outsider, "q=payment")["items"][0]["score"])
        for query in ("q=How+do+I+get", ""):
            scores = {t["score"] for t in self.page(self.outsider, query)["items"]}
            self.assertEqual({None}, scores, query)

    def test_partial_words_match(self) -> None:
        self.make("Subscription renewal")
        self.assertEqual(["Subscription renewal"], self.titles(self.outsider, "q=subscr"))

    def test_hindi_search_finds_only_hindi_tickets(self) -> None:
        self.make("भुगतान विफल रहा")
        self.assertEqual(["भुगतान विफल रहा"], self.titles(self.outsider, "q=भुगतान"))

    def test_wildcard_characters_never_reach_the_query(self) -> None:
        # Words split on anything but letters and digits, so % and _ can't
        # turn into LIKE wildcards that match every ticket
        self.make("Refund of 100 rupees")

        self.assertEqual(["Refund of 100 rupees"], self.titles(self.outsider, "q=100%25"))
        self.assertEqual(self.titles(self.outsider), self.titles(self.outsider, "q=%25%25_"))

    def test_filler_only_search_lists_everything_newest_first(self) -> None:
        self.make("Newer")
        self.assertEqual(self.titles(self.outsider), self.titles(self.outsider, "q=how+can+you"))

    def test_search_covers_resolved_tickets(self) -> None:
        self.make("Old answer", status=Ticket.Status.RESOLVED)
        self.assertEqual(["Old answer"], self.titles(self.outsider, "q=answer"))

    def test_newest_or_upvotes_overrides_relevance_while_searching(self) -> None:
        strong = self.make("Payment failed")
        weak = self.make("Help", "payment")  # newer
        strong.upvoters.add(self.outsider)

        self.assertEqual(
            ["Help", "Payment failed"], self.titles(self.outsider, "q=payment&sort=newest")
        )
        weak.upvoters.add(self.outsider, self.staff)
        self.assertEqual(
            ["Help", "Payment failed"], self.titles(self.outsider, "q=payment&sort=upvotes")
        )

    def test_status_filter_is_repeatable(self) -> None:
        self.make("Working on it", status=Ticket.Status.IN_PROGRESS)
        self.make("Done", status=Ticket.Status.RESOLVED)

        titles = self.titles(self.outsider, "status=OPN&status=PRG")

        self.assertEqual(["Working on it", "My address"], titles)

    def test_unknown_filter_values_are_rejected(self) -> None:
        for query in ("status=XYZ", "sort=best"):
            response = self.as_user(self.outsider).get(f"/api/ticket/?{query}")
            self.assertEqual(422, response.status_code, query)

    def test_category_filter(self) -> None:
        self.make("Card declined", category_id="Payment")
        self.assertEqual(["Card declined"], self.titles(self.outsider, "category=Payment"))

    def test_mine(self) -> None:
        self.make("Theirs", created_by=self.outsider)
        self.assertEqual(["My address"], self.titles(self.creator, "mine=true"))

    def test_upvoted_by_me(self) -> None:
        liked = self.make("Liked")
        liked.upvoters.add(self.outsider)
        self.assertEqual(["Liked"], self.titles(self.outsider, "upvoted=true"))

    def test_assigned_to_me(self) -> None:
        self.make("Theirs").assignees.add(self.outsider)
        self.make("Shared").assignees.add(self.staff, self.outsider)
        self.assertEqual(["Shared"], self.titles(self.staff, "assigned=true"))


class TestPrivacyEverywhere(TicketTestCase):
    """Each rule the spec lists, for someone who is neither creator nor staff."""

    def setUp(self) -> None:
        super().setUp()
        self.ticket.title = "Secret refund"
        self.ticket.is_private = True
        self.ticket.save()

    def page(self, user: User, query: str = "") -> dict[str, Any]:
        response = self.as_user(user).get(f"/api/ticket/?{query}")
        self.assertEqual(200, response.status_code, response.content)
        return response.json()

    def test_search_never_matches_it_even_by_exact_title(self) -> None:
        page = self.page(self.outsider, "q=Secret+refund")
        self.assertEqual(([], 0), (page["items"], page["count"]))
        self.assertEqual(1, self.page(self.creator, "q=Secret+refund")["count"])

    def test_it_is_never_counted(self) -> None:
        Ticket.objects.create(title="Public", description="-", created_by=self.creator)
        self.assertEqual(1, self.page(self.outsider)["count"])
        self.assertEqual(2, self.page(self.staff)["count"])

    def test_not_under_upvoted_after_going_private(self) -> None:
        self.ticket.upvoters.add(self.outsider)  # while it was public
        self.assertEqual([], self.page(self.outsider, "upvoted=true")["items"])

    def test_not_under_assigned_once_they_cannot_open_it(self) -> None:
        self.ticket.assignees.add(self.outsider)  # while they held a role
        self.assertEqual([], self.page(self.outsider, "assigned=true")["items"])

    def test_exclude_private_leaves_out_own_and_for_staff(self) -> None:
        for user in (self.creator, self.staff):
            ids = [t["id"] for t in self.page(user, "exclude_private=true")["items"]]
            self.assertNotIn(self.ticket.id, ids)

    def test_not_under_any_filter_or_sort(self) -> None:
        queries = ("category=Other", "status=OPN", "sort=upvotes", "sort=newest")
        for query in (*queries, "q=refund&sort=upvotes"):
            ids = [t["id"] for t in self.page(self.outsider, query)["items"]]
            self.assertNotIn(self.ticket.id, ids, query)


class TestCategoryValidation(TicketTestCase):
    def create(self, category: str) -> Any:
        return self.as_user(self.outsider).post(
            "/api/ticket/",
            data=json.dumps({"title": "T", "description": "D", "category": category}),
            content_type="application/json",
        )

    def test_unknown_category_is_rejected_on_create_and_update(self) -> None:
        self.assertEqual(400, self.create("Nonsense").status_code)
        self.assertEqual(400, self.put(self.staff, {"category": "Nonsense"}).status_code)

    def test_blank_category_means_none(self) -> None:
        response = self.create("")
        self.assertEqual(201, response.status_code)
        self.assertIsNone(response.json()["category"])


class HandledTicketTestCase(TicketTestCase):
    """The ticket routes to Competitions, whose member handles it."""

    def setUp(self) -> None:
        super().setUp()
        self.ticket.category_id = "Competitions"
        self.ticket.save()
        self.handler = make_user("handler")
        Role.objects.create(
            committee=Committee.objects.get(slug="competitions"),
            user=self.handler,
            title="Member",
            start_date=today() - datetime.timedelta(days=30),
        )

    def detail(self, user: User) -> dict[str, Any]:
        data: dict[str, Any] = self.as_user(user).get(f"/api/ticket/{self.ticket.id}").json()
        return data


class TestAIBusy(HandledTicketTestCase):
    def busy(self, user: User) -> str:
        return str(self.detail(user)["ai_busy"])

    def test_staff_see_why_ask_ai_would_refuse(self) -> None:
        self.assertEqual("", self.busy(self.staff))
        task = TaskManager.add_task(
            Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id}
        )
        self.assertEqual("working", self.busy(self.staff))
        task.completed_at = timezone.now()
        task.save()
        self.assertEqual("", self.busy(self.staff))
        question = TicketQuestion.objects.create(ticket=self.ticket, fields=[])
        self.assertEqual("asking", self.busy(self.staff))
        question.status = TicketQuestion.Status.ANSWERED
        question.save()
        self.assertEqual("", self.busy(self.staff))

    def test_only_staff_are_told(self) -> None:
        TaskManager.add_task(Task.TaskType.TICKET_AGENT_ACTION, {"ticket_id": self.ticket.id})
        TicketQuestion.objects.create(ticket=self.ticket, fields=[])
        self.assertEqual("asking", self.busy(self.staff))
        # Only staff may ask the AI, so a handler or the asker is never told
        self.assertEqual(["", ""], [self.busy(self.handler), self.busy(self.creator)])


class TestWhoCanBeAssigned(HandledTicketTestCase):
    def test_me_says_who_tickets_can_be_assigned_to(self) -> None:
        Role.objects.create(
            committee=Committee.objects.get(slug="competitions"),
            user=self.creator,
            title="Member",
            start_date=today() - datetime.timedelta(days=30),
            end_date=today() - datetime.timedelta(days=1),
        )
        for user, expected in ((self.staff, True), (self.handler, True), (self.creator, False)):
            me = self.as_user(user).get("/api/me").json()
            self.assertEqual(expected, me["can_be_assigned_tickets"], user.username)


class TestEditingTickets(HandledTicketTestCase):
    def test_creator_edits_title_and_description(self) -> None:
        self.assertIsNone(self.detail(self.creator)["edited_at"])
        response = self.put(self.creator, {"title": "My new address", "description": "Fixed"})
        self.assertEqual(200, response.status_code, response.content)
        self.assertEqual("My new address", response.json()["title"])
        self.assertEqual("Fixed", response.json()["description"])
        self.assertIsNotNone(response.json()["edited_at"])

    def test_who_can_edit(self) -> None:
        self.assertTrue(self.detail(self.creator)["can_edit"])
        self.assertTrue(self.detail(self.staff)["can_edit"])
        self.assertFalse(self.detail(self.handler)["can_edit"])
        self.assertFalse(self.detail(self.outsider)["can_edit"])
        self.assertEqual(200, self.put(self.staff, {"title": "By staff"}).status_code)

    def test_a_handler_title_is_ignored(self) -> None:
        response = self.put(self.handler, {"title": "Not theirs", "status": "PRG"})
        self.assertEqual(200, response.status_code)
        self.ticket.refresh_from_db()
        self.assertEqual(("My address", "PRG"), (self.ticket.title, self.ticket.status))
        self.assertIsNone(self.ticket.edited_at)

    def test_blank_or_long_text_is_400(self) -> None:
        for data in ({"title": "  "}, {"description": ""}, {"title": "x" * 201}):
            response = self.put(self.creator, data)
            self.assertEqual(400, response.status_code, data)
            self.assertIn("message", response.json())
        self.ticket.refresh_from_db()
        self.assertEqual(("My address", "Sensitive"), (self.ticket.title, self.ticket.description))

    def test_status_only_update_by_the_creator_still_works(self) -> None:
        self.assertEqual(200, self.put(self.creator, {"status": "RES"}).status_code)
        self.ticket.refresh_from_db()
        self.assertEqual("RES", self.ticket.status)
        self.assertIsNone(self.ticket.edited_at)

    def test_unchanged_text_is_not_an_edit(self) -> None:
        response = self.put(self.creator, {"title": "My address", "description": "Sensitive"})
        self.assertEqual(200, response.status_code)
        self.assertIsNone(response.json()["edited_at"])


class TestEditingReplies(HandledTicketTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.reply = TicketMessage.objects.create(
            ticket=self.ticket,
            sender=self.creator,
            message="My emial is wrong",
            attachment="https://res.cloudinary.com/hub/image/upload/v17/ticket_attachments/id_x1.png",
        )

    def url(self, message: TicketMessage | None = None) -> str:
        return f"/api/ticket/{self.ticket.id}/message/{(message or self.reply).id}"

    def edit(self, user: User, text: str, message: TicketMessage | None = None) -> Any:
        return self.as_user(user).patch(
            self.url(message), data=json.dumps({"message": text}), content_type="application/json"
        )

    def delete(self, user: User, message: TicketMessage | None = None) -> Any:
        with mock.patch("cloudinary.uploader.destroy") as destroy:
            response = self.as_user(user).delete(self.url(message))
        self.destroyed = destroy.call_args_list
        return response

    def shown(self, user: User) -> dict[str, Any]:
        message: dict[str, Any] = self.detail(user)["messages"][0]
        return message

    def test_sender_edits_a_reply(self) -> None:
        self.assertIsNone(self.shown(self.creator)["edited_at"])
        response = self.edit(self.creator, "  My email is wrong ")
        self.assertEqual(200, response.status_code, response.content)
        message = response.json()["messages"][0]
        self.assertEqual("My email is wrong", message["message"])
        self.assertIsNotNone(message["edited_at"])
        self.assertEqual(self.reply.attachment, message["attachment"])

    def test_only_the_sender_may_edit(self) -> None:
        self.assertTrue(self.shown(self.creator)["can_edit"])
        for user in (self.staff, self.handler, self.outsider):
            self.assertFalse(self.shown(user)["can_edit"])
            self.assertEqual(403, self.edit(user, "Not yours").status_code)
        self.reply.refresh_from_db()
        self.assertEqual("My emial is wrong", self.reply.message)

    def test_edit_rules(self) -> None:
        response = self.edit(self.creator, "   ")
        self.assertEqual(400, response.status_code)
        self.assertIn("message", response.json())
        self.assertEqual(200, self.edit(self.creator, "My emial is wrong").status_code)
        self.reply.refresh_from_db()
        self.assertIsNone(self.reply.edited_at)
        self.assertEqual("My emial is wrong", self.reply.message)

    def test_sender_and_staff_may_delete(self) -> None:
        theirs = TicketMessage.objects.create(ticket=self.ticket, sender=self.handler, message="Hi")
        self.assertTrue(self.shown(self.creator)["can_delete"])
        self.assertTrue(self.shown(self.staff)["can_delete"])
        for user in (self.handler, self.outsider):
            self.assertFalse(self.shown(user)["can_delete"])
            self.assertEqual(403, self.delete(user).status_code)
        self.assertEqual(403, self.delete(self.creator, theirs).status_code)

        self.assertEqual(200, self.delete(self.creator).status_code)
        self.assertEqual(200, self.delete(self.staff, theirs).status_code)
        self.assertTrue(TicketMessage.objects.get(pk=theirs.pk).is_deleted)

    def test_deleted_reply_shows_nothing_and_takes_no_edits(self) -> None:
        response = self.delete(self.creator)
        self.assertEqual(200, response.status_code, response.content)
        message = response.json()["messages"][0]
        self.assertTrue(message["is_deleted"])
        self.assertEqual(("", None), (message["message"], message["attachment"]))
        self.assertFalse(message["can_edit"] or message["can_delete"])
        self.reply.refresh_from_db()
        self.assertEqual(("", None), (self.reply.message, self.reply.attachment))
        self.assertEqual(404, self.edit(self.creator, "Back").status_code)
        self.assertEqual(404, self.delete(self.creator).status_code)

    def test_delete_removes_the_attachment_from_cloudinary(self) -> None:
        self.delete(self.creator)
        self.assertEqual(
            [mock.call("ticket_attachments/id_x1", resource_type="image", invalidate=True)],
            self.destroyed,
        )
        pdf = TicketMessage.objects.create(
            ticket=self.ticket,
            sender=self.creator,
            message="Receipt",
            attachment="https://res.cloudinary.com/hub/raw/upload/v1/ticket_attachments/r.pdf",
        )
        self.delete(self.creator, pdf)
        self.assertEqual(
            [mock.call("ticket_attachments/r.pdf", resource_type="raw", invalidate=True)],
            self.destroyed,
        )

    def test_a_failed_cloudinary_delete_still_deletes_the_reply(self) -> None:
        with mock.patch("cloudinary.uploader.destroy", side_effect=Exception("down")):
            response = self.as_user(self.creator).delete(self.url())
        self.assertEqual(200, response.status_code)
        self.reply.refresh_from_db()
        self.assertTrue(self.reply.is_deleted)

    def test_deleted_reply_is_not_counted(self) -> None:
        self.delete(self.creator)
        items = self.as_user(self.creator).get("/api/ticket/").json()["items"]
        self.assertEqual(0, items[0]["message_count"])

    def test_a_reply_on_another_ticket_is_404(self) -> None:
        other = Ticket.objects.create(title="Other", description="-", created_by=self.creator)
        elsewhere = TicketMessage.objects.create(ticket=other, sender=self.creator, message="x")
        self.assertEqual(404, self.edit(self.creator, "Moved", elsewhere).status_code)
        self.assertEqual(404, self.delete(self.creator, elsewhere).status_code)

    def test_a_reply_on_a_ticket_gone_private_is_404(self) -> None:
        mine = TicketMessage.objects.create(ticket=self.ticket, sender=self.outsider, message="x")
        self.ticket.is_private = True
        self.ticket.save()
        self.assertEqual(404, self.edit(self.outsider, "Still here", mine).status_code)
        self.assertEqual(404, self.delete(self.outsider, mine).status_code)

    def test_no_email_on_edit_or_delete(self) -> None:
        self.edit(self.creator, "Fixed")
        self.delete(self.creator)
        self.assertEqual([], self.sent())


class TestMessageOrder(TicketTestCase):
    def send(self, text: str) -> TicketMessage:
        return TicketMessage.objects.create(ticket=self.ticket, sender=self.creator, message=text)

    def message_ids(self) -> list[int]:
        response = self.as_user(self.creator).get(f"/api/ticket/{self.ticket.id}")
        self.assertEqual(200, response.status_code)
        return [message["id"] for message in response.json()["messages"]]

    def set_sent(self, message: TicketMessage, when: datetime.datetime) -> None:
        TicketMessage.objects.filter(pk=message.pk).update(created_at=when)

    def test_messages_come_back_in_the_order_they_were_sent(self) -> None:
        first, second, third = self.send("1"), self.send("2"), self.send("3")
        base = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
        self.set_sent(first, base + datetime.timedelta(days=3))
        self.set_sent(second, base + datetime.timedelta(days=1))
        self.set_sent(third, base + datetime.timedelta(days=2))

        self.assertEqual([second.pk, third.pk, first.pk], self.message_ids())

    def test_an_edited_message_keeps_its_place(self) -> None:
        a, b = self.send("a"), self.send("b")

        response = self.as_user(self.creator).patch(
            f"/api/ticket/{self.ticket.id}/message/{a.pk}",
            data=json.dumps({"message": "a, fixed"}),
            content_type="application/json",
        )

        self.assertEqual(200, response.status_code)
        self.assertEqual([a.pk, b.pk], self.message_ids())

    def test_same_second_messages_fall_back_to_id(self) -> None:
        first, second = self.send("1"), self.send("2")
        when = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
        self.set_sent(first, when)
        self.set_sent(second, when)

        self.assertEqual([first.pk, second.pk], self.message_ids())


class TestResolvedAt(HandledTicketTestCase):
    def test_resolving_sets_it_and_reopening_clears_it(self) -> None:
        self.assertEqual(200, self.put(self.handler, {"status": "RES"}).status_code)
        self.ticket.refresh_from_db()
        resolved_at = self.ticket.resolved_at
        self.assertIsNotNone(resolved_at)

        self.put(self.handler, {"status": "RES"})
        self.ticket.refresh_from_db()
        self.assertEqual(resolved_at, self.ticket.resolved_at)

        self.put(self.handler, {"status": "PRG"})
        self.ticket.refresh_from_db()
        self.assertIsNone(self.ticket.resolved_at)

    def test_a_creators_message_reopens_and_clears_it(self) -> None:
        self.put(self.handler, {"status": "RES"})
        self.post_message(self.creator)
        self.ticket.refresh_from_db()
        self.assertEqual(Ticket.Status.IN_PROGRESS, self.ticket.status)
        self.assertIsNone(self.ticket.resolved_at)


def utc(year: int, month: int, day: int) -> datetime.datetime:
    return datetime.datetime(year, month, day, 12, tzinfo=datetime.UTC)


class TestStats(HandledTicketTestCase):
    def stats(self, user: User) -> Any:
        return self.as_user(user).get("/api/ticket/stats")

    def make(
        self, created: datetime.datetime, resolved_after: float | None = None, **fields: Any
    ) -> Ticket:
        ticket = Ticket.objects.create(
            title="T", description="-", created_by=self.creator, **fields
        )
        resolved = None
        if resolved_after is not None:
            resolved = created + datetime.timedelta(hours=resolved_after)
        Ticket.objects.filter(pk=ticket.pk).update(
            created_at=created, resolved_at=resolved, status="RES" if resolved else ticket.status
        )
        return ticket

    def reply(self, ticket: Ticket, sender: User, when: datetime.datetime) -> None:
        message = TicketMessage.objects.create(ticket=ticket, sender=sender, message="Hi")
        TicketMessage.objects.filter(pk=message.pk).update(created_at=when)

    def test_only_staff_may_read_it(self) -> None:
        for user in (self.creator, self.handler):
            self.assertEqual(403, self.stats(user).status_code)
        self.assertEqual(200, self.stats(self.staff).status_code)
        self.assertEqual(401, Client().get("/api/ticket/stats").status_code)

    def test_counts_include_private_tickets(self) -> None:
        now = timezone.now()
        self.make(now, is_private=True, category_id="Competitions")
        self.make(now, status="PRG")

        data = self.stats(self.staff).json()

        # The setUp ticket, the private one and the one in progress
        self.assertEqual({"OPN": 2, "PRG": 1, "RES": 0}, data["by_status"])
        counts = {row["key"]: row["count"] for row in data["by_category"]}
        self.assertEqual({"Competitions": 2, None: 1}, counts)

    def test_times_use_only_tickets_with_resolved_at(self) -> None:
        base = timezone.now() - datetime.timedelta(days=10)
        for hours in (10, 20, 30, 40):
            ticket = self.make(base, resolved_after=hours, category_id="Competitions")
            self.reply(ticket, self.handler, base + datetime.timedelta(hours=hours / 10))
        old = self.make(
            base, status="RES", category_id="Competitions"
        )  # resolved before resolved_at existed
        self.reply(old, self.handler, base + datetime.timedelta(hours=500))

        data = self.stats(self.staff).json()

        self.assertEqual(4, data["resolved_count"])
        self.assertEqual({"median": 25.0, "p90": 40.0}, data["hours_to_resolve"])
        self.assertEqual(4, data["first_reply_count"])
        self.assertEqual({"median": 2.5, "p90": 4.0}, data["hours_to_first_reply"])

    def test_no_resolved_tickets_gives_no_times(self) -> None:
        data = self.stats(self.staff).json()
        self.assertEqual(0, data["resolved_count"])
        self.assertIsNone(data["hours_to_resolve"])
        self.assertIsNone(data["hours_to_first_reply"])

    def test_a_creators_own_message_is_not_a_reply(self) -> None:
        base = timezone.now() - datetime.timedelta(days=5)
        ticket = self.make(base, resolved_after=10, category_id="Competitions")
        self.reply(ticket, self.creator, base + datetime.timedelta(hours=1))
        self.assertEqual(0, self.stats(self.staff).json()["first_reply_count"])

    def test_weeks_cover_the_last_twelve_ending_this_one(self) -> None:
        Ticket.objects.all().delete()
        self.make(utc(2026, 9, 1), resolved_after=1)  # more than twelve weeks back
        self.make(utc(2026, 11, 25), resolved_after=48)
        self.make(utc(2026, 12, 2), resolved_after=24)

        with mock.patch("server.ticket.stats.today", return_value=datetime.date(2026, 12, 3)):
            weeks = self.stats(self.staff).json()["weekly"]

        self.assertEqual(12, len(weeks))
        self.assertEqual("2026-11-30", weeks[-1]["week_start"])
        for week in weeks[-2:]:
            self.assertEqual((1, 1), (week["opened"], week["resolved"]))
        self.assertEqual(0, sum(w["opened"] + w["resolved"] for w in weeks[:-2]))

    def test_waiting_counts_open_tickets_older_than_three_business_days(self) -> None:
        # Mid-week, so ten days ago is certainly more than three business days
        with mock.patch("server.ticket.stats.today", return_value=datetime.date(2026, 12, 3)):
            self.make(datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.UTC))
            self.make(datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.UTC), resolved_after=5)
            self.make(datetime.datetime(2026, 12, 1, 12, tzinfo=datetime.UTC))
            data = self.stats(self.staff).json()
        self.assertEqual(1, data["open_over_three_business_days"])

    def test_query_count_does_not_grow_with_resolved_tickets(self) -> None:
        base = timezone.now() - datetime.timedelta(days=5)

        def queries_with(count: int) -> int:
            for _ in range(count):
                ticket = self.make(base, resolved_after=10, category_id="Competitions")
                self.reply(ticket, self.creator, base + datetime.timedelta(hours=1))
                self.reply(ticket, self.handler, base + datetime.timedelta(hours=2))
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(200, self.stats(self.staff).status_code)
            return len(queries)

        self.assertEqual(queries_with(2), queries_with(6))
