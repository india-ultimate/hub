from importlib import import_module
from typing import Any

from django.apps import apps
from django.test import TestCase

from server.core.models import Team
from server.duplicates.teams.merge import merge_teams
from server.duplicates.teams.models import TeamMerge, TeamSlugRedirect

migration = import_module("server.migrations.0220_team_slug_redirect")


def merged(keeper: Team | None, *slugs: str) -> TeamMerge:
    snapshot: list[dict[str, Any]] = [
        {"model": "server.team", "pk": 900 + i, "fields": {"name": slug, "slug": slug}}
        for i, slug in enumerate(slugs)
    ]
    return TeamMerge.objects.create(keeper=keeper, snapshot=snapshot)


class TestBackfill(TestCase):
    def setUp(self) -> None:
        self.keeper = Team.objects.create(name="Goosebumps")

    def redirects(self) -> dict[str, int]:
        return dict(TeamSlugRedirect.objects.values_list("slug", "team_id"))

    def test_each_merged_slug_leads_to_its_keeper(self) -> None:
        merged(self.keeper, "goose", "bumps")
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {"goose": self.keeper.pk, "bumps": self.keeper.pk})

    def test_a_slug_a_live_team_owns_is_skipped(self) -> None:
        live = Team.objects.create(name="Goose")
        merged(self.keeper, live.slug or "")
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {})

    def test_the_newest_merge_wins(self) -> None:
        other = Team.objects.create(name="Other")
        merged(self.keeper, "goose")
        merged(other, "goose")
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {"goose": other.pk})

    def test_a_merge_whose_keeper_is_gone_is_skipped(self) -> None:
        merged(None, "goose")
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {})

    def test_a_newer_merge_whose_keeper_is_gone_drops_the_older_redirect(self) -> None:
        # As live: the newer merge repointed the slug, then its keeper's delete cascaded.
        merged(self.keeper, "goose")
        merged(None, "goose")
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {})

    def test_running_it_twice_changes_nothing(self) -> None:
        merged(self.keeper, "goose")
        migration.backfill(apps, None)
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {"goose": self.keeper.pk})

    def test_a_chain_of_merges_leads_to_the_last_keeper(self) -> None:
        # Each merge moves older merges' keeper to its own, so the chain is already folded.
        copy = Team.objects.create(name="Goosebumps ")
        final = Team.objects.create(name="Goosebumps FC")
        old, middle = copy.slug or "", self.keeper.slug or ""
        merge_teams(self.keeper, [copy])
        merge_teams(final, [self.keeper])
        TeamSlugRedirect.objects.all().delete()  # As before this migration.
        migration.backfill(apps, None)
        self.assertEqual(self.redirects(), {old: final.pk, middle: final.pk})
