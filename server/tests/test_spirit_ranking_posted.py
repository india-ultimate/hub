"""Spirit rankings stay private until a tournament is completed."""

from server.tests.base import ApiBaseTestCase
from server.tournament.models import Tournament

RANKING = [{"team_id": 1, "points": 9.0, "self_points": 8.0, "rank": 1}]


class TestSpiritRankingPosted(ApiBaseTestCase):
    def ranking(self, status: str) -> list[dict[str, object]]:
        Tournament.objects.filter(pk=self.tournament.pk).update(
            status=status, spirit_ranking=RANKING
        )
        response = self.client.get(f"/api/tournament?slug={self.event.slug}")
        self.assertEqual(200, response.status_code)
        ranking: list[dict[str, object]] = response.json()["spirit_ranking"]
        return ranking

    def test_not_sent_while_the_tournament_is_on(self) -> None:
        for status in (Tournament.Status.SCHEDULING, Tournament.Status.LIVE):
            self.assertEqual([], self.ranking(status), status)

    def test_sent_once_it_is_completed(self) -> None:
        self.assertEqual(RANKING, self.ranking(Tournament.Status.COMPLETED))
