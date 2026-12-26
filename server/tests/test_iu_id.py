from django.test import TestCase


class TestTheNumberBelongsToThePlayer(TestCase):
    def test_iu_id_is_on_player(self) -> None:
        from server.core.models import Player

        self.assertIn("iu_id", {f.name for f in Player._meta.fields})
