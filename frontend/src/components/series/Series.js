import { useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { envelope, queueList } from "solid-heroicons/outline";
import {
  arrowRight,
  bolt,
  calendarDays,
  plus,
  trophy
} from "solid-heroicons/solid";
import {
  createEffect,
  createSignal,
  For,
  Match,
  Show,
  Suspense,
  Switch
} from "solid-js";

import { dateRange, plural } from "../../homeTones";
import {
  addTeamSeriesRegistration,
  fetchSeriesBySlug,
  fetchSeriesInvitations,
  fetchUser,
  removeTeamSeriesRegistration
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { chip } from "../../ui";
import Info from "../alerts/Info";
import Breadcrumbs from "../Breadcrumbs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";
import TeamLogo from "../ui/TeamLogo";
import InvitationCard from "./Invitation";
import SeriesChips from "./SeriesChips";

const Section = props => (
  <details
    open={props.open ?? true}
    ref={props.ref}
    class={clsx(
      "group mt-6 scroll-mt-6 rounded-2xl border bg-white transition-colors duration-300",
      props.flash ? "border-field-green-500" : "border-gray-200"
    )}
  >
    <summary class="custom flex min-h-[56px] cursor-pointer items-center rounded-2xl py-3 pl-4 pr-12 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 group-open:rounded-b-none group-open:border-b group-open:border-gray-100">
      <h2 class="flex items-center gap-2 font-display text-lg font-extrabold text-gray-900">
        <Icon
          path={props.icon}
          aria-hidden="true"
          class="h-6 w-6 flex-none text-gray-500"
        />
        {props.title}
        {props.badge}
      </h2>
    </summary>
    {props.children}
  </details>
);

const TeamRow = props => {
  const userIsTeamAdmin = () =>
    props.adminTeams?.map(team => team.id).includes(props.team.id);

  return (
    <li class="flex items-center justify-between gap-3 py-3">
      <div class="flex min-w-0 items-center gap-3">
        <TeamLogo team={props.team} class="!h-10 !w-10" />
        <div class="min-w-0">
          <p class="font-bold text-gray-900 [overflow-wrap:anywhere]">
            {props.team.name}
          </p>
          <div class="mt-0.5 flex flex-wrap items-center gap-1.5">
            <span class="text-sm text-gray-600">
              {props.regCount
                ? `${props.regCount} ${plural(props.regCount, "player", "players")}`
                : "No players yet"}
            </span>
            <Show when={userIsTeamAdmin()}>
              <span
                class={clsx(chip, "bg-field-indigo-50 text-field-indigo-700")}
              >
                <Icon path={bolt} aria-hidden="true" class="h-3 w-3" />
                Your team
              </span>
            </Show>
          </div>
        </div>
      </div>
      <Button
        href={`/series/${props.seriesSlug}/team/${props.team.slug}`}
        size="sm"
        class="shrink-0"
        variant={userIsTeamAdmin() ? "primary" : "ghost"}
      >
        Roster
        <Icon path={arrowRight} aria-hidden="true" class="h-3 w-3" />
      </Button>
    </li>
  );
};

const AdminTeamRow = props => (
  <li class="flex items-center justify-between gap-3 py-3">
    <div class="flex min-w-0 items-center gap-3">
      <TeamLogo team={props.team} class="!h-10 !w-10" />
      <span class="font-bold text-gray-900 [overflow-wrap:anywhere]">
        {props.team.name}
      </span>
    </div>
    <Show
      when={!props.registeredTeamIds.includes(props.team.id)}
      fallback={
        <span
          class={clsx(chip, "shrink-0 bg-field-green-50 text-field-green-700")}
        >
          Registered
        </span>
      }
    >
      <Button
        size="sm"
        class="shrink-0"
        disabled={props.registerTeamMutation.isLoading}
        onClick={() =>
          props.registerTeamMutation.mutate({
            series_slug: props.seriesSlug,
            body: {
              team_slug: props.team.slug
            }
          })
        }
      >
        <Icon path={plus} aria-hidden="true" class="h-3 w-3" />
        Register
      </Button>
    </Show>
  </li>
);

const Series = () => {
  const params = useParams();
  const queryClient = useQueryClient();
  let registerYourTeamRef;

  const [registeredTeamIds, setRegisteredTeamIds] = createSignal([]);
  const [flash, setFlash] = createSignal(false);
  const [pendingInvitations, setPendingInvitations] = createSignal([]);

  const seriesQuery = createQuery(
    () => ["series", params.slug],
    () => fetchSeriesBySlug(params.slug)
  );

  const seriesInvitationsQuery = createQuery(
    () => ["my-series-invitations", params.slug],
    () => fetchSeriesInvitations(params.slug)
  );

  const userQuery = createQuery(() => ["me"], fetchUser);

  const registerTeamMutation = createMutation({
    mutationFn: addTeamSeriesRegistration,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["series"] })
  });

  const deRegisterTeamMutation = createMutation({
    mutationFn: removeTeamSeriesRegistration,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["series"] })
  });

  createEffect(() => {
    if (seriesQuery.isSuccess && !seriesQuery.data.message) {
      let teamIds = seriesQuery.data?.teams.map(team => team.id);
      setRegisteredTeamIds(teamIds);
    }
  });

  createEffect(() => {
    if (
      seriesInvitationsQuery.isSuccess &&
      !seriesInvitationsQuery.data.message
    ) {
      setPendingInvitations(
        seriesInvitationsQuery.data.filter(
          invitation => invitation.status === "Pending"
        )
      );
    }
  });

  const scrollToRegisterTeamSection = () => {
    registerYourTeamRef.scrollIntoView();
    setFlash(true);
    setTimeout(() => setFlash(false), 1500);
  };

  return (
    <Switch>
      <Match when={seriesQuery.isLoading}>
        <Loading label="Loading series">
          <div class="mb-5 flex items-center space-x-1 md:space-x-3">
            <Bar class="h-[30px] w-32 !rounded-full" />
            <Bar class="h-4 w-24" />
          </div>
          <Bar class="h-[190px] w-full !rounded-2xl" />
          <Bar class="mt-6 h-[56px] w-full !rounded-2xl" />
          <Bar class="mt-6 h-40 w-full !rounded-2xl" />
          <Bar class="mt-6 h-24 w-full !rounded-2xl" />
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
        <Breadcrumbs
          icon={trophy}
          pageList={[
            { url: "/series", name: "All Series" },
            { name: seriesQuery.data?.name }
          ]}
        />
        <Card class="flex flex-col gap-3">
          <h1 class="font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
            {seriesQuery.data?.name}
            <Dot tone="peacock" />
          </h1>
          <div class="flex flex-wrap items-center gap-2">
            <span
              class={clsx(chip, "bg-field-peacock-50 text-field-peacock-700")}
            >
              <Icon path={calendarDays} aria-hidden="true" class="h-4 w-4" />
              {dateRange(
                seriesQuery.data?.start_date,
                seriesQuery.data?.end_date
              )}
            </span>
            <SeriesChips series={seriesQuery.data} />
          </div>
          <div>
            <Button
              as="a"
              variant="ghost"
              size="sm"
              href="https://docs.google.com/document/d/1Ah_YUt78IKFoPsgCxawuRXAaBS8L5mbD2Lr6FkNux78/"
            >
              Series rules
            </Button>
          </div>
        </Card>

        <Section
          open={pendingInvitations().length !== 0}
          icon={envelope}
          title="Your invitations"
          badge={
            <Show
              when={
                seriesInvitationsQuery.isSuccess &&
                pendingInvitations().length !== 0
              }
            >
              <span
                class={clsx(
                  chip,
                  "bg-field-marigold-50 text-field-marigold-700"
                )}
              >
                {pendingInvitations().length} pending
              </span>
            </Show>
          }
        >
          <Switch>
            <Match when={seriesInvitationsQuery.isLoading}>
              <Loading quiet label="Loading invitations" class="m-3">
                <Bar class="h-10 w-full" />
              </Loading>
            </Match>
            <Match when={!seriesInvitationsQuery.isSuccess}>
              <div class="m-3">
                <Info text="Sign in to see your invitations." />
              </div>
            </Match>
            <Match
              when={
                seriesInvitationsQuery.isSuccess &&
                pendingInvitations().length == 0
              }
            >
              <div class="m-3">
                <Info text="No pending invitations" />
              </div>
            </Match>
            <Match
              when={
                seriesInvitationsQuery.isSuccess &&
                pendingInvitations().length !== 0
              }
            >
              <div class="space-y-3 p-3">
                <For each={pendingInvitations()}>
                  {invitation => (
                    <InvitationCard
                      invitation={invitation}
                      seriesSlug={params.slug}
                    />
                  )}
                </For>
              </div>
            </Match>
          </Switch>
        </Section>

        <Section
          icon={queueList}
          title="Registered teams"
          badge={
            <span class="text-base font-bold text-gray-600">
              ({seriesQuery.data.teams.length})
            </span>
          }
        >
          <div class="p-3 md:p-4">
            <Show when={userQuery.data?.admin_teams?.length}>
              <Button
                variant="secondary"
                class="mb-2 w-full"
                onClick={scrollToRegisterTeamSection}
              >
                <Icon aria-hidden="true" class="h-5 w-5" path={plus} />
                Add your team
              </Button>
            </Show>
            <ul class="divide-y divide-gray-100">
              <For each={seriesQuery.data.teams}>
                {team => (
                  <TeamRow
                    team={team}
                    adminTeams={userQuery.data?.admin_teams}
                    seriesSlug={params.slug}
                    regCount={
                      seriesQuery.data?.reg_count.filter(
                        reg => reg.team_id === team.id
                      )[0].count
                    }
                  />
                )}
              </For>
            </ul>
          </div>
        </Section>

        <Section
          ref={registerYourTeamRef}
          flash={flash()}
          icon={queueList}
          title="Register your team"
        >
          <Switch>
            <Match when={userQuery.isLoading}>
              <Loading quiet label="Loading your teams" class="m-3">
                <Bar class="h-10 w-full" />
              </Loading>
            </Match>
            <Match
              when={
                userQuery.isError || (userQuery.isSuccess && !userQuery.data)
              }
            >
              <div class="m-3">
                <Info text="Sign in to register a team." />
              </div>
            </Match>
            <Match
              when={
                userQuery.isSuccess &&
                (!userQuery.data.admin_teams ||
                  userQuery.data.admin_teams?.length == 0)
              }
            >
              <div class="m-3">
                <Info text="Only a team admin can register a team." />
              </div>
            </Match>
            <Match
              when={
                userQuery.isSuccess && userQuery.data.admin_teams?.length !== 0
              }
            >
              <div class="p-3 md:p-4">
                <Button href="/teams" variant="ghost" size="sm">
                  Create, edit or view all teams
                  <Icon aria-hidden="true" class="h-4 w-4" path={arrowRight} />
                </Button>
                <ul class="mt-2 divide-y divide-gray-100">
                  <Suspense
                    fallback={
                      <Loading quiet class="m-2">
                        <Bar class="h-6" />
                      </Loading>
                    }
                  >
                    <For each={userQuery.data.admin_teams}>
                      {team => (
                        <AdminTeamRow
                          team={team}
                          seriesSlug={params.slug}
                          registerTeamMutation={registerTeamMutation}
                          deRegisterTeamMutation={deRegisterTeamMutation}
                          registeredTeamIds={registeredTeamIds()}
                        />
                      )}
                    </For>
                  </Suspense>
                </ul>
              </div>
            </Match>
          </Switch>
        </Section>
      </Match>
    </Switch>
  );
};

export default Series;
