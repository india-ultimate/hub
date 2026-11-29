import { A, useNavigate, useParams, useSearchParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { trophy } from "solid-heroicons/solid";
import { arrowRight, bolt, plus } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Match, Show, Switch } from "solid-js";

import { dateRange } from "../homeTones";
import { inr } from "../money";
import {
  fetchTournamentBySlug,
  fetchUser,
  removeTeamRegistration
} from "../queries";
import { Bar, Loading, PageHeaderSkeleton } from "../skeletons/primitives";
import { backLink, chip, chipTone } from "../ui";
import {
  calculateLatePenalty,
  ifTodayInBetweenDates,
  latestDate,
  parseLocalDate,
  todayIST
} from "../utils";
import Info from "./alerts/Info";
import Breadcrumbs from "./Breadcrumbs";
import Button from "./ui/Button";
import Card from "./ui/Card";
import EmptyState from "./ui/EmptyState";
import PageTitle from "./ui/PageTitle";
import TeamLogo from "./ui/TeamLogo";

const STATE_TONE = {
  open: "border-field-green-500/30 bg-field-green-50 text-field-green-700",
  late: "border-field-marigold-500/40 bg-field-marigold-50 text-field-marigold-700",
  soon: "border-gray-200 bg-gray-50 text-gray-700",
  closed: "border-red-200 bg-red-50 text-red-700"
};

const StatusCard = props => (
  <div class={clsx("rounded-2xl border p-4 text-sm", STATE_TONE[props.state])}>
    <h2 class="font-display text-lg font-extrabold">{props.title}</h2>
    <p class="mb-2 font-bold">{props.label}</p>
    <div class="space-y-1">{props.children}</div>
  </div>
);

const YourTeam = () => (
  <span class={clsx(chip, "ml-2 bg-field-indigo-50 text-field-indigo-700")}>
    <Icon class="h-3 w-3" path={bolt} aria-hidden="true" />
    Your team
  </span>
);

const TeamRegistration = () => {
  const queryClient = useQueryClient();

  const params = useParams();
  const [search] = useSearchParams();

  const [deRegisteringTeamId, setDeRegisteringTeamId] = createSignal(undefined);
  const [registeredTeamIds, setRegisteredTeamIds] = createSignal([]);

  let registerYourTeamRef;

  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug)
  );
  const userQuery = createQuery(() => ["me"], fetchUser);

  const navigate = useNavigate();
  createEffect(() => {
    const user = userQuery.data;
    if (
      user &&
      !user.is_staff &&
      user.admin_teams?.length === 1 &&
      search.all === undefined
    ) {
      navigate(
        `/tournament/${params.slug}/team/${user.admin_teams[0].slug}/registration`,
        { replace: true }
      );
    }
  });

  const deRegisterTeamMutation = createMutation({
    mutationFn: removeTeamRegistration,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["tournaments", params.slug] }),
    onSettled: () => setDeRegisteringTeamId(undefined)
  });

  createEffect(() => {
    if (tournamentQuery.status === "success" && !tournamentQuery.data.message) {
      let teamIds = [
        ...(tournamentQuery.data?.teams?.map(team => team.id) || []),
        ...(tournamentQuery.data?.partial_teams?.map(team => team.id) || [])
      ];
      setRegisteredTeamIds(teamIds);
    }
  });

  const scrollToMyTeams = () => registerYourTeamRef.scrollIntoView();

  // The registration page is only for the team and staff; everyone else
  // sees the public roster.
  const canOpenRegistration = teamId =>
    userQuery.data?.is_staff ||
    userQuery.data?.admin_teams?.some(adminTeam => adminTeam.id === teamId);

  const isAdminAndPlayerRegInProgress = teamId => {
    return (
      userQuery.data?.admin_teams
        .map(adminTeam => adminTeam.id)
        .includes(teamId) &&
      ifTodayInBetweenDates(
        tournamentQuery.data?.event?.player_registration_start_date,
        latestDate(
          tournamentQuery.data?.event?.player_late_penalty_end_date,
          tournamentQuery.data?.event?.player_registration_end_date
        )
      )
    );
  };

  const playerCount = teamId =>
    tournamentQuery.data?.reg_count?.find(reg => reg.team_id === teamId)
      ?.count || 0;

  const isMine = teamId =>
    userQuery.data?.admin_teams?.some(adminTeam => adminTeam.id === teamId);

  const isPartialTeamFeeExists = () => {
    return tournamentQuery.data?.event?.partial_team_fee > 0;
  };

  const isPartialRegOpen = () => {
    const evt = tournamentQuery.data?.event;
    return (
      isPartialTeamFeeExists() &&
      ifTodayInBetweenDates(
        evt?.team_registration_start_date,
        evt?.team_partial_registration_end_date ||
          evt?.team_registration_end_date
      )
    );
  };

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={
        <Loading label="Loading tournament">
          <PageHeaderSkeleton breadcrumbs />
          <div class="mt-2 flex h-5 justify-center">
            <Bar class="h-4 w-40" />
          </div>
          <div class="mt-2 flex h-5 justify-center">
            <Bar class="h-4 w-52" />
          </div>
          <Bar class="mt-6 h-40 w-full !rounded-xl" />
        </Loading>
      }
    >
      <Show
        when={!tournamentQuery.data?.message}
        fallback={
          <div>
            Tournament could not be fetched. Error -{" "}
            {tournamentQuery.data.message}
            <A href={"/tournaments"} class={backLink}>
              <br />
              Back to Tournaments Page
            </A>
          </div>
        }
      >
        <Breadcrumbs
          icon={trophy}
          pageList={[{ url: "/tournaments", name: "All Tournaments" }]}
        />

        <div class="flex items-start gap-4">
          <Show
            when={
              tournamentQuery.data?.logo_light ??
              tournamentQuery.data?.logo_dark
            }
          >
            {logo => (
              <div class="h-16 w-16 shrink-0 rounded-2xl border border-gray-200 bg-white p-2 md:h-24 md:w-24">
                <img
                  src={logo()}
                  alt="Tournament logo"
                  class="h-full w-full object-contain"
                />
              </div>
            )}
          </Show>
          <div class="min-w-0 flex-1">
            <PageTitle
              eyebrow={tournamentQuery.data?.event?.title}
              title="Register your team"
              sub={[
                tournamentQuery.data?.event?.location,
                tournamentQuery.data?.event?.start_date &&
                  dateRange(
                    tournamentQuery.data.event.start_date,
                    tournamentQuery.data.event.end_date
                  )
              ]
                .filter(Boolean)
                .join(" · ")}
            />
          </div>
        </div>

        {(() => {
          const event = tournamentQuery.data?.event;
          const now = todayIST();
          const teamRegStart = parseLocalDate(
            event?.team_registration_start_date
          );
          const teamRegEnd = parseLocalDate(event?.team_registration_end_date);
          const teamLateEnd = parseLocalDate(event?.team_late_penalty_end_date);
          const playerRegStart = parseLocalDate(
            event?.player_registration_start_date
          );
          const playerRegEnd = parseLocalDate(
            event?.player_registration_end_date
          );
          const playerLateEnd = parseLocalDate(
            event?.player_late_penalty_end_date
          );

          const teamIsOpen = now >= teamRegStart && now <= teamRegEnd;
          const teamIsLate = now > teamRegEnd && now <= teamLateEnd;
          const playerIsOpen = now >= playerRegStart && now <= playerRegEnd;
          const playerIsLate = now > playerRegEnd && now <= playerLateEnd;

          const teamPenalty = calculateLatePenalty(
            event?.team_registration_end_date,
            event?.team_late_penalty,
            event?.team_late_penalty_end_date
          );
          const playerPenalty = calculateLatePenalty(
            event?.player_registration_end_date,
            event?.player_late_penalty,
            event?.player_late_penalty_end_date
          );

          const formatDate = d =>
            d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
          // Not open yet, or over: when it opens, or its last day, late
          // window included.
          const closedText = (start, end, late) =>
            now < start
              ? `Opens ${formatDate(start)}`
              : `Ended ${formatDate(
                  new Date(
                    Math.max(
                      ...[end, late]
                        .map(d => d.getTime())
                        .filter(t => !Number.isNaN(t))
                    )
                  )
                )}`;
          const closedTitle = start =>
            now < start ? "Not open yet" : "Closed";

          const formatFee = amount => (amount > 0 ? inr(amount) : "Free");

          return (
            <div class="my-4 grid grid-cols-1 gap-3 md:grid-cols-2">
              <StatusCard
                title="Team registration"
                state={
                  teamIsOpen
                    ? "open"
                    : teamIsLate
                      ? "late"
                      : now < teamRegStart
                        ? "soon"
                        : "closed"
                }
                label={
                  teamIsOpen
                    ? "Open"
                    : teamIsLate
                      ? "Open with late penalty"
                      : closedTitle(teamRegStart)
                }
              >
                <p>
                  {teamIsOpen
                    ? `Open till ${formatDate(teamRegEnd)}`
                    : teamIsLate
                      ? `Late penalty till ${formatDate(teamLateEnd)}`
                      : closedText(teamRegStart, teamRegEnd, teamLateEnd)}
                </p>
                <p>Fee: {formatFee(event?.team_fee)}</p>
                <Show when={teamIsLate && teamPenalty.daysLate > 0}>
                  <p>
                    Late penalty: {formatFee(teamPenalty.penalty)} (
                    {teamPenalty.daysLate} day
                    {teamPenalty.daysLate > 1 ? "s" : ""} ×{" "}
                    {formatFee(event?.team_late_penalty)}/day)
                  </p>
                  <p class="font-semibold">
                    Total payable:{" "}
                    {formatFee(event?.team_fee + teamPenalty.penalty)}
                  </p>
                </Show>
                <Show when={isPartialRegOpen()}>
                  <p>
                    Partial registration: {formatFee(event?.partial_team_fee)}{" "}
                    (till{" "}
                    {formatDate(
                      parseLocalDate(
                        event?.team_partial_registration_end_date ||
                          event?.team_registration_end_date
                      )
                    )}
                    )
                  </p>
                </Show>
              </StatusCard>

              <StatusCard
                title="Player registration"
                state={
                  playerIsOpen
                    ? "open"
                    : playerIsLate
                      ? "late"
                      : now < playerRegStart
                        ? "soon"
                        : "closed"
                }
                label={
                  playerIsOpen
                    ? "Open"
                    : playerIsLate
                      ? "Open with late penalty"
                      : closedTitle(playerRegStart)
                }
              >
                <p>
                  {playerIsOpen
                    ? `Open till ${formatDate(playerRegEnd)}`
                    : playerIsLate
                      ? `Open with late penalty till ${formatDate(playerLateEnd)}`
                      : closedText(playerRegStart, playerRegEnd, playerLateEnd)}
                </p>
                <p>
                  Fee: {formatFee(event?.player_fee)}
                  <Show
                    when={
                      event?.non_player_fee != null &&
                      event.non_player_fee !== event.player_fee
                    }
                  >
                    {" "}
                    per player ·{" "}
                    {event.non_player_fee
                      ? `${inr(event.non_player_fee)} per non-player`
                      : "non-players free"}
                  </Show>
                </p>
                <Show when={playerIsLate && playerPenalty.daysLate > 0}>
                  <p>
                    Late penalty: {formatFee(playerPenalty.penalty)}/player (
                    {playerPenalty.daysLate} day
                    {playerPenalty.daysLate > 1 ? "s" : ""} ×{" "}
                    {formatFee(event?.player_late_penalty)}/day)
                  </p>
                  <p class="font-semibold">
                    Total per player:{" "}
                    {formatFee(event?.player_fee + playerPenalty.penalty)}
                  </p>
                </Show>
              </StatusCard>
            </div>
          );
        })()}

        <section class="mt-8">
          <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 class="font-display text-xl font-extrabold text-gray-900">
              Registered teams{" "}
              <Show
                when={tournamentQuery.isSuccess}
                fallback={<Bar class="inline-block h-4 w-8" />}
              >
                {`(${
                  (tournamentQuery.data?.teams?.length || 0) +
                  (tournamentQuery.data?.partial_teams?.length || 0)
                })`}
              </Show>
            </h2>
            <Button variant="secondary" size="sm" onClick={scrollToMyTeams}>
              <Icon class="h-4 w-4" path={plus} aria-hidden="true" />
              Add your team
            </Button>
          </div>

          <Show
            when={
              tournamentQuery.data?.teams.length > 0 ||
              tournamentQuery.data?.partial_teams.length > 0
            }
            fallback={
              <Show when={tournamentQuery.isSuccess}>
                <EmptyState
                  title="No team has registered yet"
                  body="Registered teams show up here."
                />
              </Show>
            }
          >
            <ul class="stagger space-y-2">
              <For each={tournamentQuery.data?.teams}>
                {team => (
                  <Card as="li" class="flex items-center gap-3 !p-3">
                    <TeamLogo team={team} class="!h-10 !w-10" />
                    <span class="min-w-0 flex-1 font-semibold text-gray-900 [overflow-wrap:anywhere]">
                      {team.name}
                      <Show when={playerCount(team.id)}>
                        {` (${playerCount(team.id)})`}
                      </Show>
                      <Show when={isMine(team.id)}>
                        <YourTeam />
                      </Show>
                    </span>
                    <Button
                      size="sm"
                      variant={
                        isAdminAndPlayerRegInProgress(team.id)
                          ? "primary"
                          : "ghost"
                      }
                      href={`/tournament/${params.slug}/team/${team.slug}/${
                        canOpenRegistration(team.id) ? "registration" : "roster"
                      }`}
                    >
                      {isAdminAndPlayerRegInProgress(team.id)
                        ? "Edit roster"
                        : "View roster"}
                    </Button>
                  </Card>
                )}
              </For>

              <For each={tournamentQuery.data?.partial_teams}>
                {team => (
                  <Card as="li" class="flex items-center gap-3 !p-3">
                    <TeamLogo team={team} class="!h-10 !w-10" />
                    <span class="min-w-0 flex-1 font-semibold text-gray-900 [overflow-wrap:anywhere]">
                      {team.name}
                      <span class={clsx(chip, chipTone.done, "ml-2")}>
                        Partial
                      </span>
                      <Show when={isMine(team.id)}>
                        <YourTeam />
                      </Show>
                    </span>
                  </Card>
                )}
              </For>
            </ul>
          </Show>
        </section>

        <section class="mt-10" ref={registerYourTeamRef}>
          <h2 class="font-display text-xl font-extrabold text-gray-900">
            Register your team(s)
          </h2>
          <A
            href="/teams"
            class={clsx(backLink, "mb-3 mt-1 inline-block text-sm")}
          >
            Create, edit or view all teams
          </A>
          <Switch>
            <Match when={userQuery.isLoading}>
              <Loading label="Loading your teams">
                <Bar class="h-10 w-full" />
              </Loading>
            </Match>
            <Match when={userQuery.isError || !userQuery.data}>
              <Card class="flex flex-wrap items-center justify-between gap-3">
                <p class="text-gray-700">Sign in to register your team.</p>
                <Button
                  size="sm"
                  href={`/login?redirect=/tournament/${params.slug}/register`}
                >
                  Sign in
                </Button>
              </Card>
            </Match>
            <Match when={!userQuery.data?.admin_teams?.length}>
              <Info text="Only a team admin can register a team." />
            </Match>
            <Match when={userQuery.data?.admin_teams?.length}>
              <ul class="space-y-2">
                <For each={userQuery.data.admin_teams}>
                  {team => (
                    <Card
                      as="li"
                      class="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 !p-3"
                    >
                      <div class="flex min-w-0 items-center gap-3">
                        <TeamLogo team={team} class="!h-10 !w-10" />
                        <span class="min-w-0 font-semibold text-gray-900 [overflow-wrap:anywhere]">
                          {team.name}
                        </span>
                      </div>
                      <div class="flex flex-wrap items-center gap-2">
                        <Show
                          when={
                            registeredTeamIds().includes(team.id) &&
                            tournamentQuery.data?.event?.team_fee === 0
                          }
                        >
                          <Button
                            variant="ghost"
                            class="!text-red-700"
                            aria-label={`Withdraw team ${team.name}`}
                            disabled={deRegisteringTeamId() === team.id}
                            onClick={() => {
                              deRegisterTeamMutation.mutate({
                                tournament_id: tournamentQuery.data?.id,
                                body: {
                                  team_id: team.id
                                }
                              });
                              setDeRegisteringTeamId(team.id);
                            }}
                          >
                            <Show
                              when={deRegisteringTeamId() === team.id}
                              fallback="Withdraw team"
                            >
                              Withdrawing...
                            </Show>
                          </Button>
                        </Show>
                        <Button
                          href={`/tournament/${params.slug}/team/${team.slug}/registration`}
                        >
                          Open {team.name}'s registration
                          <Icon
                            path={arrowRight}
                            class="h-4 w-4 flex-none"
                            aria-hidden="true"
                          />
                        </Button>
                      </div>
                    </Card>
                  )}
                </For>
              </ul>
            </Match>
          </Switch>
        </section>
      </Show>
    </Show>
  );
};

export default TeamRegistration;
