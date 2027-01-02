import { A, useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chevronRight, star, trophy } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Show, Suspense } from "solid-js";

import { matchCardColorToBorderColorMap } from "../colors";
import { eligibilityKey } from "../eligibility";
import { matchDay, shortDate } from "../homeTones";
import { powerRankingPending } from "../powerRating";
import {
  fetchPoolsBySlug,
  fetchSwissRoundsBySlug,
  fetchTeamBySlug,
  fetchTeamEligibility,
  fetchTournamentBySlug,
  fetchTournamentTeamBySlug,
  fetchTournamentTeamMatches,
  fetchTournamentTeamPointsBySlugV2,
  removeFromRoster,
  updatePlayerRegistration
} from "../queries";
import { useStableQuery, useTournamentStatus } from "../queryData";
import { SeedProvider } from "../seedContext";
import { Bar, Loading } from "../skeletons/primitives";
import RosterSkeleton from "../skeletons/Roster";
import { TeamPageSkeleton } from "../skeletons/Tournament";
import { TournamentTeamMatches as TournamentTeamMatchesSkeleton } from "../skeletons/TournamentMatch";
import { useStore } from "../store";
import { createLiveOptions } from "../tournamentStats";
import { matchWrap } from "../ui";
import {
  getTournamentBreadcrumbName,
  ifTodayInBetweenDates,
  latestDate,
  tournamentCrumb
} from "../utils";
import Info from "./alerts/Info";
import Breadcrumbs from "./Breadcrumbs";
import RosterReadyBar from "./eligibility/RosterReadyBar";
import MatchCard from "./match/MatchCard";
import PartnerRow from "./partners/PartnerRow";
import Registration from "./roster/Registration";
import UCRegistration from "./roster/UCRegistration";
import PillTabs from "./tabs/PillTabs";
import FollowNote from "./tournament/FollowNote";
import StarButton from "./tournament/StarButton";
import TeamTiles from "./tournament/TeamTiles";
import Card from "./ui/Card";
import Dot from "./ui/Dot";
import EmptyState from "./ui/EmptyState";
import LoadError from "./ui/LoadError";
import TeamLogo from "./ui/TeamLogo";

const RosterSection = props => (
  <Show when={!props.filtered || props.list?.length}>
    <section class="mb-8">
      <h2 class="mb-3 font-display text-xl font-extrabold text-gray-900">
        {props.title}
        {props.list ? ` (${props.list.length})` : ""}
      </h2>
      <Show
        when={props.list?.length !== 0}
        fallback={<Info text={props.empty} />}
      >
        <Card class="divide-y divide-gray-100 !p-1">
          <For each={props.list}>{props.row}</For>
        </Card>
      </Show>
    </section>
  </Show>
);

const TournamentTeamPage = () => {
  const params = useParams();
  const queryClient = useQueryClient();

  const [store] = useStore();

  const [tournamentDates, setTournamentDates] = createSignal([]);
  const [matchesGroupedByDate, setMatchesGroupedByDate] = createSignal({});
  const [doneFetching, setDoneFetching] = createSignal(false);
  const [activeTab, setActiveTab] = createSignal("matches");

  const tournamentQuery = createQuery(
    () => ["tournaments", params.tournament_slug],
    () => fetchTournamentBySlug(params.tournament_slug)
  );
  const teamQuery = createQuery(
    () => ["teams", params.team_slug],
    () => fetchTeamBySlug(params.team_slug)
  );
  const rosterQuery = createQuery(
    () => ["tournament-roster", params.tournament_slug, params.team_slug],
    () =>
      fetchTournamentTeamBySlug(
        params.tournament_slug,
        params.team_slug,
        tournamentQuery.data.use_uc_registrations
      ),
    {
      get enabled() {
        return tournamentQuery.data?.use_uc_registrations !== undefined;
      }
    }
  );
  // Only the team's admins, directors, staff, and the team's own players
  // and their guardians get an answer; anyone else sees the roster as is.
  const readinessQuery = createQuery(
    () => eligibilityKey(params.tournament_slug, params.team_slug),
    () => fetchTeamEligibility(params.tournament_slug, params.team_slug),
    {
      retry: false,
      staleTime: 0,
      refetchOnWindowFocus: true,
      get enabled() {
        return (
          store.loggedIn &&
          tournamentQuery.data?.use_uc_registrations === false &&
          activeTab() === "roster"
        );
      }
    }
  );
  const readiness = () =>
    readinessQuery.isSuccess ? readinessQuery.data : undefined;
  const readinessOf = playerId =>
    readiness()?.team.players.find(p => p.player_id === playerId);
  const [onlyGaps, setOnlyGaps] = createSignal(false);
  // Lets go by itself once nobody needs anything, or the roster would empty.
  const filtering = () => {
    const team = readiness()?.team;
    return onlyGaps() && Boolean(team) && team.ready < team.total;
  };
  const shown = list =>
    filtering() && list
      ? list.filter(r => readinessOf(r.player?.id)?.ready === false)
      : list;

  const rosterPointsQuery = createQuery(
    () => [
      "tournament-roster-points",
      params.tournament_slug,
      params.team_slug
    ],
    () =>
      fetchTournamentTeamPointsBySlugV2(
        params.tournament_slug,
        params.team_slug
      ),
    {
      get enabled() {
        return tournamentQuery.data?.use_uc_registrations === false;
      }
    }
  );
  const rawMatchesQuery = createQuery(
    () => ["team-matches", params.tournament_slug, params.team_slug],
    () => fetchTournamentTeamMatches(params.tournament_slug, params.team_slug),
    createLiveOptions(useTournamentStatus(() => params.tournament_slug))
  );
  const matchesQuery = useStableQuery(rawMatchesQuery, () => [
    "team-matches",
    params.tournament_slug,
    params.team_slug
  ]);

  const poolsQuery = createQuery(
    () => ["pools", params.tournament_slug],
    () => fetchPoolsBySlug(params.tournament_slug)
  );
  const swissQuery = createQuery(
    () => ["swiss-rounds", params.tournament_slug],
    () => fetchSwissRoundsBySlug(params.tournament_slug)
  );

  const teamId = () => teamQuery.data?.id;
  const swissByes = () =>
    (Array.isArray(swissQuery.data) ? swissQuery.data : []).reduce(
      (n, round) =>
        n +
        Object.values(round.byes ?? {}).filter(id => id === teamId()).length,
      0
    );
  // The team's pools and Swiss groups, with its rank once it has played there.
  const groups = () => {
    const played = key =>
      matchesQuery.data?.some(
        m => m[key.kind]?.id === key.id && m.status === "COM"
      );
    const list = (data, kind, label) =>
      (Array.isArray(data) ? data : [])
        .filter(g => g.results?.[teamId()])
        .map(g => ({
          // As the standings title it: one power pool is just "Power Ranking".
          name:
            g.ranking === "PWR"
              ? data.length > 1
                ? `Power Ranking ${g.name}`
                : "Power Ranking"
              : `${label} ${g.name}`,
          rank:
            played({ kind, id: g.id }) && !powerRankingPending(g)
              ? g.results[teamId()].rank
              : null
        }));
    return [
      ...list(poolsQuery.data, "pool", "Pool"),
      ...list(swissQuery.data, "swiss_round", "Swiss")
    ];
  };

  const removeFromRosterMutation = createMutation({
    mutationFn: removeFromRoster,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["tournament-roster"] })
  });

  const updateRegistrationMutation = createMutation({
    mutationFn: updatePlayerRegistration,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["tournament-roster"] })
  });

  const currTeamNo = match => {
    if (match.team_1) {
      return params.team_slug === match.team_1.slug ? 1 : 2;
    }
    return params.team_slug === match.team_2.slug ? 2 : 1;
  };

  const oppTeamNo = match => (currTeamNo(match) === 1 ? 2 : 1);

  const currentUserIsTeamAdmin = () =>
    teamQuery.data?.admins.filter(user => user.id === store.data.id).length ==
    1;

  const isPlayerRegInProgress = () => {
    return ifTodayInBetweenDates(
      tournamentQuery.data?.event?.player_registration_start_date,
      latestDate(
        tournamentQuery.data?.event?.player_late_penalty_end_date,
        tournamentQuery.data?.event?.player_registration_end_date
      )
    );
  };

  const matchOutcomeColor = match => {
    if (match.status === "SCH" || match.status === "YTF") {
      return "blue";
    }
    if (match.status === "COM") {
      const currTeamScore = match[`score_team_${currTeamNo(match)}`];
      const oppTeamScore = match[`score_team_${oppTeamNo(match)}`];

      if (currTeamScore > oppTeamScore) {
        return "green";
      } else if (currTeamScore == oppTeamScore) {
        return "gray";
      } else {
        return "red";
      }
    }
  };

  createEffect(() => {
    if (
      tournamentQuery.status === "success" &&
      !tournamentQuery.data?.message
    ) {
      let dates = [];
      const start = new Date(
        Date.parse(tournamentQuery.data?.event?.start_date)
      );
      const end = new Date(Date.parse(tournamentQuery.data?.event?.end_date));

      // Match times are wall-clock times stored as UTC, so days are too.
      for (let d = start; d <= end; d.setUTCDate(d.getUTCDate() + 1)) {
        dates.push(new Date(d).toISOString().slice(0, 10));
      }

      setTournamentDates(dates);
    }
  });

  createEffect(() => {
    setDoneFetching(false);
    if (matchesQuery.status === "success" && !matchesQuery.data?.message) {
      const teamMatches = matchesQuery.data;
      let groupedMatches = {};

      for (const match of teamMatches) {
        const date = match?.time ? matchDay(match.time) : "tba";
        if (!Object.keys(groupedMatches).includes(date)) {
          groupedMatches[date] = [];
        }
        groupedMatches[date].push(match);
      }

      setMatchesGroupedByDate(groupedMatches);
      setDoneFetching(true);
    }
  });

  const players = () => {
    if (tournamentQuery.data?.use_uc_registrations) {
      return rosterQuery.data?.filter(r => r?.roles?.includes("player"));
    } else {
      return rosterQuery.data?.filter(r => r?.is_playing);
    }
  };

  // A mixed roster can be narrowed to one side; a one-sided team (a school's
  // boys' team at a mixed event) has nothing to narrow.
  const [side, setSide] = createSignal("all-players");
  const mixed = () =>
    tournamentQuery.data?.event?.type === "MXD" &&
    !tournamentQuery.data?.use_uc_registrations &&
    ["F", "M"].every(s => players()?.some(r => r.player?.match_up === s)) &&
    // Someone on neither side would vanish under both filters.
    players()?.every(r => ["F", "M"].includes(r.player?.match_up));
  const onSide = list => {
    const matchUp = { fmp: "F", mmp: "M" }[side()];
    return mixed() && matchUp
      ? list?.filter(r => r.player?.match_up === matchUp)
      : list;
  };

  const nonPlayers = () => {
    if (tournamentQuery.data?.use_uc_registrations) {
      return rosterQuery.data?.filter(
        r =>
          r?.roles?.includes("coach") || r?.roles?.includes("assistant coach")
      );
    } else {
      return rosterQuery.data?.filter(r => !r?.is_playing);
    }
  };

  const dayOf = match =>
    shortDate(new Date(Date.parse(match.time)).toISOString().slice(0, 10));

  const row = registration => (
    <Show
      when={tournamentQuery.data?.use_uc_registrations}
      fallback={
        <Registration
          registration={registration}
          readiness={readinessOf(registration.player?.id)}
          isTeamAdmin={currentUserIsTeamAdmin()}
          canRemovePlayer={
            store.loggedIn &&
            currentUserIsTeamAdmin() &&
            isPlayerRegInProgress()
          }
          canEditPlayer={store.loggedIn && currentUserIsTeamAdmin()}
          removeMutation={removeFromRosterMutation}
          updateMutation={updateRegistrationMutation}
        />
      }
    >
      <UCRegistration registration={registration} />
    </Show>
  );

  return (
    <Show when={!teamQuery.isLoading} fallback={<TeamPageSkeleton />}>
      <Show when={!teamQuery.data?.message}>
        <Breadcrumbs
          icon={trophy}
          pageList={[
            { url: "/tournaments", name: "All Tournaments" },
            {
              url: tournamentQuery.data?.event
                ? tournamentCrumb(tournamentQuery.data)
                : `/tournament/${params.tournament_slug}`,
              name: getTournamentBreadcrumbName(
                tournamentQuery.data?.event?.slug || "",
                tournamentQuery.data?.event?.title
              )
            }
          ]}
        />
        <div class="mb-2 flex items-center gap-4 rounded-2xl border border-gray-200 bg-white p-4 md:gap-5 md:p-5">
          <TeamLogo
            team={teamQuery.data}
            ring="ring-field-indigo-500"
            class="!h-16 !w-16 !text-xl md:!h-24 md:!w-24 md:!text-3xl"
          />
          <div class="min-w-0">
            <h1 class="font-display text-2xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
              <Suspense
                fallback={
                  <Loading quiet class="inline-block">
                    <Bar class="h-2 w-60 !rounded-full" />
                  </Loading>
                }
              >
                {teamQuery.data?.name}
              </Suspense>
              <Dot tone="saffron" />
            </h1>
            <Show when={teamQuery.data}>
              <div class="mt-2 flex flex-wrap items-center gap-2">
                <p
                  data-testid="points"
                  class="inline-flex items-center gap-1 rounded-full bg-field-marigold-50 px-3 py-1 text-sm font-bold text-field-marigold-700"
                >
                  <span class="sr-only">Points </span>
                  <Icon path={star} class="h-4 w-4" aria-hidden="true" />
                  <Show
                    when={
                      tournamentQuery.isLoading ||
                      rosterPointsQuery.isInitialLoading
                    }
                    fallback={rosterPointsQuery.data?.points || 0}
                  >
                    <Bar class="inline-block h-4 w-8 !bg-field-marigold-500" />
                  </Show>
                </p>
                <A
                  href={`/team/${params.team_slug}`}
                  class="inline-flex min-h-[44px] items-center gap-1 rounded-xl px-3 text-sm font-bold text-field-indigo-500 hover:bg-field-indigo-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30"
                >
                  View team profile
                  <span class="sr-only"> for {teamQuery.data.name}</span>
                  <Icon
                    class="h-4 w-4"
                    path={chevronRight}
                    aria-hidden="true"
                  />
                </A>
              </div>
            </Show>
          </div>
          <Show when={teamQuery.data?.id}>
            <StarButton
              slug={params.tournament_slug}
              team={teamQuery.data}
              teamIds={tournamentQuery.data?.teams?.map(team => team.id)}
              class="ml-auto self-start"
            />
          </Show>
        </div>
        <FollowNote
          slug={params.tournament_slug}
          teamIds={tournamentQuery.data?.teams?.map(team => team.id)}
        />
        <Show
          when={
            matchesQuery.isSuccess &&
            Array.isArray(matchesQuery.data) &&
            teamId()
          }
        >
          <TeamTiles
            tournament={tournamentQuery.data}
            teamId={teamId()}
            matches={matchesQuery.data}
            byes={swissByes()}
            groups={groups()}
          />
        </Show>
        <PartnerRow tournament={tournamentQuery.data} class="mb-5 mt-4" />

        <PillTabs
          tabs={[
            { id: "matches", label: "Matches" },
            { id: "roster", label: "Roster" }
          ]}
          activeTab={activeTab}
          onTabChange={setActiveTab}
        />

        <Show when={activeTab() === "matches"}>
          <Show
            when={doneFetching()}
            fallback={
              <Show
                when={matchesQuery.isError}
                fallback={<TournamentTeamMatchesSkeleton />}
              >
                <LoadError
                  role="alert"
                  message="Couldn't load the matches."
                  onRetry={() => matchesQuery.refetch()}
                />
              </Show>
            }
          >
            <Show
              when={Object.keys(matchesGroupedByDate()).length}
              fallback={<EmptyState title="No matches yet" />}
            >
              <For
                each={Object.entries(matchesGroupedByDate()).sort(([a], [b]) =>
                  a.localeCompare(b)
                )}
              >
                {([tournamentDate, matches]) => (
                  <div class="mb-8">
                    <Show
                      when={
                        tournamentDate === "tba" || tournamentDates().length > 1
                      }
                    >
                      <h3 class="mb-3 font-display text-lg font-bold text-gray-900">
                        <Show
                          when={tournamentDate !== "tba"}
                          fallback="Time to be announced"
                        >
                          <Show
                            when={tournamentDates().includes(tournamentDate)}
                            fallback={dayOf(matches[0])}
                          >
                            Day {tournamentDates().indexOf(tournamentDate) + 1}
                          </Show>
                        </Show>
                      </h3>
                    </Show>
                    <div class="stagger" data-testid="day-matches">
                      <For each={matches}>
                        {match => (
                          <div
                            class={clsx(
                              matchWrap,
                              matchCardColorToBorderColorMap[
                                matchOutcomeColor(match)
                              ]
                            )}
                          >
                            <MatchCard
                              match={match}
                              currentTeamNo={currTeamNo(match)}
                              opponentTeamNo={oppTeamNo(match)}
                              tournamentSlug={params.tournament_slug}
                              tournamentType={tournamentQuery.data?.event?.type}
                              seeded={tournamentQuery.data?.seeded}
                              useUCRegistrations={
                                tournamentQuery.data?.use_uc_registrations
                              }
                              imgRingColor={"gray"}
                              matchCardColorOverride={matchOutcomeColor(match)}
                              buttonColor={matchOutcomeColor(match)}
                            />
                          </div>
                        )}
                      </For>
                    </div>
                  </div>
                )}
              </For>
            </Show>
          </Show>
        </Show>

        <Show when={activeTab() === "roster"}>
          <Suspense fallback={<RosterSkeleton />}>
            <Show when={readiness()?.scope === "team" && readiness().team}>
              {team => (
                <RosterReadyBar
                  team={team()}
                  showingGaps={filtering()}
                  onToggle={() => setOnlyGaps(!filtering())}
                />
              )}
            </Show>
            <Show when={mixed()}>
              <PillTabs
                align="start"
                tabs={[
                  { id: "all-players", label: "All" },
                  { id: "fmp", label: "Female matching" },
                  { id: "mmp", label: "Male matching" }
                ]}
                activeTab={side}
                onTabChange={setSide}
              />
            </Show>
            <RosterSection
              title="Players"
              list={shown(onSide(players()))}
              filtered={filtering() || (mixed() && side() !== "all-players")}
              empty="No players yet"
              row={row}
            />
            <RosterSection
              title={
                tournamentQuery.data?.use_uc_registrations
                  ? "Coaches"
                  : "Non-players"
              }
              list={shown(nonPlayers())}
              filtered={filtering()}
              empty={`No ${
                tournamentQuery.data?.use_uc_registrations
                  ? "coaches"
                  : "non-players"
              } yet`}
              row={row}
            />
          </Suspense>
        </Show>
      </Show>
    </Show>
  );
};

const TournamentTeam = () => {
  const params = useParams();
  return (
    <SeedProvider slug={params.tournament_slug}>
      <TournamentTeamPage />
    </SeedProvider>
  );
};

export default TournamentTeam;
