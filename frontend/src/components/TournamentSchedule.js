import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { trophy } from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  Show,
  Switch
} from "solid-js";
import { createStore, reconcile } from "solid-js/store";

import { matchCardColorToBorderColorMap } from "../colors";
import {
  fetchFieldsByTournamentSlug,
  fetchMatchesBySlug,
  fetchTournamentBySlug
} from "../queries";
import { useQueryData, useStableQuery } from "../queryData";
import DayScheduleSkeleton, {
  SchedulePageSkeleton
} from "../skeletons/Schedule";
import { TournamentMatches as TournamentMatchesSkeleton } from "../skeletons/TournamentMatch";
import { isLive, matchWrap } from "../ui";
import {
  getMatchCardColor,
  getTournamentBreadcrumbName,
  todayIST
} from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import MatchCard from "./match/MatchCard";
import PillTabs from "./tabs/PillTabs";
import ScheduleTable from "./tournament/ScheduleTable";
import EmptyState from "./ui/EmptyState";
import FetchNotFound from "./ui/FetchNotFound";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";

const TournamentSchedule = () => {
  const params = useParams();
  const [tournamentDays, setTournamentDays] = createSignal([]);
  const [flash, setFlash] = createSignal(-1);
  const [matchDayTimeFieldMap, setMatchDayTimeFieldMap] = createStore({});
  const [dayFieldMap, setDayFieldMap] = createStore({});
  const [doneBuildingScheduleMap, setDoneBuildingScheduleMap] =
    createSignal(false);
  const [activeDay, setActiveDay] = createSignal(null);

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
  const tournament = useQueryData(tournamentQuery, () => [
    "tournaments",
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

  createEffect(() => {
    const days = tournamentDays();
    if (days.length > 0 && activeDay() === null) {
      const today = todayIST();
      const todayUTC = new Date(
        Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
      );
      const todayIndex = days.findIndex(day => sameDay(day, todayUTC));
      setActiveDay(todayIndex >= 0 ? todayIndex + 1 : 1);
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
        if (match.time && match.field) {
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

  return (
    <Show when={!tournamentQuery.isLoading} fallback={<SchedulePageSkeleton />}>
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

        <PillTabs
          tabs={dayTabs()}
          activeTab={activeDay}
          onTabChange={setActiveDay}
          align="start"
        />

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
                          <Match when={fieldsQuery.isError}>
                            <LoadError
                              role="alert"
                              message="Couldn't load the fields."
                              onRetry={() => fieldsQuery.refetch()}
                            />
                          </Match>
                          <Match when={fieldsQuery.isSuccess}>
                            <ScheduleTable
                              dayFieldMap={dayFieldMap}
                              day={day2}
                              matchDayTimeFieldMap={matchDayTimeFieldMap}
                              setFlash={setFlash}
                              seeded={tournamentQuery.data?.seeded}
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
                    matchesQuery.data?.filter(match =>
                      sameDay(day, new Date(Date.parse(match.time)))
                    ).length === 0
                  }
                >
                  <EmptyState title="No matches on this day yet" />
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
                    <For each={matchesQuery.data}>
                      {match => (
                        <Show
                          when={sameDay(day, new Date(Date.parse(match.time)))}
                        >
                          <div
                            id={match.id}
                            class={clsx(
                              matchWrap,
                              "transition-colors",
                              flash() == match.id && "!bg-field-indigo-50",
                              matchCardColorToBorderColorMap[
                                getMatchCardColor(match)
                              ]
                            )}
                          >
                            <MatchCard
                              match={match}
                              tournamentSlug={params.slug}
                              tournamentType={tournament()?.event?.type}
                              seeded={tournament()?.seeded}
                              useUCRegistrations={
                                tournament()?.use_uc_registrations
                              }
                              bothTeamsClickable
                            />
                          </div>
                        </Show>
                      )}
                    </For>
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

export default TournamentSchedule;
