import { A, useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chevronRight, star, trophy } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Show } from "solid-js";

import { dayYear, shortDate } from "../../homeTones";
import { useRestoreScroll } from "../../playerLinks";
import {
  fetchTeamBySlug,
  fetchTournamentBySlug,
  fetchTournamentTeamBySlugV2,
  fetchTournamentTeamPointsBySlugV2,
  removeFromRoster,
  updatePlayerRegistration
} from "../../queries";
import { Bar, Loading, PageHeaderSkeleton } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { chip } from "../../ui";
import {
  getTournamentBreadcrumbName,
  ifTodayInBetweenDates,
  latestDate,
  tournamentCrumb
} from "../../utils";
import Info from "../alerts/Info";
import Warning from "../alerts/Warning";
import Breadcrumbs from "../Breadcrumbs";
import ErrorPopover from "../popover/ErrorPopover";
import SuccessPopover from "../popover/SuccessPopover";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import FetchNotFound from "../ui/FetchNotFound";
import TeamLogo from "../ui/TeamLogo";
import Registration from "./Registration";

const countOf = list => (list ? ` (${list.length})` : "");

const guidelineDay = day =>
  day?.slice(0, 4) === String(new Date().getFullYear())
    ? shortDate(day)
    : dayYear(day);

const Roster = () => {
  let successPopoverRef, errorPopoverRef;
  const [editStatus, setEditStatus] = createSignal("");

  const queryClient = useQueryClient();

  const params = useParams();
  const [store, { authPending }] = useStore();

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
    () => fetchTournamentTeamBySlugV2(params.tournament_slug, params.team_slug)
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
      )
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

  createEffect(function onMutationComplete() {
    if (updateRegistrationMutation.isSuccess) {
      setEditStatus("Successfully edited registration");
      successPopoverRef.showPopover();
    }
    if (updateRegistrationMutation.isError) {
      setEditStatus("Editing registration failed");
      errorPopoverRef.showPopover();
    }
  });

  const currentUserIsTeamAdmin = () =>
    teamQuery.data?.admins.filter(user => user.id === store.data.id).length ==
    1;

  useRestoreScroll(() => rosterQuery.isSuccess);

  const rosterFrom = () => ({
    label: `${tournamentQuery.data?.event?.title} · ${teamQuery.data?.name} roster`,
    tournamentSlug: params.tournament_slug
  });

  const isPlayer = registration => registration?.is_playing;

  const players = () => rosterQuery.data?.filter(reg => isPlayer(reg));
  const nonPlayers = () => rosterQuery.data?.filter(reg => !isPlayer(reg));

  const isPlayerRegInProgress = () => {
    return ifTodayInBetweenDates(
      tournamentQuery.data?.event?.player_registration_start_date,
      latestDate(
        tournamentQuery.data?.event?.player_late_penalty_end_date,
        tournamentQuery.data?.event?.player_registration_end_date
      )
    );
  };

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={
        <Loading label="Loading tournament">
          <PageHeaderSkeleton breadcrumbs title={false} />
          <Bar class="mb-2 h-[178px] w-full !rounded-2xl md:h-[166px]" />
          <Bar class="mb-6 h-14 w-full" />
          <Bar class="h-40 w-full !rounded-2xl" />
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

        <div class="my-2 flex items-center gap-4 rounded-2xl border border-gray-200 bg-white p-4 md:gap-5 md:p-5">
          <TeamLogo
            team={teamQuery.data}
            ring="ring-field-indigo-500"
            class="!h-16 !w-16 !text-xl md:!h-24 md:!w-24 md:!text-3xl"
          />
          <div class="min-w-0">
            <h1 class="font-display text-2xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
              {teamQuery.data?.name}
              <Dot tone="saffron" />
            </h1>
            <p class="mt-1 text-gray-600">
              {[teamQuery.data?.city, teamQuery.data?.state_ut]
                .filter(Boolean)
                .join(", ")}
            </p>
            <div class="mt-2 flex flex-wrap items-center gap-2">
              <Show when={teamQuery.data?.category}>
                <span
                  class={clsx(chip, "bg-field-indigo-50 text-field-indigo-700")}
                >
                  {teamQuery.data?.category}
                </span>
              </Show>
              <span
                class={clsx(
                  chip,
                  "bg-field-marigold-50 text-field-marigold-700"
                )}
              >
                <span class="sr-only">Points </span>
                <Icon path={star} class="h-4 w-4" aria-hidden="true" />
                <Show
                  when={rosterPointsQuery.isInitialLoading}
                  fallback={rosterPointsQuery.data?.points || 0}
                >
                  <Bar class="inline-block h-4 w-8 !bg-field-marigold-500" />
                </Show>
              </span>
              <A
                href={`/team/${params.team_slug}`}
                class="inline-flex min-h-[44px] items-center gap-1 rounded-xl px-3 text-sm font-bold text-field-indigo-500 hover:bg-field-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
              >
                View team profile
                <span class="sr-only"> for {teamQuery.data?.name}</span>
                <Icon class="h-4 w-4" path={chevronRight} aria-hidden="true" />
              </A>
            </div>
          </div>
        </div>

        <div class="mx-auto mb-2 mt-2 w-full">
          <Show
            when={isPlayerRegInProgress()}
            fallback={
              <Show when={tournamentQuery.isSuccess}>
                <Warning>Rostering is closed.</Warning>
              </Show>
            }
          >
            <details class="w-full select-none rounded-2xl bg-field-marigold-50 p-4 text-field-marigold-700 hover:cursor-pointer">
              <summary class="font-display text-base font-bold">
                Rostering guidelines
              </summary>
              <div class="mt-2 space-y-2 text-sm">
                <ul class="list-inside list-disc space-y-1">
                  <li>
                    <span>Rostering is open from </span>
                    <span class="inline-flex font-medium">
                      {guidelineDay(
                        tournamentQuery.data?.event
                          ?.player_registration_start_date
                      )}
                    </span>{" "}
                    to{" "}
                    <span class="inline-flex font-medium">
                      {guidelineDay(
                        tournamentQuery.data?.event
                          ?.player_registration_end_date
                      )}
                    </span>
                  </li>
                  <li>
                    <span class="font-semibold">Male matching</span> players:{" "}
                    <DisplayRosterLimit
                      min={
                        tournamentQuery.data?.event?.series
                          ?.event_min_players_male
                      }
                      max={
                        tournamentQuery.data?.event?.series
                          ?.event_max_players_male
                      }
                    />
                  </li>
                  <li>
                    <span class="font-semibold">Female matching</span> players:{" "}
                    <DisplayRosterLimit
                      min={
                        tournamentQuery.data?.event?.series
                          ?.event_min_players_female
                      }
                      max={
                        tournamentQuery.data?.event?.series
                          ?.event_max_players_female
                      }
                    />
                  </li>
                  <li>
                    <span class="font-semibold">Total</span> players:{" "}
                    <DisplayRosterLimit
                      min={
                        tournamentQuery.data?.event?.series
                          ?.event_min_players_total
                      }
                      max={
                        tournamentQuery.data?.event?.series
                          ?.event_max_players_total
                      }
                    />
                  </li>
                </ul>
              </div>
            </details>
            <Show />
          </Show>
        </div>

        <div class="mx-auto max-w-screen-md">
          <div class="mt-6">
            <h2 class="mb-3 font-display text-xl font-extrabold text-gray-900">
              Add to roster
            </h2>
            <Show
              when={store.loggedIn && currentUserIsTeamAdmin()}
              fallback={
                <Show
                  when={isPlayerRegInProgress()}
                  fallback={<Info text="Player registration is closed." />}
                >
                  <Show
                    when={!authPending()}
                    fallback={
                      <Loading label="Loading sign-in status">
                        <Bar class="h-10 w-full" />
                      </Loading>
                    }
                  >
                    <Show
                      when={store.loggedIn}
                      fallback={
                        <p class="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-field-indigo-50 p-4 text-sm text-field-indigo-700">
                          Sign in to manage the roster.
                          <Button
                            size="sm"
                            href={`/login?redirect=/tournament/${params.tournament_slug}/team/${params.team_slug}/roster`}
                          >
                            Sign in
                          </Button>
                        </p>
                      }
                    >
                      <Info text="Only a team admin can manage the roster." />
                    </Show>
                  </Show>
                </Show>
              }
            >
              <p class="rounded-2xl bg-field-indigo-50 p-4 text-sm text-field-indigo-700">
                Rostering has moved:{" "}
                <A
                  href={`/tournament/${params.tournament_slug}/team/${params.team_slug}/registration`}
                  class="inline-flex min-h-[44px] items-center rounded-lg font-bold underline focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                >
                  open the team's registration page
                </A>
              </p>
            </Show>
          </div>
          <div class="mt-4">
            <h2 class="font-display text-xl font-extrabold text-gray-900">
              Current roster
            </h2>
            <h3 class="my-3 font-display text-lg font-bold text-gray-900">
              Players{countOf(players())}
            </h3>
            <Show
              when={players()?.length !== 0}
              fallback={<Info text="No players yet" />}
            >
              <Card class="w-full divide-y divide-gray-100 !p-1">
                <For each={players()}>
                  {registration => (
                    <Registration
                      from={rosterFrom()}
                      registration={registration}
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
                  )}
                </For>
              </Card>
            </Show>
            <h3 class="mb-3 mt-8 font-display text-lg font-bold text-gray-900">
              Non-players{countOf(nonPlayers())}
            </h3>
            <Show
              when={nonPlayers()?.length !== 0}
              fallback={<Info text="No non-players yet" />}
            >
              <Card class="w-full divide-y divide-gray-100 !p-1">
                <For each={nonPlayers()}>
                  {registration => (
                    <Registration
                      from={rosterFrom()}
                      registration={registration}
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
                  )}
                </For>
              </Card>
            </Show>
          </div>
        </div>
        <SuccessPopover ref={successPopoverRef}>
          <span class="font-medium">{editStatus()}</span>
        </SuccessPopover>

        <ErrorPopover ref={errorPopoverRef}>
          <span class="font-medium">{editStatus()}</span>
        </ErrorPopover>
      </Show>
    </Show>
  );
};

const DisplayRosterLimit = props => (
  <Show
    when={props.min === 0 && props.max === 0}
    fallback={
      <>
        <span>
          {props.min}
          (min)
        </span>
        <span> - </span>
        <span>
          {props.max}
          (max)
        </span>
      </>
    }
  >
    <span>0 (Not eligible)</span>
  </Show>
);

export default Roster;
