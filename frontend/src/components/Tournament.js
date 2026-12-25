import { A, useLocation, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  arrowSmallDown,
  arrowSmallUp,
  calendarDays,
  chartBar,
  documentText,
  lockClosed,
  mapPin,
  playCircle,
  shieldCheck,
  ticket,
  trophy,
  userGroup
} from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  Show,
  Suspense,
  Switch
} from "solid-js";

import { eligibilityKey } from "../eligibility";
import { SanctionedNote, SanctionedPill, TagChips } from "../eventTags";
import { createFollowing } from "../following";
import { dateRange, ink, plural, shortDate, tint } from "../homeTones";
import { useVisitCount } from "../partners";
import {
  fetchEventEligibility,
  fetchMatchesBySlug,
  fetchTournamentBySlug,
  fetchTournamentVideos
} from "../queries";
import { useQueryData, useStableQuery } from "../queryData";
import {
  SpiritStandings as SpiritStandingsSkeleton,
  Standings as StandingsSkeleton
} from "../skeletons/Standings";
import { TournamentPageSkeleton } from "../skeletons/Tournament";
import { useStore } from "../store";
import { spiritAverages } from "../tournamentStats";
import { chip, divisionChip, divisionName, isLive, table } from "../ui";
import { isPlayerRegistrationOpen, isTeamRegistrationOpen } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import FollowDialog from "./calendar/FollowDialog";
import PartnerCards from "./partners/PartnerCards";
import PartnerStrip from "./partners/PartnerStrip";
import PillTabs from "./tabs/PillTabs";
import Fees from "./tournament/Fees";
import FollowingCard from "./tournament/FollowingCard";
import StarButton from "./tournament/StarButton";
import Button from "./ui/Button";
import Dot from "./ui/Dot";
import FetchNotFound from "./ui/FetchNotFound";
import StatusChip from "./ui/StatusChip";

/**
 * @param {object} props
 * @param {number} props.currentSeed
 * @param {number} props.initialSeed
 */
const TeamSeedingChange = props => {
  return (
    <Switch>
      <Match when={props.currentSeed < props.initialSeed}>
        <div class="flex w-fit items-center justify-center space-x-1 text-green-500">
          <Icon path={arrowSmallUp} class="inline w-5 scale-90" />
          <span class="text-sm font-bold text-green-700">
            {props.initialSeed - props.currentSeed}
          </span>
        </div>
      </Match>
      <Match when={props.currentSeed > props.initialSeed}>
        <div class="flex w-fit items-center justify-center space-x-1 text-red-500">
          <Icon path={arrowSmallDown} class="inline w-5 scale-90" />
          <span class="text-sm font-bold text-red-700">
            {props.currentSeed - props.initialSeed}
          </span>
        </div>
      </Match>
    </Switch>
  );
};

const TeamLink = props => {
  const image = () => props.team?.image ?? props.team?.image_url;
  return (
    <A
      href={`/tournament/${props.slug}/team/${props.team?.slug}`}
      class="inline-flex min-h-[44px] items-center font-semibold text-gray-900 hover:text-field-indigo-500"
    >
      <Show when={image()}>
        <img
          class="mr-3 inline-block h-8 w-8 rounded-full object-cover ring-1 ring-gray-200"
          src={image()}
          alt="Bordered avatar"
        />
      </Show>
      {props.team?.name}
    </A>
  );
};

const Tournament = () => {
  const params = useParams();
  const [teamsMap, setTeamsMap] = createSignal({});
  const [teamsInitialSeeding, setTeamsInitialSeeding] = createSignal(undefined);
  const [activeTab, setActiveTab] = createSignal("current");
  const [addingToCalendar, setAddingToCalendar] = createSignal(false);

  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug)
  );
  const unseeded = () => tournamentQuery.data?.seeded === false;
  const [store] = useStore();
  const directs = () =>
    store.loggedIn &&
    tournamentQuery.data?.use_uc_registrations === false &&
    (store.data?.is_staff ||
      (store.data?.directed_tournament_ids || []).includes(
        tournamentQuery.data?.id
      ));
  // Same key as the directors' page, so it opens with the numbers already in.
  const readiness = createQuery(
    () => eligibilityKey(params.slug),
    () => fetchEventEligibility(params.slug),
    {
      retry: false,
      get enabled() {
        return Boolean(directs());
      }
    }
  );
  const readyLine = () => {
    const teams = readiness.data?.teams;
    if (!Array.isArray(teams)) return ["Check every team's players", "gray"];
    const total = teams.reduce((n, t) => n + t.total, 0);
    const ready = teams.reduce((n, t) => n + t.ready, 0);
    if (total === 0) return ["No players on rosters yet", "gray"];
    if (ready === total) return [`All ${total} players ready`, "green"];
    return [`${ready} of ${total} players ready`, "saffron"];
  };
  const following = createFollowing(
    () => params.slug,
    () => tournamentQuery.data
  );
  const mine = following.mine;
  const followed = following.all;
  const rawMatchesQuery = createQuery({
    queryKey: () => ["matches", params.slug],
    queryFn: () => fetchMatchesBySlug(params.slug),
    get enabled() {
      return unseeded() || followed().length > 0;
    },
    get refetchInterval() {
      return tournamentQuery.data?.status === "LIV" ? 60_000 : false;
    },
    refetchIntervalInBackground: false
  });
  const matchesQuery = useStableQuery(rawMatchesQuery, () => [
    "matches",
    params.slug
  ]);

  useVisitCount(() => tournamentQuery.data?.id);

  // The cards render after the data, so the browser's own jump to #partners misses them.
  const location = useLocation();
  const toPartners = createMemo(
    () =>
      location.hash === "#partners" &&
      Boolean(tournamentQuery.data?.partners?.length)
  );
  createEffect(() => {
    if (toPartners()) {
      requestAnimationFrame(() =>
        document.getElementById("partners")?.scrollIntoView({ block: "start" })
      );
    }
  });

  createEffect(() => {
    if (tournamentQuery.status === "success" && !tournamentQuery.data.message) {
      const teamsInitialSeedingMap = {};

      Object.entries(tournamentQuery.data.initial_seeding).forEach(
        ([rank, teamId]) =>
          (teamsInitialSeedingMap[parseInt(teamId)] = parseInt(rank))
      );

      setTeamsInitialSeeding(teamsInitialSeedingMap);

      let newTeamsMap = {};
      tournamentQuery.data?.teams.map(team => {
        newTeamsMap[team.id] = team;
      });
      setTeamsMap(newTeamsMap);
    }
  });

  const isPlayerRegInProgress = () =>
    isPlayerRegistrationOpen(tournamentQuery.data?.event);

  const hasResult = () => matchesQuery.data?.some(m => m.status === "COM");

  // While live, each team's spirit points, self score and games come from the
  // same /matches data, so the columns always agree. The page's own matches
  // observer polls when it is enabled; this one only runs when it is not.
  const liveSpirit = () => tournamentQuery.data?.status === "LIV";
  const ownMatchesEnabled = () => unseeded() || followed().length > 0;
  const spiritMatchesRaw = createQuery({
    queryKey: () => ["matches", params.slug],
    queryFn: () => fetchMatchesBySlug(params.slug),
    get enabled() {
      return liveSpirit() && activeTab() === "sotg" && !ownMatchesEnabled();
    },
    get refetchInterval() {
      return liveSpirit() ? 60_000 : false;
    },
    refetchIntervalInBackground: false
  });
  const spiritMatches = useQueryData(spiritMatchesRaw, () => [
    "matches",
    params.slug
  ]);
  const spiritReady = () =>
    !liveSpirit() || Array.isArray(spiritMatches()) || spiritMatchesRaw.isError;
  const spiritRows = () => {
    const ranking = tournamentQuery.data?.spirit_ranking ?? [];
    if (!liveSpirit() || !Array.isArray(spiritMatches())) return ranking;
    const rows = ranking.map(row => {
      const avg = spiritAverages(spiritMatches(), row.team_id);
      return {
        ...row,
        games: avg.games,
        points: avg.points,
        self_points: avg.self
      };
    });
    return [...rows.filter(r => r.games), ...rows.filter(r => !r.games)];
  };

  const currentStandings = () => {
    const rows = Object.entries(tournamentQuery.data?.current_seeding || {});
    if (!unseeded() || hasResult()) return rows;
    return Object.values(teamsMap())
      .sort((a, b) => a.name.localeCompare(b.name))
      .map(team => ["", String(team.id)]);
  };

  const live = () =>
    isLive(
      tournamentQuery.data?.status,
      tournamentQuery.data?.event?.start_date
    );

  // Same key as the Watch page, so it opens with the videos already in.
  const videosQuery = createQuery({
    queryKey: () => ["videos", params.slug],
    queryFn: () => fetchTournamentVideos(params.slug),
    get refetchInterval() {
      return tournamentQuery.data?.status === "LIV" ? 60_000 : false;
    },
    refetchIntervalInBackground: false
  });
  const watchLine = () => {
    const data = videosQuery.data;
    const live = data?.live?.length ?? 0;
    if (live) return `${live} live now`;
    const ids = new Set(
      [
        ...(data?.matches ?? []).flatMap(m => m.videos),
        ...(data?.more ?? [])
      ].map(v => v.id)
    );
    return ids.size
      ? `${ids.size} ${plural(ids.size, "match video", "match videos")}`
      : null;
  };

  const links = () =>
    [
      ["Schedule", "Every match, by day", "peacock", calendarDays, "schedule"],
      [
        "Standings",
        "Pools, brackets and ranks",
        "green",
        chartBar,
        "standings"
      ],
      [
        "Leaderboard",
        "Top scores, assists, blocks",
        "marigold",
        trophy,
        "leaderboard"
      ],
      watchLine() && ["Watch", watchLine(), "red", playCircle, "videos"],
      tournamentQuery.data?.rules && [
        "Rules & format",
        "How the event runs",
        "indigo",
        documentText,
        "rules"
      ],
      isTeamRegistrationOpen(tournamentQuery.data?.event) && [
        "Register your team",
        "Fee, roster and payments",
        "saffron",
        userGroup,
        "register"
      ],
      isPlayerRegInProgress() && [
        "Player Registrations",
        `Open till ${shortDate(tournamentQuery.data.event.player_registration_end_date)}`,
        "green",
        ticket,
        "register"
      ],
      directs() && [
        "Ready to play",
        readyLine()[0],
        "gray",
        shieldCheck,
        "eligibility",
        { ink: readyLine()[1] }
      ]
    ].filter(Boolean);

  const tabs = () =>
    [
      { id: "current", label: currentLabel() },
      unseeded() ? null : { id: "initial", label: "Initial" },
      { id: "sotg", label: "SoTG" }
    ].filter(Boolean);

  const currentLabel = () => {
    if (tournamentQuery.data?.status === "COM") return "Final";
    return "Current";
  };

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={<TournamentPageSkeleton details tabs />}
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
          pageList={[{ url: "/tournaments", name: "All Tournaments" }]}
        />

        <header class="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start">
          <Show
            when={
              tournamentQuery.data?.logo_light ??
              tournamentQuery.data?.logo_dark
            }
          >
            {logo => (
              <div class="h-20 w-20 shrink-0 rounded-2xl border border-gray-200 bg-white p-2 md:h-28 md:w-28">
                <img
                  src={logo()}
                  alt="Tournament logo"
                  class="h-full w-full object-contain"
                />
              </div>
            )}
          </Show>
          <div class="min-w-0">
            <h1 class="font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
              {tournamentQuery.data?.event?.title}
              <Dot tone={live() ? "marigold" : "saffron"} />
            </h1>
            <div class="mt-4 flex flex-wrap items-center gap-2">
              <Show when={tournamentQuery.data?.event?.type}>
                <span
                  class={clsx(
                    chip,
                    divisionChip[tournamentQuery.data?.event?.type]
                  )}
                >
                  {divisionName[tournamentQuery.data?.event?.type]}
                </span>
              </Show>
              <span class={clsx(chip, "bg-gray-100 capitalize text-gray-700")}>
                <Icon path={mapPin} aria-hidden="true" class="h-4 w-4" />
                {tournamentQuery.data?.event?.location}
              </span>
              <span class={clsx(chip, "bg-gray-100 text-gray-700")}>
                <Icon path={calendarDays} aria-hidden="true" class="h-4 w-4" />
                {dateRange(
                  tournamentQuery.data?.event?.start_date,
                  tournamentQuery.data?.event?.end_date
                )}
              </span>
              <StatusChip
                status={tournamentQuery.data?.status}
                startDate={tournamentQuery.data?.event?.start_date}
              />
              <Show when={tournamentQuery.data?.event?.is_iu_sanctioned}>
                <SanctionedPill />
              </Show>
              <TagChips
                event={tournamentQuery.data?.event}
                variant="page"
                class="contents"
              />
            </div>
            <Show when={tournamentQuery.data?.event?.is_iu_sanctioned}>
              <SanctionedNote />
            </Show>
            <Fees event={tournamentQuery.data?.event} />
            <Button
              variant="ghost"
              size="sm"
              class="mt-3"
              onClick={() => setAddingToCalendar(true)}
            >
              <Icon path={calendarDays} aria-hidden="true" class="h-4 w-4" />
              Add to calendar
            </Button>
            <Show when={addingToCalendar()}>
              <FollowDialog
                signedIn={store.loggedIn}
                feedUrl={`${window.location.origin}/api/calendar/feeds/tournament/${params.slug}.ics`}
                title={`Add ${tournamentQuery.data?.event?.title} to your calendar`}
                intro={`Every match and deadline for ${tournamentQuery.data?.event?.title} shows up in the calendar app on your phone, and updates by itself.`}
                onClose={() => setAddingToCalendar(false)}
              />
            </Show>
          </div>
        </header>

        <PartnerStrip partners={tournamentQuery.data?.partners} />

        <FollowingCard
          slug={params.slug}
          tournament={tournamentQuery.data}
          mine={mine()}
          ids={followed()}
          teamIds={following.teamIds()}
          matches={matchesQuery}
        />

        <div
          class={`stagger grid grid-cols-2 gap-2 md:grid-cols-3 md:gap-3 ${links().length % 4 === 0 ? "lg:grid-cols-4" : "lg:grid-cols-3"}`}
        >
          <For each={links()}>
            {([title, line, tone, icon, to, directorsOnly], i) => (
              <A
                href={`/tournament/${params.slug}/${to}`}
                class={`lift relative block min-h-[44px] rounded-2xl p-3 md:p-5 ${tint[tone]} ${
                  i() === links().length - 1 && links().length % 2
                    ? "col-span-2 md:col-span-1"
                    : ""
                }`}
              >
                <Icon
                  path={icon}
                  aria-hidden="true"
                  class={`h-6 w-6 md:h-7 md:w-7 ${ink[directorsOnly?.ink ?? tone]}`}
                />
                <Show when={directorsOnly}>
                  <span
                    title="Only this tournament's directors and staff see this"
                    class="absolute right-3 top-3 inline-flex items-center gap-1 text-xs font-semibold text-gray-600 md:right-4 md:top-4"
                  >
                    <Icon
                      path={lockClosed}
                      aria-hidden="true"
                      class="h-3.5 w-3.5"
                    />
                    Directors only
                  </span>
                </Show>
                <div class="mt-2 font-display font-extrabold text-gray-900 md:mt-4 md:text-lg">
                  {title}
                </div>
                <div
                  class={`text-xs font-bold md:text-sm ${ink[directorsOnly?.ink ?? tone]}`}
                >
                  {line}
                </div>
              </A>
            )}
          </For>
        </div>

        <h2 class="mt-10 font-display text-2xl font-extrabold text-gray-900 md:text-3xl">
          Overall Standings
          <Dot tone="green" />
        </h2>

        <PillTabs
          align="start"
          tabs={tabs()}
          activeTab={activeTab}
          onTabChange={setActiveTab}
        />

        <Show when={activeTab() === "current"}>
          <div class={table.wrap}>
            <table class={table.table}>
              <thead class="sr-only">
                <tr>
                  <th>Rank</th>
                  <th>Team</th>
                  <Show when={teamsInitialSeeding() && !unseeded()}>
                    <th>Change</th>
                  </Show>
                  <th>Follow</th>
                </tr>
              </thead>
              <tbody class={table.body}>
                <Suspense fallback={<StandingsSkeleton />}>
                  <For each={currentStandings()}>
                    {([rank, team_id]) => (
                      <tr>
                        <th scope="row" class={table.rank}>
                          {rank}
                        </th>
                        <td class={table.cell}>
                          <TeamLink
                            slug={params.slug}
                            team={teamsMap()[team_id]}
                          />
                        </td>
                        <Show when={teamsInitialSeeding() && !unseeded()}>
                          <td class={table.last}>
                            <TeamSeedingChange
                              initialSeed={teamsInitialSeeding()[team_id]}
                              currentSeed={parseInt(rank)}
                            />
                          </td>
                        </Show>
                        <td class="w-14 py-1 pr-2 text-right">
                          <Show
                            when={
                              teamsMap()[team_id] &&
                              !mine().includes(Number(team_id))
                            }
                          >
                            <StarButton
                              slug={params.slug}
                              team={teamsMap()[team_id]}
                              teamIds={following.teamIds()}
                            />
                          </Show>
                        </td>
                      </tr>
                    )}
                  </For>
                </Suspense>
              </tbody>
            </table>
          </div>
        </Show>

        <Show when={activeTab() === "initial"}>
          <div class={table.wrap}>
            <table class={table.table}>
              <thead class="sr-only">
                <tr>
                  <th>Rank</th>
                  <th>Team</th>
                </tr>
              </thead>
              <tbody class={table.body}>
                <Suspense fallback={<StandingsSkeleton />}>
                  <For
                    each={Object.entries(
                      tournamentQuery.data?.initial_seeding || {}
                    )}
                  >
                    {([rank, team_id]) => (
                      <tr>
                        <th scope="row" class={table.rank}>
                          {rank}
                        </th>
                        <td class={table.cell}>
                          <TeamLink
                            slug={params.slug}
                            team={teamsMap()[team_id]}
                          />
                        </td>
                      </tr>
                    )}
                  </For>
                </Suspense>
              </tbody>
            </table>
          </div>
        </Show>

        <Show when={activeTab() === "sotg"}>
          <Suspense fallback={<SpiritStandingsSkeleton />}>
            <Show
              when={
                tournamentQuery.data?.spirit_ranking.length > 0 &&
                (tournamentQuery.data?.status === "COM" || liveSpirit()) &&
                spiritReady()
              }
              fallback={
                <Show
                  when={liveSpirit() && !spiritReady()}
                  fallback={
                    <div
                      class="rounded-2xl bg-field-peacock-50 p-4 text-sm font-semibold text-field-peacock-700"
                      role="alert"
                    >
                      Spirit rankings are posted once the tournament is
                      completed.
                    </div>
                  }
                >
                  <SpiritStandingsSkeleton />
                </Show>
              }
            >
              <Show when={liveSpirit()}>
                <p class="mb-2 text-sm font-semibold text-field-peacock-700">
                  Live · updates after each game
                </p>
              </Show>
              <div class={table.wrap}>
                <table class={table.table}>
                  <thead
                    class={
                      liveSpirit()
                        ? "bg-gray-50 text-xs uppercase tracking-wider text-gray-600"
                        : "sr-only"
                    }
                  >
                    <tr>
                      <th class={liveSpirit() ? "px-4 py-3" : undefined}>
                        Rank
                      </th>
                      <th class={liveSpirit() ? "px-2 py-3" : undefined}>
                        Team
                      </th>
                      <th class={liveSpirit() ? "py-3 pl-2 pr-4" : undefined}>
                        Spirit score
                      </th>
                      <Show when={liveSpirit()}>
                        <th class="py-3 pl-2 pr-4">Games</th>
                      </Show>
                    </tr>
                  </thead>
                  <tbody class={table.body}>
                    <For each={spiritRows()}>
                      {spirit => (
                        <tr>
                          <th scope="row" class={table.rank}>
                            {liveSpirit() && !spirit.games ? "–" : spirit.rank}
                          </th>
                          <td class={table.cell}>
                            <TeamLink
                              slug={params.slug}
                              team={teamsMap()[spirit.team_id]}
                            />
                          </td>
                          <td class={table.last}>
                            <Show
                              when={!liveSpirit() || spirit.games}
                              fallback="–"
                            >
                              {spirit.points?.toFixed(2)}
                              <Show when={spirit.self_points}>
                                ({spirit.self_points?.toFixed(2)})
                              </Show>
                            </Show>
                          </td>
                          <Show when={liveSpirit()}>
                            <td class={table.last} data-testid="spirit-games">
                              {spirit.games || "–"}
                            </td>
                          </Show>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
              </div>
              <p class="mt-2 text-right text-xs text-gray-600">
                Self scores are in brackets.
              </p>
            </Show>
          </Suspense>
        </Show>

        <PartnerCards partners={tournamentQuery.data?.partners} />
      </Show>
    </Show>
  );
};

export default Tournament;
