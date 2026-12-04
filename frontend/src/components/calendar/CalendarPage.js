import { useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { rss } from "solid-heroicons/outline";
import { chevronLeft, chevronRight } from "solid-heroicons/solid-mini";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Index,
  on,
  onCleanup,
  Show
} from "solid-js";

import { istWallNow } from "../../homeTones";
import { fetchCalendar } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";
import { ThrowToToday } from "./art";
import CalendarFilters from "./CalendarFilters";
import CalendarList from "./CalendarList";
import {
  dayGroups,
  fetchWindow,
  followedTeamIdsFromStorage,
  kindOf,
  longDay,
  parseState,
  reveal,
  toSearch
} from "./calendarModel";
import Row from "./CalendarRow";
import FollowDialog from "./FollowDialog";
import ItemPanel from "./ItemPanel";
import MonthGrid from "./MonthGrid";
import MonthStrip from "./MonthStrip";

const WIDE = "(min-width: 1024px)";

const shiftMonth = (month, by) => {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1 + by, 1)).toISOString().slice(0, 7);
};

const monthLabel = month =>
  new Date(`${month}-01T00:00:00Z`).toLocaleDateString("en-US", {
    timeZone: "UTC",
    month: "long",
    year: "numeric"
  });

const square =
  "grid h-11 w-11 place-items-center rounded-xl text-gray-900 hover:bg-gray-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500";
const outlined =
  "inline-flex min-h-[44px] items-center justify-center rounded-xl border border-gray-300 bg-white px-4 text-sm font-bold text-gray-900 hover:bg-gray-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500";

const CalendarPage = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const media = window.matchMedia(WIDE);
  const [isWide, setIsWide] = createSignal(media.matches);
  const onChange = e => setIsWide(e.matches);
  media.addEventListener("change", onChange);
  onCleanup(() => media.removeEventListener("change", onChange));

  const state = createMemo(() => parseState(searchParams, isWide()));
  const setState = (patch, replace = false) =>
    setSearchParams(toSearch({ ...state(), ...patch }, isWide()), {
      replace,
      scroll: false
    });
  const goMonth = month => {
    if (month !== state().month) setState({ month, day: null });
  };
  const pick = day => {
    const month = day.slice(0, 7);
    setState({ month, day }, month === state().month);
    requestAnimationFrame(() =>
      reveal(
        [...groups().keys()].filter(d => d.startsWith(month)),
        day
      )
    );
  };

  let content;
  createEffect(
    on(
      () => state().month,
      (month, prev) => {
        content?.classList.remove("cal-slide-next", "cal-slide-prev");
        void content?.offsetWidth;
        content?.classList.add(
          month > prev ? "cal-slide-next" : "cal-slide-prev"
        );
      },
      { defer: true }
    )
  );

  let pending;
  onCleanup(() => cancelAnimationFrame(pending));
  const goToday = from => {
    cancelAnimationFrame(pending);
    const todayMonth = today().slice(0, 7);
    if (todayMonth === state().month) pick(today());
    else goMonth(todayMonth);
    const throwWhenReady = tries =>
      (pending = requestAnimationFrame(() => {
        const to = content?.querySelector("[data-cal-today]");
        if (state().month === todayMonth && to) ThrowToToday(from, to);
        else if (tries) throwWhenReady(tries - 1);
      }));
    throwWhenReady(10);
  };

  const [teams] = createSignal(followedTeamIdsFromStorage());
  const query = createQuery(
    () => {
      const { from, to } = fetchWindow(state().month);
      return ["calendar", from, to, teams().join(",")];
    },
    () => fetchCalendar({ ...fetchWindow(state().month), teams: teams() }),
    { keepPreviousData: true }
  );

  const today = () => new Date(istWallNow()).toISOString().slice(0, 10);
  const signedIn = () => query.data?.signed_in === true;
  const mine = () =>
    state().mine ?? (signedIn() && query.data?.has_mine === true);
  const groups = createMemo(() =>
    dayGroups(
      (query.data?.items ?? []).filter(
        item =>
          state().show.has(kindOf(item.kind).group) &&
          (!mine() || item.mine === true)
      )
    )
  );
  const [selected, setSelected] = createSignal(null);
  const [following, setFollowing] = createSignal(false);
  let deepLinked = false;
  createEffect(() => {
    const items = query.data?.items;
    if (!items || deepLinked) return;
    deepLinked = true;
    const uid = window.location.hash.slice(1);
    const found = uid && items.find(i => i.uid === uid);
    if (found) setSelected(found);
  });
  const closePanel = () => {
    setSelected(null);
    if (window.location.hash)
      history.replaceState(
        history.state,
        "",
        window.location.pathname + window.location.search
      );
  };
  const selectDay = (day, replace) =>
    setState({ month: day.slice(0, 7), day }, replace);
  const shownDay = () => {
    const { day, month } = state();
    if (day?.startsWith(month)) return day;
    return today().startsWith(month) ? today() : `${month}-01`;
  };

  return (
    <div>
      <PageTitle
        title="Calendar"
        tone="peacock"
        sub="Every tournament, deadline and match in one place."
        actions={
          <button
            id="calendar-follow"
            type="button"
            onClick={() => setFollowing(true)}
            class="inline-flex min-h-[44px] items-center justify-center gap-2 rounded-xl bg-field-indigo-500 px-5 text-sm font-bold text-white hover:bg-field-indigo-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500"
          >
            <Icon path={rss} aria-hidden="true" class="h-5 w-5" />
            Follow in your calendar
          </button>
        }
      />
      <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center sm:gap-1">
          <button
            type="button"
            aria-label="Previous month"
            class={square}
            onClick={() => goMonth(shiftMonth(state().month, -1))}
          >
            <Icon path={chevronLeft} aria-hidden="true" class="h-5 w-5" />
          </button>
          <p
            aria-live="polite"
            class="whitespace-nowrap px-0.5 text-center font-display text-lg font-bold text-gray-900 sm:min-w-[9.5ch] sm:px-1 sm:text-xl"
          >
            {monthLabel(state().month)}
          </p>
          <button
            type="button"
            aria-label="Next month"
            class={square}
            onClick={() => goMonth(shiftMonth(state().month, 1))}
          >
            <Icon path={chevronRight} aria-hidden="true" class="h-5 w-5" />
          </button>
          <button
            type="button"
            class={clsx(outlined, "ml-1 !px-3 sm:ml-2 sm:!px-4")}
            onClick={e => goToday(e.currentTarget)}
          >
            Today
          </button>
        </div>
        <div
          role="group"
          aria-label="View"
          class="hidden rounded-xl border border-gray-300 bg-white p-0.5 lg:inline-flex"
        >
          <For each={["month", "list"]}>
            {view => (
              <button
                type="button"
                aria-pressed={state().view === view}
                onClick={() => setState({ view }, true)}
                class={clsx(
                  "min-h-[44px] rounded-[10px] px-4 text-sm font-bold capitalize focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500",
                  state().view === view
                    ? "bg-gray-900 text-white"
                    : "text-gray-700 hover:bg-gray-50"
                )}
              >
                {view}
              </button>
            )}
          </For>
        </div>
      </div>
      <CalendarFilters
        state={state()}
        setState={setState}
        signedIn={signedIn()}
        mine={mine()}
      />
      <Show when={following()}>
        <FollowDialog
          signedIn={signedIn()}
          onClose={() => setFollowing(false)}
        />
      </Show>
      <ItemPanel item={selected()} day={state().day} onClose={closePanel} />
      <div ref={content}>
        <Show
          when={!query.isError || query.data}
          fallback={<LoadError illustrated onRetry={() => query.refetch()} />}
        >
          <Show
            when={query.data}
            fallback={
              <Loading label="Loading calendar">
                <Bar class="mb-4 h-72 w-full !rounded-2xl" />
                <For each={[0, 1, 2]}>
                  {() => <Bar class="mb-2 h-16 w-full !rounded-2xl" />}
                </For>
              </Loading>
            }
          >
            <Show
              when={isWide() && state().view === "month"}
              fallback={
                <div class="lg:grid lg:grid-cols-[340px_minmax(0,1fr)] lg:items-start lg:gap-7">
                  <div class="mb-1 lg:sticky lg:top-4">
                    <MonthStrip
                      month={state().month}
                      today={today()}
                      selected={state().day}
                      groups={groups()}
                      onPick={pick}
                    />
                  </div>
                  <CalendarList
                    month={state().month}
                    today={today()}
                    day={state().day}
                    groups={groups()}
                    selected={selected()}
                    setSelected={setSelected}
                  />
                </div>
              }
            >
              <div class="grid grid-cols-[minmax(0,1fr)_360px] items-start gap-6">
                <MonthGrid
                  month={state().month}
                  today={today()}
                  day={shownDay()}
                  groups={groups()}
                  onSelectDay={selectDay}
                  setSelected={setSelected}
                />
                <aside class="sticky top-4">
                  <h2 class="mb-2 flex items-center gap-2 font-display text-lg font-bold text-gray-900">
                    {longDay(shownDay())}
                    <Show when={shownDay() === today()}>
                      <span class="rounded-full bg-field-marigold-500 px-2 py-0.5 text-xs text-gray-900">
                        Today
                      </span>
                    </Show>
                  </h2>
                  <div aria-live="polite">
                    <Show
                      when={groups().get(shownDay())?.length}
                      fallback={
                        <p class="text-sm text-gray-600">
                          Nothing on this day.
                        </p>
                      }
                    >
                      <ul class="flex flex-col gap-2">
                        <Index each={groups().get(shownDay())}>
                          {occ => (
                            <Row
                              occ={occ()}
                              day={shownDay()}
                              today={today()}
                              selected={selected()}
                              onSelect={setSelected}
                            />
                          )}
                        </Index>
                      </ul>
                    </Show>
                  </div>
                </aside>
              </div>
            </Show>
          </Show>
        </Show>
      </div>
    </div>
  );
};

export default CalendarPage;
