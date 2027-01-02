import { useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chevronRight, trophy } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Match, Show, Switch } from "solid-js";

import { playerRoles } from "../../constants";
import { PlayerLink } from "../../playerLinks";
import {
  fetchSeriesBySlug,
  fetchSeriesTeamBySlug,
  fetchTeamSeriesInvitationsSent,
  fetchTeamSeriesRoster,
  fetchUser,
  revokeInvitation
} from "../../queries";
import { Bar, ListSkeleton, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { chip } from "../../ui";
import Info from "../alerts/Info";
import Warning from "../alerts/Warning";
import Breadcrumbs from "../Breadcrumbs";
import PersonAvatar from "../roster/PersonAvatar";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";
import TeamLogo from "../ui/TeamLogo";
import AddToRoster from "./AddToRoster";

function groupInvitationsByPlayerId(invitations) {
  let groupedInvitations = {};

  for (let invitation of invitations) {
    const playerId = invitation.to_player?.id;
    if (!Object.keys(groupedInvitations).includes(playerId)) {
      groupedInvitations[playerId] = [];
    }
    groupedInvitations[playerId].push(invitation);
  }
  // Object.groupBy not widely available yet
  // return Object.groupBy(invitations, invitation => playerId);
  return groupedInvitations;
}

// Mirrors series.models.PLAYING_ROLES: everyone else is staff and does not
// count towards the roster limit.
const PLAYING_ROLES = ["DFLT", "CAP", "SCAP"];
const roleLabel = value => playerRoles.find(r => r.value === value)?.label;

const RosterList = props => (
  <Card as="ul" class="divide-y divide-gray-100 !p-1">
    <For each={props.registrations}>
      {registration => (
        <li>
          <PlayerLink
            slug={registration.player?.slug}
            from={props.from}
            class="flex min-h-[56px] touch-manipulation items-center gap-3 rounded-xl px-3 py-2 transition-colors duration-150 hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            <PersonAvatar
              id={registration.player?.id}
              name={registration.player?.full_name}
            />
            <span class="min-w-0 font-semibold text-gray-900 [overflow-wrap:anywhere]">
              {registration.player?.full_name}
              <Show when={registration.player?.match_up}>
                {` (${registration.player?.match_up})`}
              </Show>
              <Show when={registration.role && registration.role !== "DFLT"}>
                <span
                  class={clsx(
                    chip,
                    "ml-2 bg-gray-100 align-middle text-gray-700"
                  )}
                >
                  {roleLabel(registration.role)}
                </span>
              </Show>
            </span>
            <Show when={registration.player?.slug}>
              <Icon
                path={chevronRight}
                class="ml-auto h-5 w-5 flex-none text-gray-400"
                aria-hidden="true"
              />
            </Show>
          </PlayerLink>
        </li>
      )}
    </For>
  </Card>
);

const STATUS_TONE = {
  Pending: "bg-field-marigold-50 text-field-marigold-700",
  Declined: "bg-red-50 text-red-700",
  Expired: "bg-gray-100 text-gray-600"
};

const Heading = props => (
  <h2
    id={props.id}
    class="mb-3 font-display text-xl font-extrabold text-gray-900"
  >
    {props.children}
    <Dot tone="saffron" />
  </h2>
);

const SeriesRoster = () => {
  const params = useParams();
  const [store, { authPending }] = useStore();
  const [latestInvitationsPerPlayer, setLatestInvitationsPerPlayer] =
    createSignal([]);
  const [numPendingInvitations, setNumPendingInvitations] =
    createSignal(undefined);

  const seriesQuery = createQuery(
    () => ["series", params.series_slug],
    () => fetchSeriesBySlug(params.series_slug)
  );
  const teamQuery = createQuery(
    () => ["team", params.team_slug],
    () => fetchSeriesTeamBySlug(params.series_slug, params.team_slug)
  );

  const rosterQuery = createQuery(
    () => ["series-roster", params.series_slug, params.team_slug],
    () => fetchTeamSeriesRoster(params.series_slug, params.team_slug)
  );

  const userQuery = createQuery(() => ["me"], fetchUser);

  const players = () =>
    (rosterQuery.data ?? []).filter(r => PLAYING_ROLES.includes(r.role));
  const staff = () =>
    (rosterQuery.data ?? []).filter(r => !PLAYING_ROLES.includes(r.role));

  const rosterInvitationsQuery = createQuery(
    () => ["series-invitations-sent", params.series_slug, params.team_slug],
    () => fetchTeamSeriesInvitationsSent(params.series_slug, params.team_slug)
  );

  createEffect(() => {
    if (rosterInvitationsQuery.isSuccess) {
      const grouped = groupInvitationsByPlayerId(rosterInvitationsQuery.data);
      let latestInvitations = [];
      let pendingInvitations = 0;

      for (let [_, invitations] of Object.entries(grouped)) {
        let latestTimeStamp = new Date(Date.parse(invitations[0].created_at));
        let latestInvitationIdx = 0;

        for (const [idx, invitation] of invitations.entries()) {
          const timestamp = new Date(Date.parse(invitation.created_at));
          if (timestamp > latestTimeStamp) {
            latestTimeStamp = timestamp;
            latestInvitationIdx = idx;
          }
        }

        latestInvitations.push(invitations[latestInvitationIdx]);
        if (invitations[latestInvitationIdx].status === "Pending") {
          pendingInvitations++;
        }
      }

      setLatestInvitationsPerPlayer(latestInvitations);
      setNumPendingInvitations(pendingInvitations);
    }
  });

  const rosterFrom = () => ({
    label: `${seriesQuery.data?.name} · ${teamQuery.data?.name}`
  });

  const currentUserIsTeamAdmin = () =>
    teamQuery.data?.admins.map(user => user.id).includes(userQuery.data?.id);

  const queryClient = useQueryClient();

  const revokeInvitationMutation = createMutation({
    mutationFn: revokeInvitation,
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: [
          "series-invitations-sent",
          params.series_slug,
          params.team_slug
        ]
      })
  });

  return (
    <Switch>
      <Match when={seriesQuery.isLoading || teamQuery.isLoading}>
        <Loading label="Loading roster">
          <div class="mb-5 flex items-center space-x-1 md:space-x-3">
            <Bar class="h-[30px] w-32 !rounded-full" />
            <Bar class="h-4 w-24" />
          </div>
          <Bar class="my-2 h-[136px] w-full !rounded-2xl" />
          <Bar class="h-20 w-full !rounded-2xl" />
          <ListSkeleton rows={5} />
        </Loading>
      </Match>
      <Match when={seriesQuery.isError}>
        <div class="space-y-3">
          <LoadError
            illustrated
            role="alert"
            message="Couldn't load this series."
            onRetry={() => seriesQuery.refetch()}
          />
          <Button href="/series" variant="ghost" size="sm">
            Back to series
          </Button>
        </div>
      </Match>
      <Match when={seriesQuery.isSuccess}>
        <div class="mx-auto max-w-screen-md">
          <Breadcrumbs
            icon={trophy}
            pageList={[
              { url: "/series", name: "All Series" },
              {
                url: `/series/${params.series_slug}`,
                name: seriesQuery.data?.name || ""
              },
              { name: teamQuery.data?.name }
            ]}
          />

          <Card class="mb-4 flex items-center gap-4 md:gap-5">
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
              <div class="mt-2 flex flex-wrap items-center gap-2">
                <Show when={teamQuery.data?.city || teamQuery.data?.state_ut}>
                  <span class="text-sm text-gray-600">
                    {[teamQuery.data?.city, teamQuery.data?.state_ut]
                      .filter(Boolean)
                      .join(", ")}
                  </span>
                </Show>
                <Show when={teamQuery.data?.category}>
                  <span
                    class={clsx(
                      chip,
                      "bg-field-indigo-50 text-field-indigo-700"
                    )}
                  >
                    {teamQuery.data?.category}
                  </span>
                </Show>
              </div>
            </div>
          </Card>

          <Warning>
            <ul>
              <li>
                Players can be added{" "}
                <span class="font-semibold">throughout</span> the season, and{" "}
                <span class="inline-block font-semibold">
                  cannot be removed once added.
                </span>
              </li>
              <li>
                Series roster limit:{" "}
                {seriesQuery.data?.series_roster_max_players}
              </li>
            </ul>
          </Warning>

          <section class="mt-8" aria-labelledby="add-to-roster">
            <Heading id="add-to-roster">Add to roster</Heading>
            <Switch>
              <Match when={authPending()}>
                <Loading quiet label="Loading roster actions">
                  <Bar class="h-10 w-full" />
                </Loading>
              </Match>
              <Match when={!store.loggedIn}>
                <Info text="Sign in to manage the roster." />
              </Match>
              <Match
                when={
                  store.loggedIn &&
                  (!teamQuery.data?.admins || !currentUserIsTeamAdmin())
                }
              >
                <Info text="Only a team admin can manage the roster." />
              </Match>
              <Match when={store.loggedIn && currentUserIsTeamAdmin()}>
                <AddToRoster
                  roster={rosterQuery.data}
                  invitees={latestInvitationsPerPlayer()}
                  seriesSlug={params.series_slug}
                  teamSlug={params.team_slug}
                />
              </Match>
            </Switch>
          </section>

          <section class="mt-8" aria-labelledby="current-roster">
            <Heading id="current-roster">Players ({players().length})</Heading>
            <Show
              when={!rosterQuery.isLoading}
              fallback={
                <Loading quiet label="Loading players">
                  <ListSkeleton rows={5} />
                </Loading>
              }
            >
              <Show
                when={rosterQuery.isSuccess}
                fallback={
                  <LoadError
                    role="alert"
                    message="Couldn't load the roster."
                    onRetry={() => rosterQuery.refetch()}
                  />
                }
              >
                <Show
                  when={players().length !== 0}
                  fallback={<Info text="No players yet" />}
                >
                  <RosterList registrations={players()} from={rosterFrom()} />
                </Show>
              </Show>
            </Show>
          </section>

          <Show when={rosterQuery.isSuccess}>
            <section class="mt-8" aria-labelledby="roster-staff">
              <Heading id="roster-staff">
                Non-players ({staff().length})
              </Heading>
              <Show
                when={staff().length !== 0}
                fallback={<Info text="No non-players yet" />}
              >
                <RosterList registrations={staff()} from={rosterFrom()} />
              </Show>
            </section>
          </Show>

          <Show when={store.loggedIn && currentUserIsTeamAdmin()}>
            <section class="mt-8" aria-labelledby="invited-players">
              <Heading id="invited-players">
                Invited players ({numPendingInvitations() || 0})
              </Heading>

              <Show when={rosterInvitationsQuery.isLoading}>
                <Loading quiet label="Loading invitations">
                  <ListSkeleton rows={2} />
                </Loading>
              </Show>
              <Show
                when={
                  rosterInvitationsQuery.isSuccess &&
                  latestInvitationsPerPlayer()?.length !== 0
                }
                fallback={
                  <Show when={!rosterInvitationsQuery.isLoading}>
                    <Show
                      when={rosterInvitationsQuery.isSuccess}
                      fallback={
                        <LoadError
                          role="alert"
                          message="Couldn't load the invitations."
                          onRetry={() => rosterInvitationsQuery.refetch()}
                        />
                      }
                    >
                      <Info text="No invitations sent yet" />
                    </Show>
                  </Show>
                }
              >
                <Card as="ul" class="divide-y divide-gray-100 !p-1">
                  <For
                    each={latestInvitationsPerPlayer().filter(
                      inv =>
                        !(inv.status === "Accepted" || inv.status === "Revoked")
                    )}
                  >
                    {invitation => (
                      <li class="flex min-h-[56px] flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2">
                        <div class="flex min-w-0 items-center gap-3">
                          <PersonAvatar
                            id={invitation.to_player?.id}
                            name={invitation.to_player?.full_name}
                          />
                          <span class="min-w-0 font-semibold text-gray-900 [overflow-wrap:anywhere]">
                            {invitation.to_player?.full_name}
                            <Show when={invitation.to_player?.match_up}>
                              {` (${invitation.to_player?.match_up})`}
                            </Show>
                          </span>
                        </div>
                        <div class="flex items-center gap-2">
                          <span
                            class={clsx(chip, STATUS_TONE[invitation.status])}
                          >
                            {invitation.status}
                          </span>
                          <Show when={invitation.status === "Pending"}>
                            <Button
                              variant="ghost"
                              size="sm"
                              class="!border-red-200 !text-red-700 hover:!bg-red-50"
                              aria-label={`Revoke invitation for ${invitation.to_player?.full_name}`}
                              onClick={() =>
                                revokeInvitationMutation.mutate({
                                  invitation_id: invitation.id
                                })
                              }
                            >
                              Revoke
                            </Button>
                          </Show>
                        </div>
                      </li>
                    )}
                  </For>
                </Card>
              </Show>
            </section>
          </Show>
        </div>
      </Match>
    </Switch>
  );
};

export default SeriesRoster;
