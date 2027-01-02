import { useParams, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { chevronRight, trophy } from "solid-heroicons/solid";
import { createMemo, For, Show } from "solid-js";

import { PlayerLink, useRestoreScroll } from "../../playerLinks";
import {
  fetchTournamentBySlug,
  fetchTournamentLeaderboard
} from "../../queries";
import { useTournamentStatus } from "../../queryData";
import {
  Bar,
  ListSkeleton,
  Loading,
  PageHeaderSkeleton
} from "../../skeletons/primitives";
import { TabsSkeleton } from "../../skeletons/Tournament";
import { createLiveOptions } from "../../tournamentStats";
import { isLive } from "../../ui";
import { getTournamentBreadcrumbName } from "../../utils";
import Breadcrumbs from "../Breadcrumbs";
import PartnerRow from "../partners/PartnerRow";
import PillTabs from "../tabs/PillTabs";
import EmptyState from "../ui/EmptyState";
import FetchNotFound from "../ui/FetchNotFound";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";

const TABS = [
  { id: "total", label: "Total", column: "Total", field: "num_total" },
  { id: "scores", label: "Scores", column: "Goals", field: "num_scores" },
  { id: "assists", label: "Assists", column: "Ast", field: "num_assists" },
  { id: "blocks", label: "Blocks", column: "Blk", field: "num_blocks" }
];

const selectClass =
  "block min-h-[44px] w-full rounded-xl border border-gray-300 bg-white p-2.5 text-sm text-gray-900 focus:border-field-indigo-500 focus:ring-4 focus:ring-field-indigo-500/30";

const medal = {
  1: "bg-field-marigold-500 text-field-indigo-500",
  2: "bg-gray-200 text-gray-900",
  3: "bg-field-saffron-50 text-field-saffron-700"
};

const TournamentStandings = () => {
  const params = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const setParam = (key, value, fallback) =>
    setSearchParams(
      { [key]: value === fallback ? undefined : value },
      { replace: true }
    );
  const activeTab = () =>
    TABS.some(t => t.id === searchParams.tab) ? searchParams.tab : "total";
  const activeTabConfig = () => TABS.find(t => t.id === activeTab());
  const selectedTeam = () => searchParams.team || "all";
  const selectedGender = () => searchParams.gender || "all";

  const status = useTournamentStatus(() => params.slug);
  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug),
    createLiveOptions(status)
  );

  const tournamentLeaderboardQuery = createQuery(
    () => ["tournaments", params.slug, "leaderboard"],
    () => fetchTournamentLeaderboard(params.slug),
    createLiveOptions(status)
  );

  useRestoreScroll(() => tournamentLeaderboardQuery.isSuccess);

  const rows = () =>
    (tournamentLeaderboardQuery.data?.[activeTab()] ?? [])
      .filter(p => p?.player_id != null)
      .filter(p => selectedTeam() === "all" || p?.team_name === selectedTeam())
      .filter(
        p => selectedGender() === "all" || p?.gender === selectedGender()
      );
  const ranks = createMemo(() => {
    const field = activeTabConfig().field;
    const list = rows();
    return list.map(
      p => list.findIndex(q => (q?.[field] ?? 0) === (p?.[field] ?? 0)) + 1
    );
  });

  const from = () => ({
    label: `${tournamentQuery.data?.event?.title} · Leaderboard`,
    tournamentSlug: params.slug
  });

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={
        <Loading label="Loading tournament">
          <PageHeaderSkeleton breadcrumbs />
          <div class="mb-6 grid w-full grid-cols-12 gap-2">
            <Bar class="col-span-8 h-11 !rounded-lg" />
            <Bar class="col-span-4 h-11 !rounded-lg" />
          </div>
          <TabsSkeleton />
          <Bar class="h-[230px] w-full !rounded-lg" />
        </Loading>
      }
    >
      <Show
        when={
          !tournamentQuery.data?.message &&
          !(tournamentQuery.isError && !tournamentQuery.data)
        }
        fallback={
          <FetchNotFound
            message={tournamentQuery.data?.message}
            error={!tournamentQuery.data && tournamentQuery.error}
            onRetry={() => tournamentQuery.refetch()}
          />
        }
      >
        <Breadcrumbs
          icon={trophy}
          pageList={[
            { url: "/tournaments", name: "All Tournaments" },
            {
              url: `/tournament/${params.slug}`,
              name: getTournamentBreadcrumbName(
                tournamentQuery.data?.event?.slug || "",
                tournamentQuery.data?.event?.title
              )
            }
          ]}
        />
        <PageTitle
          eyebrow={tournamentQuery.data?.event?.title}
          title="Leaderboard"
          tone={
            isLive(
              tournamentQuery.data?.status,
              tournamentQuery.data?.event?.start_date
            )
              ? "marigold"
              : "saffron"
          }
        />
        <PartnerRow tournament={tournamentQuery.data} />
        <div class="grid w-full grid-cols-12 gap-2">
          <div class="col-span-8">
            <label for="teams" class="sr-only">
              Team
            </label>
            <select
              id="teams"
              onChange={e => setParam("team", e.target.value, "all")}
              class={selectClass}
            >
              <option selected={selectedTeam() === "all"} value="all">
                All Teams
              </option>
              <For each={tournamentQuery.data?.teams}>
                {team => (
                  <option
                    selected={selectedTeam() === team.name}
                    value={team.name}
                  >
                    {team.name}
                  </option>
                )}
              </For>
            </select>
          </div>
          <div class="col-span-4">
            <label for="gender" class="sr-only">
              Gender
            </label>
            <select
              id="gender"
              onChange={e => setParam("gender", e.target.value, "all")}
              class={selectClass}
            >
              <option selected={selectedGender() === "all"} value="all">
                M/F
              </option>
              <option selected={selectedGender() === "M"} value="M">
                M
              </option>
              <option selected={selectedGender() === "F"} value="F">
                F
              </option>
            </select>
          </div>
        </div>

        <PillTabs
          tabs={TABS.map(({ id, label }) => ({ id, label }))}
          activeTab={activeTab}
          onTabChange={id => setParam("tab", id, "total")}
          align="start"
        />

        <Show when={tournamentLeaderboardQuery.isError}>
          <LoadError
            role="alert"
            class="mb-4"
            message="Couldn't load the leaderboard."
            onRetry={() => tournamentLeaderboardQuery.refetch()}
          />
        </Show>
        <Show when={rows().length > 0}>
          <div
            aria-hidden="true"
            class="flex gap-3 px-4 pb-2 text-xs font-semibold uppercase tracking-wider text-gray-600"
          >
            <span class="w-8" />
            <span class="flex-1">Player</span>
            <span class="hidden w-48 md:block">Team</span>
            <span class="w-12 text-right">{activeTabConfig().column}</span>
            <span class="w-5" />
          </div>
        </Show>
        <Show when={tournamentLeaderboardQuery.isLoading}>
          <Loading label="Loading leaderboard">
            <ListSkeleton rows={8} />
          </Loading>
        </Show>
        <div role="list" class="stagger flex flex-col gap-2">
          <For each={rows()}>
            {(player, index) => (
              <div role="listitem">
                <PlayerLink
                  slug={player?.slug}
                  from={from()}
                  class="flex min-h-[56px] touch-manipulation items-center gap-3 rounded-2xl border border-gray-200 bg-white px-4 py-2 text-sm transition-colors hover:border-field-indigo-500/40 hover:bg-field-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:bg-field-indigo-50"
                >
                  <span
                    class={`inline-flex h-8 w-8 flex-none items-center justify-center rounded-lg font-display text-sm font-extrabold ${
                      medal[ranks()[index()]]
                        ? `medal-in ${medal[ranks()[index()]]}`
                        : "text-gray-600"
                    }`}
                  >
                    {ranks()[index()]}
                  </span>
                  <span class="min-w-0 flex-1">
                    <span class="block font-semibold text-gray-900 [overflow-wrap:anywhere]">
                      {`${player?.first_name?.trim()} ${player?.last_name?.trim()} (${
                        player?.gender
                      })`}
                    </span>
                    <span class="block text-xs text-gray-600 [overflow-wrap:anywhere] md:hidden">
                      {player?.team_name}
                    </span>
                  </span>
                  <span class="hidden w-48 text-gray-600 [overflow-wrap:anywhere] md:block">
                    {player?.team_name}
                  </span>
                  <span class="w-12 text-right font-display text-lg font-extrabold tabular-nums text-gray-900">
                    <span class="sr-only">{activeTabConfig().label}: </span>
                    {player?.[activeTabConfig().field] ?? 0}
                  </span>
                  <Show when={player?.slug} fallback={<span class="w-5" />}>
                    <Icon
                      path={chevronRight}
                      class="h-5 w-5 text-gray-500"
                      aria-hidden="true"
                    />
                  </Show>
                </PlayerLink>
              </div>
            )}
          </For>
        </div>
        <Show
          when={tournamentLeaderboardQuery.isSuccess && rows().length === 0}
        >
          <EmptyState title="No Players To Show" />
        </Show>
      </Show>
    </Show>
  );
};

export default TournamentStandings;
