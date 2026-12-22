import json
import re
from collections.abc import Callable
from typing import Any
from unittest import mock

from django.test import override_settings

from server.announcements.assist import check_announcement
from server.core.models import User
from server.tests.test_ai import FakeNetwork, reply

PRIVATE_BITS = ("Rahul Sharma", "rahul@example.com", "98765 43210")


def sent_body(post: mock.Mock) -> str:
    return json.dumps(post.call_args.kwargs["json"], ensure_ascii=False)


@override_settings(AI_ENABLED=True, OPENCODE_GO_API_KEY="key")
class AnnouncementWireTests(FakeNetwork):
    def setUp(self) -> None:
        super().setUp()
        User.objects.create_user(
            username="r", email="rahul@example.com", first_name="Rahul", last_name="Sharma"
        )
        self.poster = User.objects.create_user(username="p", email="p@example.com", is_staff=True)

    def echo_the_prompt(self, make: Callable[[str], dict[str, Any]]) -> None:
        """The fake model hands back the placeholders it was sent."""

        def respond(url: str, **kwargs: object) -> mock.Mock:
            sent = kwargs["json"]["messages"][1]["content"]  # type: ignore[index]
            return reply(json.dumps(make(sent)))

        self.post.side_effect = respond

    def test_a_check_sends_nothing_private_and_gets_the_values_back(self) -> None:
        self.echo_the_prompt(
            lambda sent: {
                "suggestions": [
                    {
                        "quote": sent.split("<p>")[1].split("</p>")[0],
                        "problem": "Too long.",
                        "fix": "Split it.",
                    }
                ]
            }
        )
        result = check_announcement(
            self.poster,
            "Zonals",
            "<p>Ask Rahul Sharma at rahul@example.com or +91 98765 43210</p>",
        )
        body = sent_body(self.post)
        for bit in PRIVATE_BITS:
            self.assertNotIn(bit, body)
        [suggestion] = result["suggestions"]
        for bit in PRIVATE_BITS:
            self.assertIn(bit, suggestion["quote"])

    def test_masking_leaves_tags_and_attributes_alone(self) -> None:
        User.objects.create_user(username="s", email="s@example.com", first_name="Strong")
        self.echo_the_prompt(lambda sent: {"suggestions": []})
        html = (
            '<p>Be <strong>Strong</strong> at <a href="https://x.example/?e=rahul@example.com">'
            "our site</a>. My name is Anil Kapoor.</p>"
        )
        result = check_announcement(self.poster, "Zonals", html)
        self.assertTrue(result["available"])
        body = sent_body(self.post)
        sent = self.post.call_args.kwargs["json"]["messages"][1]["content"]
        for tag in ("<p>", "<strong>", "</strong>", "<a>", "</a>", "</p>"):
            self.assertIn(tag, sent)
        self.assertIsNone(re.search(r"<[^>]*⟦", sent))
        self.assertEqual(1, len(re.findall(r"<strong>⟦PERSON_\d+⟧</strong>", sent)))
        for bit in ("Strong", "Anil Kapoor", "rahul@example.com", "x.example"):
            self.assertNotIn(bit, body)
