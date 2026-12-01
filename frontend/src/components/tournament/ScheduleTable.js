import { Icon } from "solid-heroicons";
import { videoCamera } from "solid-heroicons/solid-mini";
import {
  createMemo,
  createSignal,
  For,
  onCleanup,
  onMount,
  Show
} from "solid-js";

import { matchClock, matchState } from "../../homeTones";
import { table } from "../../ui";
import MatchHeader from "../match/MatchHeader";

const teamNames = match =>
  `${match.team_1?.name ?? "TBD"} v ${match.team_2?.name ?? "TBD"}`;

const ScheduleTable = props => {
  const [atEnd, setAtEnd] = createSignal(true);
  let scroller;
  const checkEnd = () =>
    setAtEnd(
      scroller.scrollLeft + scroller.clientWidth >= scroller.scrollWidth - 1
    );
  onMount(() => {
    checkEnd();
    const observer = new ResizeObserver(checkEnd);
    observer.observe(scroller);
    onCleanup(() => observer.disconnect());
  });
  const fieldIdsSortedByName = createMemo(() => {
    const fieldIds = Object.keys(props.dayFieldMap[props.day]);
    fieldIds.sort((a, b) =>
      props.fieldsMap[Number(a)]?.name < props.fieldsMap[Number(b)]?.name
        ? -1
        : 1
    );
    return fieldIds;
  });

  return (
    <div class="relative">
      <div ref={scroller} class={table.wrap} onScroll={checkEnd}>
        <table class={table.table}>
          <thead class="bg-gray-50 text-xs font-semibold tracking-wider text-gray-600">
            <tr>
              <th
                scope="col"
                class="sticky left-0 z-10 bg-gray-50 px-2 py-3 text-center uppercase"
              >
                Time
              </th>
              <For each={fieldIdsSortedByName()}>
                {fieldId => (
                  <th scope="col" class="px-2 py-3 text-center">
                    <span class="inline-flex content-center items-center gap-2 uppercase">
                      {props.fieldsMap[fieldId]?.name}
                      <Show when={props.fieldsMap[fieldId]?.is_broadcasted}>
                        <Icon
                          class="inline w-4 text-red-700"
                          path={videoCamera}
                        />
                      </Show>
                    </span>
                    <Show when={props.fieldsMap[fieldId]?.address}>
                      <Show
                        when={props.fieldsMap[fieldId]?.location_url}
                        fallback={
                          <span class="block font-normal normal-case">
                            {props.fieldsMap[fieldId]?.address}
                          </span>
                        }
                      >
                        <a
                          href={props.fieldsMap[fieldId]?.location_url}
                          target="_blank"
                          class="block cursor-pointer font-normal normal-case text-field-indigo-500 underline"
                        >
                          {props.fieldsMap[fieldId]?.address}
                        </a>
                      </Show>
                    </Show>
                  </th>
                )}
              </For>
            </tr>
          </thead>
          <tbody class={table.body}>
            <For
              each={Object.keys(props.matchDayTimeFieldMap[props.day]).sort(
                (a, b) => new Date(a) - new Date(b)
              )}
            >
              {startTime => (
                <For
                  each={Object.keys(
                    props.matchDayTimeFieldMap[props.day][startTime]
                  ).sort((a, b) => new Date(a) - new Date(b))}
                >
                  {endTime => (
                    <tr class="bg-white">
                      <th
                        scope="row"
                        class="sticky left-0 z-10 whitespace-nowrap bg-white px-2 py-2 text-center text-xs font-medium text-gray-600"
                      >
                        <span class="font-bold text-gray-900">
                          {matchClock(startTime)}
                        </span>
                        <hr class="my-2 h-px border-0 bg-gray-200" />
                        {matchClock(endTime)}
                      </th>
                      <For each={fieldIdsSortedByName()}>
                        {fieldId => (
                          <td class="whitespace-nowrap px-2 py-3 text-xs">
                            <Show
                              when={
                                props.matchDayTimeFieldMap[props.day][
                                  startTime
                                ][endTime][fieldId]
                              }
                            >
                              {(() => {
                                const match = () =>
                                  props.matchDayTimeFieldMap[props.day][
                                    startTime
                                  ][endTime][fieldId];
                                return (
                                  <>
                                    <MatchHeader
                                      match={match()}
                                      showSeed={true}
                                      seeded={props.seeded}
                                      showOrigin
                                      tournamentSlug={props.tournamentSlug}
                                      setFlash={props.setFlash}
                                      useSmallSwissName
                                    />
                                    <p
                                      class="mx-auto mt-1 flex max-w-[12rem] items-center justify-center gap-1.5 text-gray-600"
                                      title={teamNames(match())}
                                    >
                                      <Show
                                        when={matchState(match()) === "live"}
                                      >
                                        <span
                                          role="img"
                                          aria-label="Live"
                                          class="live-red h-2 w-2 flex-none rounded-full bg-red-600"
                                        />
                                      </Show>
                                      <span class="truncate">
                                        {teamNames(match())}
                                      </span>
                                    </p>
                                    <Show
                                      when={matchState(match()) === "awaiting"}
                                    >
                                      <p class="mt-0.5 text-center text-[11px] font-semibold text-gray-600">
                                        Awaiting score
                                      </p>
                                    </Show>
                                  </>
                                );
                              })()}
                            </Show>
                          </td>
                        )}
                      </For>
                    </tr>
                  )}
                </For>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <div
        aria-hidden="true"
        class="pointer-events-none absolute inset-y-px right-px w-8 rounded-r-2xl bg-gradient-to-l from-white to-transparent transition-opacity duration-150"
        classList={{ "opacity-0": atEnd() }}
      />
    </div>
  );
};

export default ScheduleTable;
