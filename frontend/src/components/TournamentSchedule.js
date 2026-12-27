import { useParams, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { trophy } from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  onCleanup,
  Show,
  Switch
} from "solid-js";
import { createStore, reconcile } from "solid-js/store";

import { matchCardColorToBorderColorMap } from "../colors";
import { createFollowing } from "../following";
import { istWallNow, matchClock, matchDay, matchState } from "../homeTones";
import {
  fetchFieldsByTournamentSlug,
  fetchMatchesBySlug,
  fetchTournamentBySlug
} from "../queries";
import {
  useQueryData,
  useStableQuery,
  useTournamentStatus
} from "../queryData";
import { SeedProvider } from "../seedContext";
import DayScheduleSkeleton, {
  SchedulePageSkeleton
} from "../skeletons/Schedule";
import { TournamentMatches as TournamentMatchesSkeleton } from "../skeletons/TournamentMatch";
import { createLiveOptions } from "../tournamentStats";
import { chip, chipTone, isLive, matchWrap, selectClass } from "../ui";
import { getMatchCardColor, getTournamentBreadcrumbName } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import MatchCard from "./match/MatchCard";
import PartnerRow from "./partners/PartnerRow";
import PillTabs from "./tabs/PillTabs";
import ScheduleTable from "./tournament/ScheduleTable";
import EmptyState from "./ui/EmptyState";
import FetchNotFound from "./ui/FetchNotFound";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
import StaleChip from "./ui/StaleChip";

const TournamentSchedulePage = () => {
  const params = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const [tournamentDays, setTournamentDays] = createSignal([]);
  const [flash, setFlash] = createSignal(-1);
  const [matchDayTimeFieldMap, setMatchDayTimeFieldMap] = createStore({});
  const [dayFieldMap, setDayFieldMap] = createStore({});
  const [doneBuildingScheduleMap, setDoneBuildingScheduleMap] =
    createSignal(false);
  const [activeDay, setActiveDay] = createSignal(null);

  const status = useTournamentStatus(() => params.slug);
  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug),
    createLiveOptions(status)
  );
  const tournament = useQueryData(tournamentQuery, () => [
    "tournaments",
    params.slug
  ]);
  const rawMatchesQuery = createQuery(
    createLiveOptions(status, {
      queryKey: () => ["matches", params.slug],
      queryFn: () => fetchMatchesBySlug(params.slug),
      get refetchInterval() {
        return tournament()?.status === "LIV" ? 60_000 : false;
      },
      refetchIntervalInBackground: false
    })
  );
  const matchesQuery = useStableQuery(rawMatchesQuery, () => [
    "matches",
    params.slug
  ]);
  const fieldsQuery = createQuery(
    () => ["fields", params.slug],
    () => fetchFieldsByTournamentSlug(params.slug)
  );

  function sameDay(d1, d2) {
    return (
      d1.getUTCFullYear() === d2.getUTCFullYear() &&
      d1.getUTCMonth() === d2.getUTCMonth() &&
      d1.getUTCDate() === d2.getUTCDate()
    );
  }

  createEffect(() => {
    if (
      tournamentQuery.status === "success" &&
      !tournamentQuery.data?.message
    ) {
      let days = [];
      let start = new Date(Date.parse(tournamentQuery.data?.event?.start_date));
      let end = new Date(Date.parse(tournamentQuery.data?.event?.end_date));

      // Match times are wall-clock times stored as UTC, so days are too.
      for (var d = start; d <= end; d.setUTCDate(d.getUTCDate() + 1)) {
        days.push(new Date(d));
      }

      setTournamentDays(days);
    }
  });

  let linkedMatch = null;
  let pending;
  onCleanup(() => cancelAnimationFrame(pending));
  createEffect(() => {
    const days = tournamentDays();
    if (days.length > 0 && activeDay() === null) {
      const wanted = /^\d+$/.test(searchParams.match ?? "")
        ? searchParams.match
        : undefined;
      if (wanted && !matchesQuery.isSuccess && !matchesQuery.isError) return;
      const linked = Array.isArray(matchesQuery.data)
        ? matchesQuery.data.find(m => m.time && String(m.id) === wanted)
        : undefined;
      const linkedIndex = linked
        ? days.findIndex(day => sameDay(day, new Date(Date.parse(linked.time))))
        : -1;
      if (linkedIndex >= 0) {
        linkedMatch = linked.id;
        if (searchParams.team)
          setSearchParams({ team: undefined }, { replace: true });
        setActiveDay(linkedIndex + 1);
        return;
      }
      const today = matchDay(istWallNow());
      const todayIndex = days.findIndex(day => matchDay(day) === today);
      setActiveDay(todayIndex >= 0 ? todayIndex + 1 : 1);
    }
  });

  const following = createFollowing(
    () => params.slug,
    () => tournamentQuery.data
  );
  const followingOnly = () =>
    searchParams.team === "following" && following.all().length > 0;
  const teamSlug = createMemo(() => {
    const slug = searchParams.team;
    return tournamentQuery.data?.teams?.some(t => t.slug === slug) ? slug : "";
  });
  const filtered = () => followingOnly() || !!teamSlug();
  const visible = match =>
    followingOnly()
      ? following
          .all()
          .some(id => match.team_1?.id === id || match.team_2?.id === id)
      : !teamSlug() ||
        match.team_1?.slug === teamSlug() ||
        match.team_2?.slug === teamSlug();

  const dayMatches = createMemo(() => {
    const day = tournamentDays()[activeDay() - 1];
    if (!day) return [];
    return (matchesQuery.data ?? [])
      .filter(
        match =>
          match.time &&
          visible(match) &&
          sameDay(day, new Date(Date.parse(match.time)))
      )
      .sort((a, b) => Date.parse(a.time) - Date.parse(b.time));
  });
  const unscheduled = createMemo(() =>
    (matchesQuery.data ?? []).filter(match => !match.time && visible(match))
  );
  const showUnscheduled = () => {
    if (unscheduled().length === 0) return false;
    if (filtered()) return true;
    const days = tournamentDays();
    const todayIndex = days.findIndex(
      day => matchDay(day) === matchDay(istWallNow())
    );
    return activeDay() === (todayIndex >= 0 ? todayIndex + 1 : days.length);
  };
  const firstInSlot = createMemo(() => {
    const seen = new Set();
    const ids = new Set();
    for (const match of dayMatches()) {
      if (!seen.has(match.time)) {
        seen.add(match.time);
        ids.add(match.id);
      }
    }
    return ids;
  });

  const [tick, setTick] = createSignal(0);
  const ticker = setInterval(() => setTick(t => t + 1), 60_000);
  onCleanup(() => clearInterval(ticker));

  const isToday = () => {
    const day = tournamentDays()[activeDay() - 1];
    return !!day && matchDay(day) === matchDay(istWallNow());
  };
  const liveTime = () => {
    tick();
    return dayMatches().find(match => matchState(match) === "live")?.time;
  };
  const nextTime = () => {
    tick();
    return dayMatches().find(
      match =>
        Date.parse(match.time) > istWallNow() && matchState(match) !== "live"
    )?.time;
  };
  const anchorTime = () => (isToday() ? (liveTime() ?? nextTime()) : undefined);

  const slotLabel = time => {
    const clock = matchClock(time);
    if (!isToday()) return clock;
    if (time === liveTime()) return `Now · ${clock}`;
    if (time === nextTime()) return `Next · ${clock}`;
    return Date.parse(time) > istWallNow()
      ? `Later · ${clock}`
      : `Earlier today · ${clock}`;
  };

  const jumpToNow = () =>
    document
      .querySelector("[data-slot-anchor]")
      ?.scrollIntoView({ block: "start" });

  const [jumpDecided, setJumpDecided] = createSignal(false);
  createEffect(() => {
    if (
      jumpDecided() ||
      activeDay() === null ||
      !matchesQuery.isSuccess ||
      !doneBuildingScheduleMap() ||
      !(fieldsQuery.isSuccess || fieldsQuery.isError)
    )
      return;
    setJumpDecided(true);
    if (linkedMatch !== null) {
      const landWhenReady = tries =>
        (pending = requestAnimationFrame(() => {
          const el = document.getElementById(linkedMatch);
          if (el) {
            el.scrollIntoView({ block: "center" });
            setFlash(linkedMatch);
          } else if (tries) landWhenReady(tries - 1);
        }));
      landWhenReady(10);
    } else if (
      !filtered() &&
      isToday() &&
      dayMatches()[0]?.time !== anchorTime()
    ) {
      requestAnimationFrame(jumpToNow);
    }
  });

  const dayTabs = createMemo(() => {
    return tournamentDays().map((_, i) => ({
      id: i + 1,
      label: `Day ${i + 1}`
    }));
  });

  const mapFieldIdToField = fields => {
    let newFieldsMap = {};
    fields?.map(field => {
      newFieldsMap[field.id] = field;
    });
    return newFieldsMap;
  };

  createEffect(() => {
    if (matchesQuery.status === "success" && !matchesQuery.data?.message) {
      setMatchDayTimeFieldMap(reconcile({}));
      setDayFieldMap(reconcile({}));
      matchesQuery.data?.map(match => {
        if (match.time && match.field && visible(match)) {
          const day = new Date(Date.parse(match.time)).toLocaleDateString(
            "en-US",
            {
              year: "numeric",
              month: "short",
              day: "numeric",
              timeZone: "UTC"
            }
          );
          const startTime = new Date(Date.parse(match.time));
          const endTime = new Date(
            startTime.getTime() + match.duration_mins * 60000
          );
          setMatchDayTimeFieldMap(day, {});
          setMatchDayTimeFieldMap(day, startTime, {});
          setMatchDayTimeFieldMap(day, startTime, endTime, {});
          setMatchDayTimeFieldMap(
            day,
            startTime,
            endTime,
            match.field?.id,
            match
          );

          setDayFieldMap(day, {});
          setDayFieldMap(day, match.field?.id, true);
        }
      });
      setDoneBuildingScheduleMap(true);
    }
  });

  const matchCard = match => (
    <div
      id={match.id}
      class={clsx(
        matchWrap,
        "transition-colors",
        flash() == match.id && "!bg-field-indigo-50",
        matchCardColorToBorderColorMap[getMatchCardColor(match)]
      )}
    >
      <MatchCard
        match={match}
        tournamentSlug={params.slug}
        tournamentType={tournament()?.event?.type}
        seeded={tournament()?.seeded}
        useUCRegistrations={tournament()?.use_uc_registrations}
        bothTeamsClickable
      />
    </div>
  );

  return (
    <Show when={!tournamentQuery.isLoading} fallback={<SchedulePageSkeleton />}>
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
          title="Schedule"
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

        <PillTabs
          tabs={dayTabs()}
          activeTab={activeDay}
          onTabChange={setActiveDay}
          align="start"
        />

        <div class="mb-3 flex flex-wrap items-center gap-2">
          <label class="sr-only" for="team-filter">
            Team
          </label>
          <div class="w-full sm:w-64">
            <select
              id="team-filter"
              class={selectClass}
              onChange={e =>
                setSearchParams(
                  { team: e.currentTarget.value || undefined },
                  { replace: true }
                )
              }
            >
              <option value="" selected={!filtered()}>
                All teams
              </option>
              <Show when={following.all().length}>
                <option value="following" selected={followingOnly()}>
                  ☆ Following
                </option>
              </Show>
              <For each={tournamentQuery.data?.teams}>
                {team => (
                  <option value={team.slug} selected={team.slug === teamSlug()}>
                    {team.name}
                  </option>
                )}
              </For>
            </select>
          </div>
          <Show when={isToday() && anchorTime()}>
            <button
              type="button"
              class={clsx(
                chip,
                chipTone.indigo,
                "min-h-[44px] px-4 hover:bg-field-indigo-50"
              )}
              onClick={jumpToNow}
            >
              <Show when={liveTime()}>
                <span class="livedot h-2 w-2 rounded-full bg-field-marigold-500" />
              </Show>
              Now
            </button>
          </Show>
          <StaleChip
            query={rawMatchesQuery}
            live={isLive(
              tournamentQuery.data?.status,
              tournamentQuery.data?.event?.start_date
            )}
          />
        </div>

        <Show when={matchesQuery.isError}>
          <LoadError
            role="alert"
            class="mb-4"
            message="Couldn't load the schedule."
            onRetry={() => matchesQuery.refetch()}
          />
        </Show>

        <For each={tournamentDays()}>
          {(day, i) => (
            <Show when={activeDay() === i() + 1}>
              <div class="py-2">
                <Show
                  when={doneBuildingScheduleMap() || matchesQuery.isError}
                  fallback={<DayScheduleSkeleton />}
                />
                <For each={Object.keys(matchDayTimeFieldMap).sort()}>
                  {day2 => (
                    <Show
                      when={sameDay(day, new Date(Date.parse(day2 + " GMT")))}
                    >
                      <div class="mb-8">
                        <Switch>
                          <Match
                            when={fieldsQuery.isError && !fieldsQuery.data}
                          >
                            <LoadError
                              role="alert"
                              message="Couldn't load the fields."
                              onRetry={() => fieldsQuery.refetch()}
                            />
                          </Match>
                          <Match when={fieldsQuery.data}>
                            <ScheduleTable
                              dayFieldMap={dayFieldMap}
                              day={day2}
                              matchDayTimeFieldMap={matchDayTimeFieldMap}
                              setFlash={setFlash}
                              seeded={tournamentQuery.data?.seeded}
                              tournamentSlug={params.slug}
                              fieldsMap={mapFieldIdToField(fieldsQuery.data)}
                            />
                          </Match>
                        </Switch>
                        <p class="mt-2 text-xs text-gray-500">
                          * SW A, SW B - Swiss Group A, B | CP - Cross Pool | B
                          - Brackets
                        </p>
                      </div>
                    </Show>
                  )}
                </For>
                <Show
                  when={
                    matchesQuery.isSuccess &&
                    dayMatches().length === 0 &&
                    !showUnscheduled()
                  }
                >
                  <EmptyState
                    title={
                      filtered()
                        ? "No matches for this team on this day"
                        : "No matches on this day yet"
                    }
                  />
                </Show>
                <Show
                  when={matchesQuery.isSuccess}
                  fallback={
                    <Show when={!matchesQuery.isError}>
                      <TournamentMatchesSkeleton />
                    </Show>
                  }
                >
                  <div class="stagger">
                    <For each={dayMatches()}>
                      {match => (
                        <>
                          <Show when={firstInSlot().has(match.id)}>
                            <h3
                              class="mb-2 mt-4 scroll-mt-4 font-display text-sm font-bold text-gray-900 first:mt-0"
                              attr:data-slot-anchor={
                                match.time === anchorTime() ? "" : undefined
                              }
                            >
                              {slotLabel(match.time)}
                            </h3>
                          </Show>
                          {matchCard(match)}
                        </>
                      )}
                    </For>
                    <Show when={showUnscheduled()}>
                      <h3 class="mb-2 mt-4 font-display text-sm font-bold text-gray-900">
                        Time to be announced
                      </h3>
                      <For each={unscheduled()}>
                        {match => matchCard(match)}
                      </For>
                    </Show>
                  </div>
                </Show>
              </div>
            </Show>
          )}
        </For>
      </Show>
    </Show>
  );
};

const TournamentSchedule = () => {
  const params = useParams();
  return (
    <SeedProvider slug={params.slug}>
      <TournamentSchedulePage />
    </SeedProvider>
  );
};

export default TournamentSchedule;
