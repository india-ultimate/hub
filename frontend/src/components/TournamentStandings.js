import { A, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { trophy } from "solid-heroicons/solid";
import { createEffect, createMemo, createSignal, For, Show } from "solid-js";

import { matchCardColors, matchCardColorToBorderColorMap } from "../colors";
import {
  fetchBracketsBySlug,
  fetchCrossPoolBySlug,
  fetchMatchesBySlug,
  fetchPoolsBySlug,
  fetchPositionPoolsBySlug,
  fetchSwissRoundsBySlug,
  fetchTournamentBySlug
} from "../queries";
import { useStableQuery } from "../queryData";
import { TournamentPageSkeleton } from "../skeletons/Tournament";
import { isLive, matchWrap, table } from "../ui";
import { getTournamentBreadcrumbName } from "../utils";
import { getMatchCardColor } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import MatchCard from "./match/MatchCard";
import PillTabs from "./tabs/PillTabs";
import VerticalTabs from "./tabs/VerticalTabs";
import Dot from "./ui/Dot";
import EmptyState from "./ui/EmptyState";
import FetchNotFound from "./ui/FetchNotFound";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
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

const TournamentStandings = () => {
  const params = useParams();
  const [teamsMap, setTeamsMap] = createSignal({});
  const [poolsMap, setPoolsMap] = createSignal({});
  const [positionPoolsMap, setPositionPoolsMap] = createSignal({});
  const [activeStage, setActiveStage] = createSignal(null);
  const [activeSwissGroup, setActiveSwissGroup] = createSignal(null);
  const [activeBracketTab, setActiveBracketTab] = createSignal(null);

  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug)
  );
  const rawMatchesQuery = createQuery(
    () => ["matches", params.slug],
    () => fetchMatchesBySlug(params.slug)
  );
  const matchesQuery = useStableQuery(rawMatchesQuery, () => [
    "matches",
    params.slug
  ]);
  const poolsQuery = createQuery(
    () => ["pools", params.slug],
    () => fetchPoolsBySlug(params.slug)
  );
  const crossPoolQuery = createQuery(
    () => ["cross-pool", params.slug],
    () => fetchCrossPoolBySlug(params.slug)
  );
  const bracketQuery = createQuery(
    () => ["brackets", params.slug],
    () => fetchBracketsBySlug(params.slug)
  );
  const postionPoolsQuery = createQuery(
    () => ["position-pools", params.slug],
    () => fetchPositionPoolsBySlug(params.slug)
  );
  const swissRoundsQuery = createQuery(
    () => ["swiss-rounds", params.slug],
    () => fetchSwissRoundsBySlug(params.slug)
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

  const stageTabs = createMemo(() => {
    const tabs = [];
    if (swissRoundsQuery.data?.length > 0)
      tabs.push({ id: "swiss", label: "Swiss" });
    if (poolsQuery.data?.length > 0) tabs.push({ id: "pools", label: "Pools" });
    if (crossPoolQuery.isSuccess && !crossPoolQuery.data?.message)
      tabs.push({ id: "cross-pool", label: "Cross Pool" });
    if (bracketQuery.data?.length > 0)
      tabs.push({ id: "brackets", label: "Brackets" });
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
    if (tabs.length > 0 && activeStage() === null) {
      const inferred = inferActiveStage();
      const match = tabs.find(t => t.id === inferred);
      setActiveStage(match ? match.id : tabs[0].id);
    }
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

  const poolHasResult = poolName =>
    matchesQuery.data?.some(
      m => m.pool?.name === poolName && m.status === "COM"
    );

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
  const refetchAll = () => queries.forEach(q => q.isError && q.refetch());

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={<TournamentPageSkeleton tabs />}
    >
      <Show
        when={!tournamentQuery.data?.message}
        fallback={<FetchNotFound message={tournamentQuery.data.message} />}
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

        <Show when={loadFailed()}>
          <LoadError
            role="alert"
            class="mb-4"
            message="Couldn't load the standings."
            onRetry={refetchAll}
          />
        </Show>

        <PillTabs
          tabs={stageTabs()}
          activeTab={activeStage}
          onTabChange={setActiveStage}
          align="start"
        />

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
                  <SectionTitle>Pool {poolName}</SectionTitle>
                  <div class={`my-3 ${table.wrap}`}>
                    <table class={table.table}>
                      <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
                        <tr>
                          <th
                            scope="col"
                            class="px-2 py-3 font-semibold md:px-4"
                          >
                            {unseeded() ? "Rank" : "Seed"}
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
                          <th
                            scope="col"
                            class="px-2 py-3 font-semibold md:px-4"
                          >
                            GD
                          </th>
                        </tr>
                      </thead>
                      <tbody class={table.body}>
                        <For each={poolRows(poolName)}>
                          {(result, i) => (
                            <tr class="bg-white">
                              <td class="px-2 py-3 md:px-4">
                                {unseeded()
                                  ? poolHasResult(poolName)
                                    ? i() + 1
                                    : ""
                                  : result.seed}
                              </td>
                              <td class="px-2 py-3 md:px-4">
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
                              <td class="px-2 py-3 md:px-4">{result.losses}</td>
                              <td class="px-2 py-3 md:px-4">
                                {parseInt(result["GF"]) -
                                  parseInt(result["GA"])}
                              </td>
                            </tr>
                          )}
                        </For>
                      </tbody>
                    </table>
                  </div>
                  <p
                    class="-mt-1 text-xs text-gray-600"
                    data-testid="pool-note"
                  >
                    Ranked by wins. Teams level on wins are ordered by
                    head-to-head wins, head-to-head goal difference, overall
                    goal difference, head-to-head goals scored, then overall
                    goals scored, restarting among any teams still level.
                  </p>
                  <Show when={unseeded() && !poolHasResult(poolName)}>
                    <p class="mb-3 text-xs text-gray-500">
                      Ranks appear after the first result.
                    </p>
                  </Show>
                  <Show when={matchesQuery.isSuccess}>
                    <div class="mt-8">
                      <MatchesTitle>Pool {poolName} matches</MatchesTitle>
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
            </tr>
          </thead>
          <tbody class={table.body}>
            <For each={sortedResults()}>
              {result => (
                <tr class="bg-white">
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
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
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
  return (
    <div>
      <SectionTitle>Bracket {props.bracket.name}</SectionTitle>
      <Show
        when={
          Object.keys(props.bracket.initial_seeding || {}).length > 0 &&
          props.bracket.initial_seeding[
            Object.keys(props.bracket.initial_seeding)[0]
          ] > 0
        }
        fallback={<EmptyState title="This Bracket is not generated yet!" />}
      >
        <SubTitle>Initial Standings</SubTitle>
        <div class={`mt-5 ${table.wrap}`}>
          <table class={table.table}>
            <tbody class={table.body}>
              <For each={Object.entries(props.bracket.initial_seeding || {})}>
                {([rank, team_id]) => (
                  <tr class="bg-white">
                    <th scope="row" class={table.rank}>
                      {rank}
                    </th>
                    <Show when={team_id > 0}>
                      <td class="px-2 py-3 [overflow-wrap:anywhere]">
                        <TeamLogo
                          class="mr-3"
                          team={props.teamsMap()[team_id]}
                        />
                        <A
                          class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                          href={`/tournament/${props.params.slug}/team/${
                            props.teamsMap()[team_id]?.slug
                          }`}
                        >
                          {props.teamsMap()[team_id]?.name}
                        </A>
                      </td>
                    </Show>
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
              <For each={Object.entries(props.bracket.current_seeding || {})}>
                {([rank, team_id]) => (
                  <tr class="bg-white">
                    <th scope="row" class={table.rank}>
                      {rank}
                    </th>
                    <Show when={team_id > 0}>
                      <td class="px-2 py-3 [overflow-wrap:anywhere]">
                        <TeamLogo
                          class="mr-3"
                          team={props.teamsMap()[team_id]}
                        />
                        <A
                          class="-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline"
                          href={`/tournament/${props.params.slug}/team/${
                            props.teamsMap()[team_id]?.slug
                          }`}
                        >
                          {props.teamsMap()[team_id]?.name}
                        </A>
                      </td>
                    </Show>
                  </tr>
                )}
              </For>
            </tbody>
          </table>
        </div>
        <Show when={props.matchesQuery?.isSuccess}>
          <div class="mt-8">
            <MatchesTitle>Bracket {props.bracket.name} matches</MatchesTitle>
            <div class="stagger">
              <For
                each={props.matchesQuery.data?.filter(
                  m => m.bracket?.id === props.bracket.id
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

export default TournamentStandings;
