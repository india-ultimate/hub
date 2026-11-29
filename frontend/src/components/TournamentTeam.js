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
import {
  fetchTeamBySlug,
  fetchTournamentBySlug,
  fetchTournamentTeamBySlug,
  fetchTournamentTeamMatches,
  fetchTournamentTeamPointsBySlugV2,
  removeFromRoster,
  updatePlayerRegistration
} from "../queries";
import { Bar, Loading, PageSkeleton } from "../skeletons/primitives";
import RosterSkeleton from "../skeletons/Roster";
import { TournamentTeamMatches as TournamentTeamMatchesSkeleton } from "../skeletons/TournamentMatch";
import { useStore } from "../store";
import {
  getTournamentBreadcrumbName,
  ifTodayInBetweenDates,
  latestDate,
  tournamentCrumb
} from "../utils";
import Info from "./alerts/Info";
import Breadcrumbs from "./Breadcrumbs";
import MatchCard from "./match/MatchCard";
import Registration from "./roster/Registration";
import UCRegistration from "./roster/UCRegistration";
import PillTabs from "./tabs/PillTabs";

const TournamentTeam = () => {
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
  const matchesQuery = createQuery(
    () => ["team-matches", params.tournament_slug, params.team_slug],
    () => fetchTournamentTeamMatches(params.tournament_slug, params.team_slug)
  );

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
        dates.push(new Date(d).getUTCDate());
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
        const date = new Date(Date.parse(match?.time)).getUTCDate().toString();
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

  return (
    <Show when={!teamQuery.isLoading} fallback={<PageSkeleton />}>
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
        <div class="flex justify-center">
          <Show when={teamQuery.data?.image ?? teamQuery.data?.image_url}>
            <img
              class="mr-3 inline-block h-24 w-24 rounded-full p-1 ring-2 ring-blue-600 dark:ring-blue-500"
              src={teamQuery.data?.image ?? teamQuery.data?.image_url}
              alt=""
              width="96"
              height="96"
            />
          </Show>
        </div>
        <h1 class="mt-2 text-center">
          <span class="w-fit bg-gradient-to-r from-blue-500 to-green-500 bg-clip-text text-2xl font-extrabold text-transparent">
            <Suspense
              fallback={
                <Loading quiet class="inline-block">
                  <Bar class="h-2 w-60 !rounded-full" />
                </Loading>
              }
            >
              {teamQuery.data?.name}
            </Suspense>
          </span>
        </h1>
        <Show when={teamQuery.data}>
          <div class="flex justify-center">
            <A
              href={`/team/${params.team_slug}`}
              class="inline-flex min-h-[44px] items-center gap-1 rounded-lg px-3 text-sm font-medium text-blue-700 hover:bg-blue-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 active:bg-blue-100"
            >
              View team profile
              <span class="sr-only"> for {teamQuery.data.name}</span>
              <Icon class="h-4 w-4" path={chevronRight} aria-hidden="true" />
            </A>
          </div>
        </Show>
        <div class="my-2 flex w-full justify-center">
          <p class="inline-flex items-center rounded bg-blue-100 p-1.5 text-sm font-semibold text-blue-600 dark:bg-blue-200 dark:text-blue-800">
            <span class="sr-only">Points </span>
            <Icon path={star} class="mr-1 h-4" />
            <Show
              when={
                tournamentQuery.isLoading || rosterPointsQuery.isInitialLoading
              }
              fallback={rosterPointsQuery.data?.points || 0}
            >
              <Bar class="inline-block h-4 w-8 !bg-blue-600" />
            </Show>
          </p>
        </div>

        <PillTabs
          tabs={[
            { id: "matches", label: "Matches" },
            { id: "roster", label: "Roster" }
          ]}
          activeTab={activeTab}
          onTabChange={setActiveTab}
        />

        <Show when={activeTab() === "matches"}>
          <div class="rounded-lg">
            <Show
              when={doneFetching()}
              fallback={<TournamentTeamMatchesSkeleton />}
            >
              <For each={Object.entries(matchesGroupedByDate())}>
                {([tournamentDate, matches]) => (
                  <div class="mb-10">
                    <Show when={tournamentDates().length > 1}>
                      <div class="mb-5 ml-1">
                        <h3 class="text-center text-lg font-bold">
                          Day -{" "}
                          {tournamentDates().indexOf(parseInt(tournamentDate)) +
                            1}
                        </h3>
                      </div>
                    </Show>
                    <For each={matches}>
                      {match => (
                        <div
                          class={clsx(
                            "mb-5 block w-full rounded-lg border bg-white px-1 py-2 shadow dark:bg-gray-800",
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
                )}
              </For>
            </Show>
          </div>
        </Show>

        <Show when={activeTab() === "roster"}>
          <div class="rounded-lg">
            <Suspense fallback={<RosterSkeleton />}>
              <h2 class="my-4 text-xl font-bold underline underline-offset-2">
                Players {`(${players()?.length || "-"})`}
              </h2>
              <Show
                when={players()?.length !== 0}
                fallback={<Info text="No Players in the roster" />}
              >
                <div class="w-full divide-y sm:divide-y-0">
                  <For each={players()}>
                    {registration => (
                      <Show
                        when={tournamentQuery.data?.use_uc_registrations}
                        fallback={
                          <Registration
                            registration={registration}
                            isTeamAdmin={currentUserIsTeamAdmin()}
                            canRemovePlayer={
                              store.loggedIn &&
                              currentUserIsTeamAdmin() &&
                              isPlayerRegInProgress()
                            }
                            canEditPlayer={
                              store.loggedIn && currentUserIsTeamAdmin()
                            }
                            removeMutation={removeFromRosterMutation}
                            updateMutation={updateRegistrationMutation}
                          />
                        }
                      >
                        <UCRegistration registration={registration} />
                      </Show>
                    )}
                  </For>
                </div>
              </Show>
              <h2 class="mb-4 mt-8 text-xl font-bold underline underline-offset-2">
                {tournamentQuery.data?.use_uc_registrations
                  ? "Coaches"
                  : "Non-players"}{" "}
                {`(${nonPlayers()?.length || "-"})`}
              </h2>
              <Show
                when={nonPlayers()?.length !== 0}
                fallback={
                  <Info
                    text={`No ${
                      tournamentQuery.data?.use_uc_registrations
                        ? "Coaches"
                        : "Non-players"
                    } in roster`}
                  />
                }
              >
                <div class="w-full divide-y sm:divide-y-0">
                  <For each={nonPlayers()}>
                    {registration => (
                      <Show
                        when={tournamentQuery.data?.use_uc_registrations}
                        fallback={
                          <Registration
                            registration={registration}
                            isTeamAdmin={currentUserIsTeamAdmin()}
                            canRemovePlayer={
                              store.loggedIn &&
                              currentUserIsTeamAdmin() &&
                              isPlayerRegInProgress()
                            }
                            canEditPlayer={
                              store.loggedIn && currentUserIsTeamAdmin()
                            }
                            removeMutation={removeFromRosterMutation}
                            updateMutation={updateRegistrationMutation}
                          />
                        }
                      >
                        <UCRegistration registration={registration} />
                      </Show>
                    )}
                  </For>
                </div>
              </Show>
            </Suspense>
          </div>
        </Show>
      </Show>
    </Show>
  );
};

export default TournamentTeam;
