import { A, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { chevronRight } from "solid-heroicons/solid";
import { trophy } from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  on,
  onCleanup,
  Show
} from "solid-js";

import { matchCardColors, matchCardColorToBorderColorMap } from "../colors";
import { createFollowing } from "../following";
import { istWallNow } from "../homeTones";
import { powerRankingPending } from "../powerRating";
import {
  fetchBracketsBySlug,
  fetchCrossPoolBySlug,
  fetchMatchesBySlug,
  fetchPoolsBySlug,
  fetchPositionPoolsBySlug,
  fetchSwissRoundsBySlug,
  fetchTournamentBySlug
} from "../queries";
import { useStableQuery, useTournamentStatus } from "../queryData";
import { SeedProvider } from "../seedContext";
import { destination, hasLaterStage, ordinal, routes } from "../seedSource";
import { TournamentPageSkeleton } from "../skeletons/Tournament";
import { pickStage, stageStatus as stageMark } from "../stageMarks";
import { createLiveOptions } from "../tournamentStats";
import { chip, chipTone, isLive, matchWrap, table } from "../ui";
import { getTournamentBreadcrumbName } from "../utils";
import { getMatchCardColor } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import MatchCard from "./match/MatchCard";
import PartnerRow from "./partners/PartnerRow";
import FormulaColumns from "./power-ranking/FormulaColumns";
import { ratingDecimals, tieReason } from "./power-ranking/formulaColumns.mjs";
import PowerBreakdown from "./power-ranking/PowerBreakdown";
import PillTabs from "./tabs/PillTabs";
import VerticalTabs from "./tabs/VerticalTabs";
import BracketView from "./tournament/BracketView";
import Dot from "./ui/Dot";
import EmptyState from "./ui/EmptyState";
import FetchNotFound from "./ui/FetchNotFound";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
import StaleChip from "./ui/StaleChip";
import TeamLogo from "./ui/TeamLogo";

const SectionTitle = props => (
  <h2 class="mb-3 mt-2 font-display text-xl font-extrabold text-gray-900 [overflow-wrap:anywhere]">
    {props.children}
    <Dot tone="saffron" />
  </h2>
);

const SubTitle = props => (
  <h2 class="mb-2 mt-5 font-display text-base font-bold text-gray-900">
    {props.children}
  </h2>
);

const MatchesTitle = props => (
  <h3 class="mb-3 font-display text-base font-bold text-gray-900">
    {props.children}
  </h3>
);

const stageTone = dest =>
  !dest
    ? "gray"
    : dest.stage === "bracket" && dest.top
      ? "green"
      : dest.stage === "cross"
        ? "marigold"
        : "peacock";

// Final: solid tint. Provisional: a lighter tint with a dashed outline.
const chipByTone = {
  green: chipTone.green,
  marigold: chipTone.live,
  peacock: chipTone.upcoming,
  gray: chipTone.done
};

const provisionalChipByTone = {
  green:
    "border border-dashed border-field-green-700 bg-field-green-50/40 text-field-green-700",
  marigold:
    "border border-dashed border-field-marigold-700 bg-field-marigold-50/40 text-field-marigold-700",
  peacock:
    "border border-dashed border-field-peacock-700 bg-field-peacock-50/40 text-field-peacock-700",
  gray: "border border-dashed border-gray-500 bg-gray-50/40 text-gray-600"
};

// Rank cells are tinted only once the pool is done.
const rankCellByTone = {
  green: "bg-field-green-50 font-bold text-field-green-700",
  marigold: "bg-field-marigold-50 font-bold text-field-marigold-700",
  peacock: "bg-field-peacock-50 font-bold text-field-peacock-700",
  gray: "bg-gray-100 font-bold text-gray-600"
};

const dotByTone = {
  green: "bg-field-green-500",
  marigold: "bg-field-marigold-500",
  peacock: "bg-field-peacock-500",
  gray: "bg-gray-400"
};

const rankRange = r =>
  r.first === r.last
    ? ordinal(r.first)
    : `${ordinal(r.first)}–${ordinal(r.last)}`;

// "Continues to" once the group is done, "In line for" (lighter) until then.
const ContinuesTo = props => (
  <Show when={props.routes.length > 0}>
    <div
      class="my-3 flex flex-wrap items-center gap-2"
      data-testid="continues-to"
    >
      <span class="text-xs font-bold text-gray-600">
        {props.complete ? "Continues to" : "In line for"}
      </span>
      <For each={props.routes}>
        {r => (
          <span
            class={`${chip} ${
              (props.complete ? chipByTone : provisionalChipByTone)[
                stageTone(r.dest)
              ]
            }`}
          >
            <Show when={props.routes.length > 1}>
              <span
                aria-hidden="true"
                class={`h-2 w-2 flex-none rounded-full ${
                  dotByTone[stageTone(r.dest)]
                }`}
              />
            </Show>
            {rankRange(r)} → {r.dest?.label ?? "Finishes here"}
          </span>
        )}
      </For>
    </div>
  </Show>
);

// ✓ once every match of the stage is final, LIVE while one is being played.
const StageMark = props => (
  <Show when={props.status}>
    <Show
      when={props.status === "live"}
      fallback={
        <>
          <span aria-hidden="true" class="ml-1.5">
            ✓
          </span>
          <span class="sr-only"> complete</span>
        </>
      }
    >
      <span class="ml-1.5 inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider">
        <span
          aria-hidden="true"
          class="live-red h-1.5 w-1.5 rounded-full bg-current"
        />
        Live
      </span>
    </Show>
  </Show>
);

const STAGE_OF = {
  swiss: m => m.swiss_round,
  pools: m => m.pool,
  "cross-pool": m => m.cross_pool,
  brackets: m => m.bracket || m.position_pool
};

const TournamentStandingsPage = () => {
  const params = useParams();
  const [teamsMap, setTeamsMap] = createSignal({});
  const [poolsMap, setPoolsMap] = createSignal({});
  const [positionPoolsMap, setPositionPoolsMap] = createSignal({});
  const [activeStage, setActiveStage] = createSignal(null);
  const [activeSwissGroup, setActiveSwissGroup] = createSignal(null);
  const [activeBracketTab, setActiveBracketTab] = createSignal(null);

  const status = useTournamentStatus(() => params.slug);
  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug),
    createLiveOptions(status)
  );
  const rawMatchesQuery = createQuery(
    () => ["matches", params.slug],
    () => fetchMatchesBySlug(params.slug),
    createLiveOptions(status)
  );
  const matchesQuery = useStableQuery(rawMatchesQuery, () => [
    "matches",
    params.slug
  ]);
  const poolsQuery = createQuery(
    () => ["pools", params.slug],
    () => fetchPoolsBySlug(params.slug),
    createLiveOptions(status)
  );
  const crossPoolQuery = createQuery(
    () => ["cross-pool", params.slug],
    () => fetchCrossPoolBySlug(params.slug),
    createLiveOptions(status)
  );
  const bracketQuery = createQuery(
    () => ["brackets", params.slug],
    () => fetchBracketsBySlug(params.slug),
    createLiveOptions(status)
  );
  const postionPoolsQuery = createQuery(
    () => ["position-pools", params.slug],
    () => fetchPositionPoolsBySlug(params.slug),
    createLiveOptions(status)
  );
  const swissRoundsQuery = createQuery(
    () => ["swiss-rounds", params.slug],
    () => fetchSwissRoundsBySlug(params.slug),
    createLiveOptions(status)
  );

  createEffect(() => {
    if (tournamentQuery.status === "success" && !tournamentQuery.data.message) {
      let newTeamsMap = {};
      tournamentQuery.data?.teams.map(team => {
        newTeamsMap[team.id] = team;
      });
      setTeamsMap(newTeamsMap);
    }
  });

  createEffect(() => {
    if (poolsQuery.status === "success") {
      let newPoolsMap = {};
      poolsQuery.data.map(pool => {
        let results = pool.results;
        Object.keys(results).map(
          team_id => (results[team_id]["team_id"] = team_id)
        );
        results = Object.values(results);
        results.sort((a, b) => parseInt(a.rank) - parseInt(b.rank));

        const seeds_in_pool = Object.keys(pool.initial_seeding).sort(
          (a, b) => parseInt(a) - parseInt(b)
        );

        results.map((result, i) => (result["seed"] = seeds_in_pool[i]));

        newPoolsMap[pool.name] = results;
      });

      setPoolsMap(newPoolsMap);
    }
  });

  createEffect(() => {
    if (postionPoolsQuery.status === "success") {
      let newPoolsMap = {};
      postionPoolsQuery.data.map(pool => {
        let results = pool.results;
        Object.keys(results).map(
          team_id => (results[team_id]["team_id"] = team_id)
        );
        results = Object.values(results);
        results.sort((a, b) => parseInt(a.rank) - parseInt(b.rank));

        const seeds_in_pool = Object.keys(pool.initial_seeding).sort(
          (a, b) => parseInt(a) - parseInt(b)
        );

        results.map((result, i) => (result["seed"] = seeds_in_pool[i]));

        newPoolsMap[pool.name] = results;
      });

      setPositionPoolsMap(newPoolsMap);
    }
  });

  const allQueriesSettled = () =>
    swissRoundsQuery.isSuccess &&
    poolsQuery.isSuccess &&
    crossPoolQuery.isSuccess &&
    bracketQuery.isSuccess &&
    matchesQuery.isSuccess;

  // LIVE reads the clock, so tick once a minute while the tournament is live.
  const [now, setNow] = createSignal(istWallNow());
  createEffect(() => {
    if (tournamentQuery.data?.status !== "LIV") return;
    setNow(istWallNow());
    const timer = setInterval(() => setNow(istWallNow()), 60_000);
    onCleanup(() => clearInterval(timer));
  });

  const stageGames = id =>
    (Array.isArray(matchesQuery.data) ? matchesQuery.data : []).filter(
      STAGE_OF[id]
    );

  // Off the tick when live; otherwise the clock at each re-read (e.g. a refetch).
  const stageStatus = id =>
    stageMark(
      stageGames(id),
      tournamentQuery.data?.status === "LIV" ? now() : istWallNow()
    );

  const stageTabs = createMemo(() => {
    const tabs = [];
    const add = (id, label) =>
      tabs.push({
        id,
        label: (
          <>
            {label}
            <StageMark status={stageStatus(id)} />
          </>
        )
      });
    if (swissRoundsQuery.data?.length > 0) add("swiss", "Swiss");
    if (poolsQuery.data?.length > 0)
      add(
        "pools",
        poolsQuery.data.every(pool => pool.ranking === "PWR")
          ? "Power Ranking"
          : "Pools"
      );
    if (stageGames("cross-pool").length > 0) add("cross-pool", "Cross Pool");
    if (bracketQuery.data?.length > 0) add("brackets", "Brackets");
    if (tournamentQuery.data?.status === "COM")
      tabs.push({ id: "final", label: "Final placings" });
    return tabs;
  });

  const inferActiveStage = () => {
    // Select the most advanced stage that has actual progress
    // Priority (highest to lowest): brackets > cross-pool > pools > swiss

    // Brackets: check if any bracket has been generated (initial_seeding with valid team ids)
    if (bracketQuery.data?.length > 0) {
      const anyGenerated = bracketQuery.data.some(
        b =>
          Object.keys(b.initial_seeding || {}).length > 0 &&
          b.initial_seeding[Object.keys(b.initial_seeding)[0]] > 0
      );
      if (anyGenerated) return "brackets";
    }

    // Cross Pool: has seeding data
    if (
      crossPoolQuery.isSuccess &&
      !crossPoolQuery.data?.message &&
      Object.keys(crossPoolQuery.data?.initial_seeding || {}).length > 0
    ) {
      return "cross-pool";
    }

    // Pools
    if (poolsQuery.data?.length > 0) return "pools";

    // Swiss (default)
    if (swissRoundsQuery.data?.length > 0) return "swiss";

    return null;
  };

  createEffect(() => {
    // Wait for all queries to settle before selecting the default tab
    if (!allQueriesSettled()) return;
    const tabs = stageTabs();
    const next = pickStage(
      activeStage(),
      tabs.map(t => t.id),
      activeStage() === null ? inferActiveStage() : null
    );
    if (next !== activeStage()) setActiveStage(next);
  });

  createEffect(() => {
    if (swissRoundsQuery.data?.length > 0 && activeSwissGroup() === null) {
      setActiveSwissGroup(swissRoundsQuery.data[0].name);
    }
  });

  const swissGroupTabs = createMemo(() => {
    if (!swissRoundsQuery.data) return [];
    return swissRoundsQuery.data.map(sr => ({
      id: sr.name,
      label: `Swiss ${sr.name}`
    }));
  });

  const activeSwissRound = createMemo(() => {
    if (!swissRoundsQuery.data) return null;
    return swissRoundsQuery.data.find(sr => sr.name === activeSwissGroup());
  });

  const bracketAndPoolTabs = createMemo(() => {
    const tabs = [];
    if (bracketQuery.data?.length > 0) {
      const places = name => {
        const m = /^(\d+)\s*[-–]\s*(\d+)/.exec(name);
        return m ? [Number(m[1]), Number(m[2])] : [Infinity, Infinity];
      };
      [...bracketQuery.data]
        .sort((a, b) => {
          const [a1, a2] = places(a.name);
          const [b1, b2] = places(b.name);
          return a1 === b1 ? a2 - b2 || 0 : a1 - b1 || 0;
        })
        .forEach(b => {
          tabs.push({ id: `bracket-${b.name}`, label: `Bracket ${b.name}` });
        });
    }
    Object.keys(positionPoolsMap()).forEach(name => {
      tabs.push({ id: `pool-${name}`, label: `Position Pool ${name}` });
    });
    return tabs;
  });

  const activeBracketData = createMemo(() => {
    const tab = activeBracketTab();
    if (!tab?.startsWith("bracket-") || !bracketQuery.data) return null;
    const name = tab.replace("bracket-", "");
    return bracketQuery.data.find(b => b.name === name);
  });

  const activePoolName = createMemo(() => {
    const tab = activeBracketTab();
    if (!tab?.startsWith("pool-")) return null;
    return tab.replace("pool-", "");
  });

  createEffect(() => {
    const tabs = bracketAndPoolTabs();
    if (tabs.length > 0 && activeBracketTab() === null) {
      setActiveBracketTab(tabs[0].id);
    }
  });

  const unseeded = () => tournamentQuery.data?.seeded === false;
  const following = createFollowing(
    () => params.slug,
    () => tournamentQuery.data
  );

  const poolHasResult = poolName =>
    matchesQuery.data?.some(
      m => m.pool?.name === poolName && m.status === "COM"
    );

  const poolOf = name => poolsQuery.data?.find(p => p.name === name);
  const played = row => row.wins + row.losses + (row.draws ?? 0) > 0;
  // Only a ranked power pool's rows have an exact rating to show.
  const ratingDigits = name =>
    ratingDecimals(
      poolRows(name).map(row =>
        played(row) && poolHasResult(name) ? row.rating_exact : undefined
      )
    );
  // Each exact tie on Power Rating, and the step that settled it.
  const ties = name => {
    const rows = poolRows(name);
    return rows.flatMap((row, i) =>
      row.tie_break && rows[i + 1] && poolHasResult(name)
        ? [
            `${teamsMap()[row.team_id]?.name} is above ${
              teamsMap()[rows[i + 1].team_id]?.name
            } on ${tieReason(row.tie_break, row.lot, rows[i + 1].lot)}.`
          ]
        : []
    );
  };

  const poolGames = name =>
    matchesQuery.data?.filter(m => m.pool?.name === name) ?? [];
  const playedCount = name =>
    poolGames(name).filter(m => m.status === "COM").length;
  const poolComplete = name => {
    const games = poolGames(name);
    return games.length > 0 && games.every(m => m.status === "COM");
  };

  const stagesKnown = () =>
    Array.isArray(matchesQuery.data) && hasLaterStage(matchesQuery.data);

  const poolRoutes = name =>
    stagesKnown() && poolOf(name)
      ? routes(poolOf(name), matchesQuery.data)
      : [];

  // An unseeded pool has no ranks to colour until its first result.
  const poolDestination = (name, seed) =>
    stagesKnown() && (!unseeded() || poolHasResult(name))
      ? { dest: destination(seed, matchesQuery.data) }
      : null;

  const poolRankClass = (name, seed) => {
    const found = poolDestination(name, seed);
    return found && poolComplete(name)
      ? rankCellByTone[stageTone(found.dest)]
      : "";
  };

  const poolRankTitle = (name, seed) => {
    const found = poolDestination(name, seed);
    if (!found) return undefined;
    return `${poolComplete(name) ? "Continues to" : "In line for"} ${
      found.dest?.label ?? "nothing more: finishes here"
    }`;
  };

  // Names what the cell shows: the rank when unseeded, else the seed.
  const poolRankLabel = (name, seed, rank) => {
    const found = poolDestination(name, seed);
    if (!found) return undefined;
    return `${unseeded() || isPowerPool(name) ? `Rank ${rank}` : `Seed ${seed}`}, ${poolComplete(name) ? "continues to" : "in line for"} ${
      found.dest?.label ?? "nothing more"
    }`;
  };

  const isPowerPool = name =>
    poolsQuery.data?.find(pool => pool.name === name)?.ranking === "PWR";
  const poolTitle = name =>
    !isPowerPool(name)
      ? `Pool ${name}`
      : poolsQuery.data.length > 1
        ? `Power Ranking ${name}`
        : "Power Ranking";

  const poolRows = poolName => {
    const rows = poolsMap()[poolName];
    if (!unseeded() || poolHasResult(poolName)) return rows;
    const teams = teamsMap();
    return [...rows].sort((a, b) =>
      (teams[a.team_id]?.name ?? "").localeCompare(teams[b.team_id]?.name ?? "")
    );
  };

  const queries = [
    matchesQuery,
    poolsQuery,
    crossPoolQuery,
    bracketQuery,
    postionPoolsQuery,
    swissRoundsQuery
  ];
  const loadFailed = () => queries.some(q => q.isError);
  const stale = () =>
    queries.filter(q => q.isError).every(q => q.data !== undefined);
  const refetchAll = () =>
    Promise.all(queries.filter(q => q.isError).map(q => q.refetch()));

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={<TournamentPageSkeleton tabs />}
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
          title="Standings"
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
        <StaleChip
          class="mb-4"
          query={rawMatchesQuery}
          live={isLive(
            tournamentQuery.data?.status,
            tournamentQuery.data?.event?.start_date
          )}
        />

        <Show when={loadFailed()}>
          <LoadError
            role="alert"
            class="mb-4"
            message={
              stale()
                ? "Couldn't refresh the standings. Showing the last ones Hub had."
                : "Couldn't load the standings."
            }
            onRetry={refetchAll}
          />
        </Show>

        <Show when={stageTabs().length > 1}>
          <PillTabs
            tabs={stageTabs()}
            activeTab={activeStage}
            onTabChange={setActiveStage}
            align="start"
          />
        </Show>

        <Show
          when={activeStage() === "swiss" && swissRoundsQuery.data?.length > 0}
        >
          <div class="py-2">
            <Show
              when={swissGroupTabs().length > 1}
              fallback={
                <SwissGroupContent
                  swissRound={activeSwissRound()}
                  teamsMap={teamsMap}
                  params={params}
                  matchesQuery={matchesQuery}
                  tournamentType={tournamentQuery.data?.event?.type}
                  seeded={tournamentQuery.data?.seeded}
                  useUCRegistrations={
                    tournamentQuery.data?.use_uc_registrations
                  }
                />
              }
            >
              <VerticalTabs
                tabs={swissGroupTabs()}
                activeTab={activeSwissGroup}
                onTabChange={setActiveSwissGroup}
              >
                <Show when={activeSwissRound()}>
                  <SwissGroupContent
                    swissRound={activeSwissRound()}
                    teamsMap={teamsMap}
                    params={params}
                    matchesQuery={matchesQuery}
                    tournamentType={tournamentQuery.data?.event?.type}
                    seeded={tournamentQuery.data?.seeded}
                    useUCRegistrations={
                      tournamentQuery.data?.use_uc_registrations
                    }
                  />
                </Show>
              </VerticalTabs>
            </Show>
          </div>
        </Show>

        <Show when={activeStage() === "pools" && poolsQuery.data?.length > 0}>
          <div class="py-2">
            <For each={Object.keys(poolsMap())}>
              {poolName => (
                <div class="mb-8">
                  <SectionTitle>{poolTitle(poolName)}</SectionTitle>
                  <Show
                    when={!powerRankingPending(poolOf(poolName))}
                    fallback={
                      <Show when={matchesQuery.isSuccess}>
                        <div
                          class="my-3 rounded-2xl border border-gray-200 bg-white p-4 text-sm text-gray-700"
                          data-testid="power-pending"
                        >
                          <p class="font-semibold text-gray-900">
                            The Power Ranking appears once results link every
                            team.
                          </p>
                          <p class="mt-1">
                            {playedCount(poolName)} of{" "}
                            {poolGames(poolName).length} games completed. Until
                            then, teams that haven't met, directly or through
                            common opponents, can't be compared.
                          </p>
                        </div>
                      </Show>
                    }
                  >
                    <Show
                      when={
                        matchesQuery.isSuccess &&
                        isPowerPool(poolName) &&
                        !poolComplete(poolName)
                      }
                    >
                      <div
                        class="my-3 rounded-2xl border border-dashed border-gray-300 bg-white p-4 text-sm text-gray-700"
                        data-testid="power-provisional"
                      >
                        <p class="font-semibold text-gray-900">
                          Provisional · {playedCount(poolName)} of{" "}
                          {poolGames(poolName).length} games completed
                        </p>
                        <p class="mt-1">
                          Every new result can still move every team's ranking
                          until all Power Ranking Phase games are completed.
                        </p>
                      </div>
                    </Show>
                    <div class={`my-3 ${table.wrap}`}>
                      <table class={table.table}>
                        <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
                          <tr>
                            <th
                              scope="col"
                              class="px-2 py-3 font-semibold md:px-4"
                            >
                              {unseeded() || isPowerPool(poolName)
                                ? "Rank"
                                : "Seed"}
                            </th>
                            <th
                              scope="col"
                              class="px-2 py-3 font-semibold md:px-4"
                            >
                              Team
                            </th>
                            <th
                              scope="col"
                              class="px-2 py-3 font-semibold md:px-4"
                            >
                              W
                            </th>
                            <th
                              scope="col"
                              class="px-2 py-3 font-semibold md:px-4"
                            >
                              L
                            </th>
                            <Show
                              when={isPowerPool(poolName)}
                              fallback={
                                <th
                                  scope="col"
                                  class="px-2 py-3 font-semibold md:px-4"
                                >
                                  GD
                                </th>
                              }
                            >
                              <FormulaColumns head />
                            </Show>
                          </tr>
                        </thead>
                        <tbody class={table.body}>
                          <For each={poolRows(poolName)}>
                            {(result, i) => (
                              <tr class="bg-white">
                                <td
                                  class={`px-2 py-3 md:px-4 ${poolRankClass(
                                    poolName,
                                    result.seed
                                  )}`}
                                  title={poolRankTitle(poolName, result.seed)}
                                  role="cell"
                                  aria-label={poolRankLabel(
                                    poolName,
                                    result.seed,
                                    i() + 1
                                  )}
                                >
                                  {unseeded() || isPowerPool(poolName)
                                    ? poolHasResult(poolName)
                                      ? i() + 1
                                      : ""
                                    : result.seed}
                                </td>
                                <td
                                  class="px-2 py-3 md:px-4"
                                  classList={{
                                    "sm:whitespace-nowrap":
                                      isPowerPool(poolName)
                                  }}
                                >
                                  <A
                                    class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                                    href={`/tournament/${params.slug}/team/${
                                      teamsMap()[result.team_id]?.slug
                                    }`}
                                  >
                                    {teamsMap()[result.team_id]?.name}
                                  </A>
                                </td>
                                <td class="px-2 py-3 md:px-4">{result.wins}</td>
                                <td class="px-2 py-3 md:px-4">
                                  {result.losses}
                                </td>
                                <Show
                                  when={isPowerPool(poolName)}
                                  fallback={
                                    <td class="px-2 py-3 md:px-4">
                                      {parseInt(result["GF"]) -
                                        parseInt(result["GA"])}
                                    </td>
                                  }
                                >
                                  {/* A team without games (a no-show) has no rating: a dash, not 0.00. */}
                                  <FormulaColumns
                                    opp={
                                      played(result)
                                        ? result.opp_rating
                                        : undefined
                                    }
                                    diff={
                                      played(result)
                                        ? result.avg_diff
                                        : undefined
                                    }
                                    rating={
                                      played(result) ? result.rating : undefined
                                    }
                                    exact={result.rating_exact}
                                    digits={ratingDigits(poolName)[i()]}
                                  />
                                </Show>
                              </tr>
                            )}
                          </For>
                        </tbody>
                      </table>
                    </div>
                    <Show when={ties(poolName).length}>
                      <ul
                        class="-mt-1 text-xs text-gray-600"
                        data-testid="power-ties"
                      >
                        <For each={ties(poolName)}>
                          {line => <li>Tied on Power Rating: {line}</li>}
                        </For>
                      </ul>
                    </Show>
                    <Show when={isPowerPool(poolName)}>
                      <PowerBreakdown
                        rows={poolRows(poolName)}
                        matches={poolGames(poolName)}
                        teamName={id => teamsMap()[id]?.name}
                        poolName={poolName}
                        title={poolTitle(poolName)}
                      />
                    </Show>
                  </Show>
                  <ContinuesTo
                    routes={poolRoutes(poolName)}
                    complete={poolComplete(poolName)}
                  />
                  <Show
                    when={isPowerPool(poolName)}
                    fallback={
                      <p
                        class="-mt-1 text-xs text-gray-600"
                        data-testid="pool-note"
                      >
                        Ranked by wins. Teams level on wins are ordered by
                        head-to-head wins, head-to-head goal difference, overall
                        goal difference, head-to-head goals scored, then overall
                        goals scored, restarting among any teams still level.
                      </p>
                    }
                  >
                    <p
                      class="-mt-1 text-xs text-gray-600"
                      data-testid="pool-note"
                    >
                      Ranked by Power Rating = Average Opponent Rating + Average
                      Score Differential, with all team ratings calculated
                      simultaneously. Ratings are compared unrounded; where two
                      round the same, more digits show. An exact tie goes to
                      head-to-head (if all the tied teams have met), win
                      percentage, strength of schedule, average points scored,
                      then a lot drawn when the pool was made. Teams without
                      games go last.{" "}
                      <A
                        href="/power-ranking"
                        class="font-semibold text-field-indigo-500 underline"
                      >
                        How does Power Ranking work?
                      </A>
                    </p>
                  </Show>
                  <Show
                    when={
                      unseeded() &&
                      !poolHasResult(poolName) &&
                      !isPowerPool(poolName)
                    }
                  >
                    <p class="mb-3 text-xs text-gray-500">
                      Ranks appear after the first result.
                    </p>
                  </Show>
                  <Show when={matchesQuery.isSuccess}>
                    <div class="mt-8">
                      <MatchesTitle>{poolTitle(poolName)} matches</MatchesTitle>
                      <div class="stagger">
                        <For
                          each={matchesQuery.data?.filter(
                            m => m.pool && m.pool.name === poolName
                          )}
                        >
                          {match => (
                            <div
                              id={match.id}
                              class={`${matchWrap} ${
                                matchCardColorToBorderColorMap[
                                  getMatchCardColor(match)
                                ]
                              }`}
                            >
                              <MatchCard
                                match={match}
                                tournamentSlug={params.slug}
                                tournamentType={
                                  tournamentQuery.data?.event?.type
                                }
                                seeded={tournamentQuery.data?.seeded}
                                useUCRegistrations={
                                  tournamentQuery.data?.use_uc_registrations
                                }
                                bothTeamsClickable
                                compact
                              />
                            </div>
                          )}
                        </For>
                      </div>
                    </div>
                  </Show>
                </div>
              )}
            </For>
          </div>
        </Show>

        <Show when={activeStage() === "final"}>
          <div class="py-2">
            <SectionTitle>Final placings</SectionTitle>
            <div class={`mt-5 ${table.wrap}`}>
              <table class={table.table}>
                <tbody class={table.body}>
                  <For
                    each={Object.entries(
                      tournamentQuery.data?.current_seeding || {}
                    )}
                  >
                    {([place, team_id]) => (
                      <tr class="bg-white">
                        <th scope="row" class={table.rank}>
                          {place}
                        </th>
                        <td class="px-2 py-3 [overflow-wrap:anywhere]">
                          <TeamLogo class="mr-3" team={teamsMap()[team_id]} />
                          <A
                            class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                            href={`/tournament/${params.slug}/team/${
                              teamsMap()[team_id]?.slug
                            }`}
                          >
                            {teamsMap()[team_id]?.name}
                          </A>
                        </td>
                      </tr>
                    )}
                  </For>
                </tbody>
              </table>
            </div>
          </div>
        </Show>

        <Show
          when={activeStage() === "cross-pool" && !crossPoolQuery.data?.message}
        >
          <div class="py-2">
            <Show
              when={
                Object.keys(crossPoolQuery.data?.initial_seeding || {}).length >
                0
              }
              fallback={
                <EmptyState title="Cross Pool stage in the tournament is not reached yet!" />
              }
            >
              <SubTitle>Initial Standings</SubTitle>
              <div class={`mt-5 ${table.wrap}`}>
                <table class={table.table}>
                  <tbody class={table.body}>
                    <For
                      each={Object.entries(
                        crossPoolQuery.data?.initial_seeding || {}
                      )}
                    >
                      {([rank, team_id]) => (
                        <tr class="bg-white">
                          <th scope="row" class={table.rank}>
                            {rank}
                          </th>
                          <td class="px-2 py-3 [overflow-wrap:anywhere]">
                            <TeamLogo class="mr-3" team={teamsMap()[team_id]} />
                            <A
                              class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                              href={`/tournament/${params.slug}/team/${
                                teamsMap()[team_id]?.slug
                              }`}
                            >
                              {teamsMap()[team_id]?.name}
                            </A>
                          </td>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
              </div>
              <SubTitle>Current Standings</SubTitle>
              <div class={`mt-5 ${table.wrap}`}>
                <table class={table.table}>
                  <tbody class={table.body}>
                    <For
                      each={Object.entries(
                        crossPoolQuery.data?.current_seeding || {}
                      )}
                    >
                      {([rank, team_id]) => (
                        <tr class="bg-white">
                          <th scope="row" class={table.rank}>
                            {rank}
                          </th>
                          <td class="px-2 py-3 [overflow-wrap:anywhere]">
                            <TeamLogo class="mr-3" team={teamsMap()[team_id]} />
                            <A
                              class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                              href={`/tournament/${params.slug}/team/${
                                teamsMap()[team_id]?.slug
                              }`}
                            >
                              {teamsMap()[team_id]?.name}
                            </A>
                          </td>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
              </div>
              <Show when={matchesQuery.isSuccess}>
                <div class="mt-8">
                  <MatchesTitle>Cross Pool matches</MatchesTitle>
                  <div class="stagger">
                    <For
                      each={matchesQuery.data?.filter(
                        m => m.cross_pool?.id === crossPoolQuery.data?.id
                      )}
                    >
                      {match => (
                        <div
                          id={match.id}
                          class={`${matchWrap} ${
                            matchCardColorToBorderColorMap[
                              getMatchCardColor(match)
                            ]
                          }`}
                        >
                          <MatchCard
                            match={match}
                            tournamentSlug={params.slug}
                            tournamentType={tournamentQuery.data?.event?.type}
                            useUCRegistrations={
                              tournamentQuery.data?.use_uc_registrations
                            }
                            bothTeamsClickable
                            compact
                          />
                        </div>
                      )}
                    </For>
                  </div>
                </div>
              </Show>
            </Show>
          </div>
        </Show>

        <Show
          when={activeStage() === "brackets" && bracketQuery.data?.length > 0}
        >
          <div class="py-2">
            <Show
              when={bracketAndPoolTabs().length > 1}
              fallback={
                <>
                  <Show when={activeBracketData()}>
                    <BracketContent
                      bracket={activeBracketData()}
                      teamsMap={teamsMap}
                      params={params}
                      matchesQuery={matchesQuery}
                      followedIds={following.all}
                      adminTeamIds={following.adminTeamIds}
                      tournamentType={tournamentQuery.data?.event?.type}
                      useUCRegistrations={
                        tournamentQuery.data?.use_uc_registrations
                      }
                    />
                  </Show>
                  <Show when={activePoolName()}>
                    <PositionPoolContent
                      poolName={activePoolName()}
                      results={positionPoolsMap()[activePoolName()]}
                      teamsMap={teamsMap}
                      params={params}
                      matchesQuery={matchesQuery}
                      tournamentType={tournamentQuery.data?.event?.type}
                      useUCRegistrations={
                        tournamentQuery.data?.use_uc_registrations
                      }
                    />
                  </Show>
                </>
              }
            >
              <VerticalTabs
                tabs={bracketAndPoolTabs()}
                activeTab={activeBracketTab}
                onTabChange={setActiveBracketTab}
              >
                <Show when={activeBracketData()}>
                  <BracketContent
                    bracket={activeBracketData()}
                    teamsMap={teamsMap}
                    params={params}
                    matchesQuery={matchesQuery}
                    followedIds={following.all}
                    adminTeamIds={following.adminTeamIds}
                    tournamentType={tournamentQuery.data?.event?.type}
                    useUCRegistrations={
                      tournamentQuery.data?.use_uc_registrations
                    }
                  />
                </Show>
                <Show when={activePoolName()}>
                  <PositionPoolContent
                    poolName={activePoolName()}
                    results={positionPoolsMap()[activePoolName()]}
                    teamsMap={teamsMap}
                    params={params}
                    matchesQuery={matchesQuery}
                    tournamentType={tournamentQuery.data?.event?.type}
                    useUCRegistrations={
                      tournamentQuery.data?.use_uc_registrations
                    }
                  />
                </Show>
              </VerticalTabs>
            </Show>
          </div>
        </Show>
      </Show>
    </Show>
  );
};

const SwissGroupContent = props => {
  const allRoundsComplete = () =>
    String(props.swissRound.num_rounds) in
    (props.swissRound.round_results || {});

  const [selectedRound, setSelectedRound] = createSignal(null);

  const displayResults = () => {
    const round = selectedRound();
    if (
      round !== null &&
      props.swissRound.round_results &&
      props.swissRound.round_results[String(round)]
    ) {
      return props.swissRound.round_results[String(round)];
    }
    return props.swissRound.results;
  };

  const groupHasResult = () =>
    props.matchesQuery?.data?.some(
      m => m.swiss_round?.id === props.swissRound.id && m.status === "COM"
    );

  const showRanks = () => props.seeded !== false || groupHasResult();

  const sortedResults = () => {
    const rows = Object.entries(displayResults() || {}).map(
      ([team_id, stats]) => ({ ...stats, team_id })
    );
    if (showRanks()) {
      return rows.sort((a, b) => parseInt(a.rank) - parseInt(b.rank));
    }
    const teams = props.teamsMap();
    return rows.sort((a, b) =>
      (teams[a.team_id]?.name ?? "").localeCompare(teams[b.team_id]?.name ?? "")
    );
  };

  const shownRound = () => selectedRound() ?? Infinity;

  const games = () =>
    (props.matchesQuery?.data ?? []).filter(
      m =>
        m.swiss_round?.id === props.swissRound.id &&
        m.status === "COM" &&
        m.team_1 &&
        m.team_2 &&
        m.sequence_number <= shownRound()
    );

  // A bye is not a match: it is a 0-0 draw, kept in swissRound.byes.
  const byeTeams = () =>
    Object.entries(props.swissRound.byes || {})
      .filter(([round]) => Number(round) <= shownRound())
      .map(([, teamId]) => String(teamId));

  const record = teamId => {
    const rec = { w: 0, l: 0, d: 0 };
    games().forEach(m => {
      const mine = String(m.team_1.id) === String(teamId) ? 1 : 2;
      if (String(m[`team_${mine}`].id) !== String(teamId)) return;
      const [a, b] = [m[`score_team_${mine}`], m[`score_team_${3 - mine}`]];
      rec[a > b ? "w" : a < b ? "l" : "d"] += 1;
    });
    rec.d += byeTeams().filter(id => id === String(teamId)).length;
    return `${rec.w}-${rec.l}-${rec.d}`;
  };

  // First word; "Delhi D." when two teams share it, the full name if still
  // ambiguous.
  const shortName = team => {
    const words = name => (name ?? "").split(/\s+/).filter(Boolean);
    const others = Object.keys(props.swissRound.results || {})
      .filter(id => String(id) !== String(team?.id))
      .map(id => words(props.teamsMap()[id]?.name));
    const [first, second] = words(team?.name);
    const initial = word => word?.[0];
    const clash = others.some(w => w[0] === first);
    if (!clash || !second) return first ?? "";
    const stillClash = others.some(
      w => w[0] === first && initial(w[1]) === initial(second)
    );
    return stillClash
      ? words(team.name).join(" ")
      : `${first} ${initial(second)}.`;
  };

  const lostTo = teamId =>
    games().flatMap(m => {
      const mine = String(m.team_1.id) === String(teamId) ? 1 : 2;
      if (String(m[`team_${mine}`].id) !== String(teamId)) return [];
      return m[`score_team_${mine}`] < m[`score_team_${3 - mine}`]
        ? [m[`team_${3 - mine}`]]
        : [];
    });

  const lostToText = teamId => lostTo(teamId).map(shortName).join(", ");

  // Ranks that go straight to the top bracket sit above a dashed line.
  const cut = () => {
    if (!Array.isArray(props.matchesQuery?.data) || !showRanks()) return null;
    const top = routes(props.swissRound, props.matchesQuery.data)[0];
    return top?.first === 1 && top.dest?.top
      ? { count: top.last, label: top.dest.label }
      : null;
  };

  const swissComplete = () =>
    allRoundsComplete() &&
    (selectedRound() === null ||
      selectedRound() === props.swissRound.num_rounds);

  const completedRounds = () => {
    if (!props.swissRound.round_results) return [];
    return Object.keys(props.swissRound.round_results)
      .map(Number)
      .sort((a, b) => a - b);
  };

  return (
    <div class="mb-6">
      <SectionTitle>Swiss {props.swissRound.name}</SectionTitle>
      <p class="-mt-2 mb-3 text-sm text-gray-600">
        Round {props.swissRound.current_round}/{props.swissRound.num_rounds}
      </p>
      <Show when={completedRounds().length > 0}>
        <div class="mb-4 flex flex-wrap gap-2">
          <For each={completedRounds()}>
            {round => (
              <button
                class={`inline-flex min-h-[44px] items-center rounded-full px-4 text-sm font-bold ${
                  (allRoundsComplete()
                    ? (selectedRound() ?? props.swissRound.num_rounds)
                    : selectedRound()) === round
                    ? "bg-field-indigo-500 text-white"
                    : "border border-gray-200 bg-white text-gray-700 hover:bg-gray-50"
                }`}
                onClick={() => setSelectedRound(round)}
              >
                R{round}
                {allRoundsComplete() &&
                  round === props.swissRound.num_rounds &&
                  " · Final"}
              </button>
            )}
          </For>
          <Show when={!allRoundsComplete()}>
            <button
              class={`inline-flex min-h-[44px] items-center rounded-full px-4 text-sm font-bold ${
                selectedRound() === null
                  ? "bg-field-indigo-500 text-white"
                  : "border border-gray-200 bg-white text-gray-700 hover:bg-gray-50"
              }`}
              onClick={() => setSelectedRound(null)}
            >
              R{props.swissRound.current_round} (Current)
            </button>
          </Show>
        </div>
      </Show>
      <div class={`my-5 ${table.wrap}`}>
        <table class={table.table}>
          <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
            <tr>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                {props.seeded === false ? "Rank" : "Seed"}
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                Team
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                Pts
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                W
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                L
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                D
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                OS
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                GD
              </th>
              <th
                scope="col"
                class="hidden px-2 py-3 font-semibold md:table-cell md:px-4"
              >
                Rec
              </th>
              <th
                scope="col"
                class="hidden px-2 py-3 font-semibold md:table-cell md:px-4"
              >
                Lost to
              </th>
            </tr>
          </thead>
          <tbody class={table.body}>
            <For each={sortedResults()}>
              {(result, i) => (
                <tr
                  class="bg-white"
                  classList={{
                    "[&>td]:border-b-2 [&>td]:border-dashed [&>td]:border-field-green-500":
                      i() === (cut()?.count ?? 0) - 1
                  }}
                >
                  <td class="px-2 py-3 md:px-4">
                    {showRanks() ? result.rank : ""}
                  </td>
                  <td class="px-2 py-3 md:px-4">
                    <A
                      class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                      href={`/tournament/${props.params.slug}/team/${
                        props.teamsMap()[result.team_id]?.slug
                      }`}
                    >
                      {props.teamsMap()[result.team_id]?.name}
                    </A>
                    <span
                      class="mt-1 block text-xs text-gray-600 md:hidden"
                      data-testid="swiss-line"
                    >
                      {record(result.team_id)}
                      {lostToText(result.team_id) &&
                        ` · lost to ${lostToText(result.team_id)}`}
                    </span>
                  </td>
                  <td class="px-2 py-3 md:px-4">
                    {result.wins * 2 + (result.draws || 0)}
                  </td>
                  <td class="px-2 py-3 md:px-4">{result.wins}</td>
                  <td class="px-2 py-3 md:px-4">{result.losses}</td>
                  <td class="px-2 py-3 md:px-4">{result.draws || 0}</td>
                  <td class="px-2 py-3 md:px-4">{result.opp_strength || 0}</td>
                  <td class="px-2 py-3 md:px-4">
                    {parseInt(result["GF"]) - parseInt(result["GA"])}
                  </td>
                  <td
                    class="hidden whitespace-nowrap px-2 py-3 md:table-cell md:px-4"
                    data-testid="swiss-rec"
                  >
                    {record(result.team_id)}
                  </td>
                  <td
                    class="hidden px-2 py-3 md:table-cell md:px-4"
                    data-testid="swiss-lost-to"
                  >
                    <Show when={lostTo(result.team_id).length > 0} fallback="–">
                      <For each={lostTo(result.team_id)}>
                        {(team, n) => (
                          <>
                            {n() > 0 && ", "}
                            <span title={team.name}>{shortName(team)}</span>
                          </>
                        )}
                      </For>
                    </Show>
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <Show when={cut()}>
        {line => (
          <p
            class="-mt-2 mb-3 flex items-center gap-2 text-xs font-semibold text-field-green-700"
            data-testid="swiss-cut"
          >
            <span
              aria-hidden="true"
              class="w-8 border-t-2 border-dashed border-field-green-500"
            />
            {swissComplete() ? "" : "In line for · "}Top {line().count} →{" "}
            {line().label}
          </p>
        )}
      </Show>
      <p class="-mt-2 mb-4 text-xs text-gray-600" data-testid="swiss-note">
        Pts: win 2, draw 1 (a bye counts as a 0–0 draw, 1 point). D: draws. OS:
        opponents' strength, the sum of your opponents' points. GD: goal
        difference. Teams level on points are ordered by head-to-head wins among
        them, then OS, then GD, then goals scored, then a lot drawn when the
        Swiss is set up. Whenever a step splits the tied teams, the order starts
        again among the teams still level.
      </p>
      <Show when={!showRanks()}>
        <p class="mb-3 text-xs text-gray-500">
          Ranks appear after the first result.
        </p>
      </Show>
      <Show when={props.matchesQuery?.isSuccess}>
        <div class="mt-8">
          <MatchesTitle>
            Swiss {props.swissRound.name} — Round{" "}
            {selectedRound() ?? props.swissRound.current_round} Matches
          </MatchesTitle>
          <div class="stagger mt-3">
            <Show
              when={
                props.swissRound.byes &&
                props.swissRound.byes[
                  String(selectedRound() ?? props.swissRound.current_round)
                ]
              }
            >
              {() => {
                const round = () =>
                  selectedRound() ?? props.swissRound.current_round;
                const teamId = () => props.swissRound.byes[String(round())];
                const groupColors = () => {
                  const swissGroups = matchCardColors["swiss_round"];
                  return swissGroups[
                    (props.swissRound.sequence_number - 1) % swissGroups.length
                  ];
                };
                const byeColor = () =>
                  groupColors()[(round() - 1) % groupColors().length];
                return (
                  <div
                    class={`${matchWrap} ${
                      matchCardColorToBorderColorMap[byeColor()]
                    }`}
                  >
                    <div class="flex items-center justify-between">
                      <div class="flex items-center gap-3">
                        <A
                          href={`/tournament/${props.params.slug}/team/${
                            props.teamsMap()[teamId()]?.slug
                          }`}
                          class="inline-flex min-h-[44px] items-center font-semibold text-gray-900"
                        >
                          {props.teamsMap()[teamId()]?.name ||
                            `Team ${teamId()}`}
                        </A>
                      </div>
                      <span class="text-right">
                        <span class="block font-display text-xl font-extrabold text-gray-900">
                          BYE
                        </span>
                        <span class="block text-xs text-gray-600">
                          0–0 draw · 1 pt
                        </span>
                      </span>
                    </div>
                  </div>
                );
              }}
            </Show>
            <For
              each={props.matchesQuery.data?.filter(
                m =>
                  m.swiss_round?.id === props.swissRound.id &&
                  m.sequence_number ===
                    (selectedRound() ?? props.swissRound.current_round)
              )}
            >
              {match => (
                <div
                  id={match.id}
                  class={`${matchWrap} ${
                    matchCardColorToBorderColorMap[getMatchCardColor(match)]
                  }`}
                >
                  <MatchCard
                    match={match}
                    tournamentSlug={props.params.slug}
                    tournamentType={props.tournamentType}
                    seeded={props.seeded}
                    useUCRegistrations={props.useUCRegistrations}
                    bothTeamsClickable
                    compact
                  />
                </div>
              )}
            </For>
          </div>
        </div>
      </Show>
    </div>
  );
};

const BracketContent = props => {
  let cards;
  const [flashed, setFlashed] = createSignal(null);
  const matches = () =>
    props.matchesQuery?.data?.filter(m => m.bracket?.id === props.bracket.id) ??
    [];
  // Open by default for someone who admins a team in this bracket: Submit
  // Score lives in these cards.
  // Applied once: after the user opens or closes it, it stays as they left it.
  let touched = false;
  const adminsHere = createMemo(() =>
    matches().some(m =>
      [m.team_1?.id, m.team_2?.id].some(id =>
        props.adminTeamIds?.().includes(id)
      )
    )
  );
  createEffect(
    on(adminsHere, here => {
      if (here && !touched && cards) cards.open = true;
    })
  );
  // A tile opens "All matches" and brings its card into view.
  const openCard = match => {
    touched = true;
    cards.open = true;
    setFlashed(match.id);
    setTimeout(() => setFlashed(null), 1500);
    queueMicrotask(() =>
      document
        .getElementById(match.id)
        ?.scrollIntoView({ behavior: "smooth", block: "center" })
    );
  };
  return (
    <div>
      <SectionTitle>Bracket {props.bracket.name}</SectionTitle>
      <Show
        when={props.matchesQuery?.isSuccess}
        fallback={
          <Show
            when={props.matchesQuery?.isError}
            fallback={
              <p class="text-sm text-gray-600" role="status">
                Loading the bracket…
              </p>
            }
          >
            <p class="text-sm text-red-700" role="alert">
              Couldn't load the bracket.
            </p>
          </Show>
        }
      >
        <Show
          when={matches().length > 0}
          fallback={<EmptyState title="This Bracket is not generated yet!" />}
        >
          <BracketView
            matches={matches()}
            bracket={props.bracket}
            teamsMap={props.teamsMap}
            slug={props.params.slug}
            followed={props.followedIds?.()}
            onOpen={openCard}
          />
          <details ref={cards} class="group mt-8" data-testid="all-matches">
            <summary
              onClick={() => (touched = true)}
              class="flex min-h-[44px] cursor-pointer list-none items-center gap-2 font-display text-base font-bold text-gray-900 [&::-webkit-details-marker]:hidden"
            >
              <Icon
                path={chevronRight}
                class="h-5 w-5 flex-none text-gray-600 group-open:rotate-90 motion-safe:transition-transform"
              />
              All matches ({matches().length})
              <span class="ml-1 text-xs font-normal text-gray-600">
                Scores, fields and Submit Score
              </span>
            </summary>
            <div class="stagger mt-3">
              <For each={matches()}>
                {match => (
                  <div
                    id={match.id}
                    class={`${matchWrap} ${
                      matchCardColorToBorderColorMap[getMatchCardColor(match)]
                    } ${flashed() === match.id ? "ring-2 ring-field-indigo-500" : ""}`}
                  >
                    <MatchCard
                      match={match}
                      tournamentSlug={props.params.slug}
                      tournamentType={props.tournamentType}
                      useUCRegistrations={props.useUCRegistrations}
                      bothTeamsClickable
                      compact
                    />
                  </div>
                )}
              </For>
            </div>
          </details>
        </Show>
      </Show>
    </div>
  );
};

const PositionPoolContent = props => {
  return (
    <div>
      <SectionTitle>Position Pool {props.poolName}</SectionTitle>
      <div class={`my-3 ${table.wrap}`}>
        <table class={table.table}>
          <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
            <tr>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                Seed
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                Team
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                W
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                L
              </th>
              <th scope="col" class="px-2 py-3 font-semibold md:px-4">
                GD
              </th>
            </tr>
          </thead>
          <tbody class={table.body}>
            <For each={props.results}>
              {result => (
                <tr class="bg-white">
                  <td class="px-2 py-3 md:px-4">{result.seed}</td>
                  <td class="px-2 py-3 md:px-4">
                    <A
                      class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                      href={`/tournament/${props.params.slug}/team/${
                        props.teamsMap()[result.team_id]?.slug
                      }`}
                    >
                      {props.teamsMap()[result.team_id]?.name}
                    </A>
                  </td>
                  <td class="px-2 py-3 md:px-4">{result.wins}</td>
                  <td class="px-2 py-3 md:px-4">{result.losses}</td>
                  <td class="px-2 py-3 md:px-4">
                    {parseInt(result["GF"]) - parseInt(result["GA"])}
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <Show when={props.matchesQuery?.isSuccess}>
        <div class="mt-8">
          <MatchesTitle>Position Pool {props.poolName} matches</MatchesTitle>
          <div class="stagger">
            <For
              each={props.matchesQuery.data?.filter(
                m => m.position_pool && m.position_pool.name === props.poolName
              )}
            >
              {match => (
                <div
                  id={match.id}
                  class={`${matchWrap} ${
                    matchCardColorToBorderColorMap[getMatchCardColor(match)]
                  }`}
                >
                  <MatchCard
                    match={match}
                    tournamentSlug={props.params.slug}
                    tournamentType={props.tournamentType}
                    useUCRegistrations={props.useUCRegistrations}
                    bothTeamsClickable
                    compact
                  />
                </div>
              )}
            </For>
          </div>
        </div>
      </Show>
    </div>
  );
};

const TournamentStandings = () => {
  const params = useParams();
  return (
    <SeedProvider slug={params.slug}>
      <TournamentStandingsPage />
    </SeedProvider>
  );
};

export default TournamentStandings;
