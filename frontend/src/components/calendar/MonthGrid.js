import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { createEffect, createMemo, For, Index, on, Show } from "solid-js";

import { ink, matchClock, tint } from "../../homeTones";
import {
  followedTeamIdsFromStorage,
  isBar,
  kindOf,
  longDay,
  monthWeeks,
  weekLanes
} from "./calendarModel";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MINIS = 2;

const BAR = {
  green: ["bg-field-green-500", "bg-field-green-700"],
  indigo: ["bg-field-indigo-500", "bg-field-indigo-700"],
  saffron: ["bg-field-saffron-700", "bg-orange-800"],
  marigold: ["bg-field-marigold-700", "bg-yellow-800"],
  peacock: ["bg-field-peacock-700", "bg-field-indigo-700"],
  gray: ["bg-gray-600", "bg-gray-800"],
  transfer: ["bg-[#3D56AA]", "bg-field-indigo-700"]
};

const barTone = item => {
  if (item.kind === "series_transfer") return BAR.transfer;
  const { tone } = kindOf(item.kind);
  return BAR[tone === "red" ? "marigold" : tone] ?? BAR.gray;
};

const addDays = (day, n) =>
  new Date(Date.parse(`${day}T00:00:00Z`) + n * 864e5)
    .toISOString()
    .slice(0, 10);

const shiftMonth = (day, by) => {
  const [y, m, d] = day.split("-").map(Number);
  const last = new Date(Date.UTC(y, m - 1 + by + 1, 0)).getUTCDate();
  return new Date(Date.UTC(y, m - 1 + by, Math.min(d, last)))
    .toISOString()
    .slice(0, 10);
};

const weekday = day => (new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7;

const opponent = (match, followed) => {
  const [a, b] = [match.team_1, match.team_2];
  const mine = [match.my_team, ...followed].find(
    id => id === a.id || id === b.id
  );
  if (mine === a.id) return b.name;
  if (mine === b.id) return a.name;
  return `${a.name} v ${b.name}`;
};

const matchTime = start => {
  const [h, m] = matchClock(start)
    .replace(/\s?[ap]m$/i, "")
    .split(":");
  return `${h}:${m ?? "00"}`;
};

const miniText = (item, followed) =>
  item.kind === "match"
    ? `${matchTime(item.start)} ${opponent(item.extra.match, followed)}`
    : item.title;

const Bar = props => {
  const b = () => props.bar;
  const tone = () => barTone(b().item);
  return (
    <button
      type="button"
      data-cal-bar={b().item.kind}
      aria-label={`${kindOf(b().item.kind).label}: ${b().item.title}`}
      onClick={() => props.onSelect(b().item)}
      style={{
        "grid-column": `${b().startCol} / span ${b().span}`,
        "grid-row": b().lane + 2
      }}
      class={clsx(
        "lift relative z-[1] flex h-[22px] items-center overflow-hidden whitespace-nowrap py-0 text-left text-[12.5px] font-bold text-white",
        tone()[0],
        b().startsHere ? "ml-1 rounded-l-md pl-3.5" : "pl-2",
        b().endsHere ? "mr-1 rounded-r-md pr-3.5" : "pr-2"
      )}
    >
      <Show when={b().startsHere}>
        <span
          aria-hidden="true"
          class={clsx("absolute inset-y-0 left-0 w-[9px]", tone()[1])}
        />
      </Show>
      <Show when={b().endsHere}>
        <span
          aria-hidden="true"
          class={clsx("absolute inset-y-0 right-0 w-[9px]", tone()[1])}
        />
      </Show>
      <span class="truncate">
        {b().startsHere ? "" : "‹ "}
        {b().item.title}
      </span>
    </button>
  );
};

const Mini = props => {
  const kind = () => kindOf(props.item.kind);
  return (
    <button
      type="button"
      aria-label={`${kind().label}: ${props.item.title}`}
      onClick={() => props.onSelect(props.item)}
      class={clsx(
        "lift pointer-events-auto relative z-[1] flex min-h-[24px] items-center gap-1 rounded-md px-1.5 text-left text-[12.5px] font-bold",
        tint[kind().tone],
        ink[kind().tone]
      )}
    >
      <Icon
        path={kind().icon}
        aria-hidden="true"
        class="h-3.5 w-3.5 flex-none"
      />
      <span class="truncate">{miniText(props.item, props.followed)}</span>
    </button>
  );
};

const MonthGrid = props => {
  let grid;
  let moved = false;
  const followed = followedTeamIdsFromStorage();
  const weeks = createMemo(() => monthWeeks(props.month));
  const items = createMemo(() => [
    ...new Set(
      [...props.groups.values()].flatMap(list => list.map(o => o.item))
    )
  ]);

  const focusDay = day =>
    requestAnimationFrame(() =>
      grid?.querySelector(`[data-day="${day}"]`)?.focus()
    );
  createEffect(
    on(
      () => props.day,
      day => {
        if (moved) focusDay(day);
        moved = false;
      },
      { defer: true }
    )
  );

  const go = (day, replace) => {
    moved = day !== props.day;
    props.onSelectDay(day, replace);
  };
  const onKeyDown = e => {
    if (!e.target.matches("[role=gridcell]")) return;
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const day = props.day;
    const week = weekday(day);
    const target = {
      ArrowLeft: () => addDays(day, -1),
      ArrowRight: () => addDays(day, 1),
      ArrowUp: () => addDays(day, -7),
      ArrowDown: () => addDays(day, 7),
      Home: () => addDays(day, -week),
      End: () => addDays(day, 6 - week),
      PageUp: () => shiftMonth(day, -1),
      PageDown: () => shiftMonth(day, 1),
      t: () => props.today,
      T: () => props.today
    }[e.key]?.();
    if (!target) return;
    e.preventDefault();
    go(target, !e.key.startsWith("Page") && target.startsWith(props.month));
  };

  const count = day => props.groups.get(day)?.length ?? 0;

  return (
    <div
      ref={grid}
      role="grid"
      aria-label={new Date(`${props.month}-01T00:00:00Z`).toLocaleDateString(
        "en-US",
        { timeZone: "UTC", month: "long", year: "numeric" }
      )}
      onKeyDown={onKeyDown}
      class="overflow-hidden rounded-2xl border border-gray-200 bg-white"
    >
      <div
        role="row"
        class="grid grid-cols-7 border-b border-gray-200 bg-gray-50"
      >
        <For each={WEEKDAYS}>
          {w => (
            <span
              role="columnheader"
              class="px-3 py-2.5 text-[13px] font-bold text-gray-600"
            >
              {w}
            </span>
          )}
        </For>
      </div>
      <For each={weeks()}>
        {week => {
          const lanes = createMemo(() => weekLanes(items(), week));
          const laneCount = () =>
            lanes().reduce((n, b) => Math.max(n, b.lane + 1), 0);
          return (
            <div
              role="row"
              class="relative grid grid-cols-7 border-t border-gray-200 first:border-t-0"
              style={{
                "grid-template-rows": `38px ${laneCount() ? `repeat(${laneCount()}, 24px) ` : ""}minmax(52px, auto)`,
                "min-height": "124px"
              }}
            >
              <For each={week}>
                {(day, i) => {
                  const inMonth = day.startsWith(props.month);
                  const selected = () => day === props.day;
                  return (
                    <>
                      <button
                        type="button"
                        role="gridcell"
                        data-day={day}
                        tabindex={selected() ? 0 : -1}
                        aria-selected={selected()}
                        aria-label={`${longDay(day)}${day === props.today ? ", today" : ""}, ${count(day) ? `${count(day)} ${count(day) > 1 ? "things" : "thing"}` : "nothing on"}`}
                        onClick={() => go(day, true)}
                        style={{ "grid-column": i() + 1, "grid-row": "1 / -1" }}
                        class={clsx(
                          "block text-left hover:bg-gray-50 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-field-indigo-500",
                          i() > 0 && "border-l border-gray-200",
                          !inMonth && "bg-gray-50/70",
                          selected() &&
                            "bg-field-indigo-50 ring-2 ring-inset ring-field-indigo-500"
                        )}
                      />
                      <div
                        aria-hidden="true"
                        style={{ "grid-column": i() + 1, "grid-row": 1 }}
                        class="pointer-events-none z-[1] flex items-center px-2 pb-0.5 pt-1.5"
                      >
                        <span
                          data-cal-today={day === props.today || undefined}
                          class={clsx(
                            "grid h-[30px] w-[30px] place-items-center rounded-full text-sm font-bold",
                            inMonth ? "text-gray-900" : "text-gray-500",
                            day === props.today &&
                              "ring-2 ring-field-marigold-500 ring-offset-1"
                          )}
                        >
                          {+day.slice(8)}
                        </span>
                      </div>
                    </>
                  );
                }}
              </For>
              <Index each={lanes()}>
                {bar => <Bar bar={bar()} onSelect={props.setSelected} />}
              </Index>
              <For each={week}>
                {(day, i) => {
                  const singles = () =>
                    (props.groups.get(day) ?? [])
                      .map(o => o.item)
                      .filter(item => !isBar(item));
                  return (
                    <div
                      style={{
                        "grid-column": i() + 1,
                        "grid-row": laneCount() + 2
                      }}
                      class="pointer-events-none z-[1] flex flex-col gap-[3px] self-start px-1 pb-1.5 pt-0.5"
                    >
                      <For each={singles().slice(0, MINIS)}>
                        {item => (
                          <Mini
                            item={item}
                            followed={followed}
                            onSelect={props.setSelected}
                          />
                        )}
                      </For>
                      <Show when={singles().length > MINIS}>
                        <button
                          type="button"
                          onClick={() => go(day, true)}
                          class="pointer-events-auto relative z-[1] min-h-[24px] rounded-md px-1.5 text-left text-[12.5px] font-bold text-gray-700 hover:bg-gray-100"
                        >
                          +{singles().length - MINIS} more
                        </button>
                      </Show>
                    </div>
                  );
                }}
              </For>
            </div>
          );
        }}
      </For>
    </div>
  );
};

export default MonthGrid;
