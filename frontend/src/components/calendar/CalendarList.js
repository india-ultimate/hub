import clsx from "clsx";
import { Icon } from "solid-heroicons";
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

import {
  clock,
  ink,
  istWallNow,
  matchClock,
  matchState,
  tint
} from "../../homeTones";
import { divisionName } from "../../ui";
import { Disc } from "../home/disc";
import EmptyState from "../ui/EmptyState";
import TeamLogo from "../ui/TeamLogo";
import { kindOf, longDay, reveal } from "./calendarModel";

const DAY_MS = 864e5;

const dayHeading = day => {
  const d = new Date(`${day}T00:00:00Z`);
  const part = opts =>
    d.toLocaleDateString("en-US", { timeZone: "UTC", ...opts });
  return `${part({ weekday: "short" })} ${+day.slice(8)} ${part({ month: "short" })}`.toUpperCase();
};

const plain = text => text.replace(":00 ", " ");

const meta = (occ, item) => {
  const bits = [];
  if (item.kind === "match") {
    bits.push(
      `${plain(matchClock(item.start))}–${plain(matchClock(item.end))}`,
      item.extra.match?.field?.name,
      item.extra.tournament?.title
    );
  } else if (item.kind === "election") {
    const at = occ.edge === "e" ? item.end : item.start;
    bits.push(`${occ.note} ${plain(clock(at))}`);
  } else if (item.kind === "tournament") {
    bits.push(
      occ.note,
      divisionName[item.extra.tournament?.type],
      item.location
    );
  } else {
    bits.push(occ.note, item.extra.tournament?.title);
  }
  return bits.filter(Boolean).join(" · ");
};

const asMatch = item => ({
  ...item.extra.match,
  time: item.start,
  duration_mins: (Date.parse(item.end) - Date.parse(item.start)) / 60000
});

const untilStart = item => {
  const mins = Math.round((Date.parse(item.start) - istWallNow()) / 60000);
  const hours = mins >= 60 ? `${Math.floor(mins / 60)}h ` : "";
  return `in ${hours}${mins % 60}m`;
};

const badge = (occ, item, day, today) => {
  if (item.kind === "match") {
    const state = matchState(asMatch(item));
    const score = item.extra.match?.score?.join("–");
    if (state === "live") return { live: score ? `Live ${score}` : "Live" };
    if (score) return { chip: score };
    if (state === "scheduled" && day === today)
      return { text: untilStart(item) };
    return null;
  }
  if (item.kind === "tournament" && day === today) return { live: "On now" };
  const left = (Date.parse(day) - Date.parse(today)) / DAY_MS;
  if (
    (kindOf(item.kind).group === "deadlines" || occ.edge === "e") &&
    left >= 0 &&
    left <= 10
  )
    return {
      text: left === 0 ? "today" : left === 1 ? "tomorrow" : `${left} days`,
      tone: true
    };
  return null;
};

const Badge = props => {
  const b = () => badge(props.occ, props.occ.item, props.day, props.today);
  return (
    <Show when={b()}>
      <span
        class={clsx(
          "inline-flex items-center gap-1.5 whitespace-nowrap text-[13px] font-bold",
          b().live
            ? "text-red-700"
            : b().tone
              ? ink[kindOf(props.occ.item.kind).tone]
              : "text-gray-600"
        )}
      >
        <Show when={b().live}>
          <span class="livedot h-2 w-2 rounded-full bg-red-600" />
        </Show>
        <Show when={b().chip} fallback={b().live ?? b().text}>
          <span class="rounded-lg bg-gray-100 px-2 py-0.5 tabular-nums text-gray-900">
            {b().chip}
          </span>
        </Show>
      </span>
    </Show>
  );
};

const FIELD =
  "[background:linear-gradient(90deg,#076238_0_7px,#E7F5EE_7px_calc(100%-7px),#076238_calc(100%-7px))]";

const Tile = props => (
  <span
    aria-hidden="true"
    class={clsx(
      "grid h-10 w-10 flex-none place-items-center rounded-[11px]",
      props.item.kind === "tournament"
        ? FIELD
        : `${tint[props.tone]} ${ink[props.tone]}`,
      props.past && "opacity-60"
    )}
  >
    <Show
      when={props.item.kind === "match"}
      fallback={
        <Show when={props.item.kind !== "tournament"}>
          <Icon path={props.icon} class="h-5 w-5" />
        </Show>
      }
    >
      <Disc size={26} />
    </Show>
  </span>
);

const Row = props => {
  const item = () => props.occ.item;
  const kind = () => kindOf(item().kind);
  const past = () => props.day < props.today;
  const text = () => meta(props.occ, item());
  const match = () => (item().kind === "match" ? item().extra.match : null);
  return (
    <li>
      <button
        type="button"
        data-id={item().uid}
        aria-label={`${kind().label}: ${item().title}, ${longDay(props.day)}, ${text()}`}
        onClick={() => props.onSelect(item())}
        class={clsx(
          "lift flex min-h-[64px] w-full items-center gap-3 rounded-2xl border p-3 text-left",
          props.selected?.uid === item().uid
            ? "border-field-indigo-500 bg-white"
            : past()
              ? "border-gray-100 bg-gray-50"
              : "border-gray-200 bg-white"
        )}
      >
        <Tile
          item={item()}
          tone={kind().tone}
          icon={kind().icon}
          past={past()}
        />
        <span class="flex min-w-0 flex-1 flex-col gap-0.5">
          <span
            class={clsx(
              "flex items-center gap-1.5 text-[15.5px] font-bold leading-snug [overflow-wrap:anywhere]",
              past() ? "text-gray-700" : "text-gray-900"
            )}
          >
            <Show when={match()}>
              <span class="flex flex-none">
                <TeamLogo
                  team={{ ...match().team_1, image: match().team_1.logo }}
                  class="!h-6 !w-6 !text-[10px]"
                  ring="ring-white"
                />
                <TeamLogo
                  team={{ ...match().team_2, image: match().team_2.logo }}
                  class="-ml-2 !h-6 !w-6 !text-[10px]"
                  ring="ring-white"
                />
              </span>
            </Show>
            <span>{item().title}</span>
          </span>
          <span class="text-[13.5px] text-gray-600">{text()}</span>
          <span class="mt-0.5 sm:hidden">
            <Badge occ={props.occ} day={props.day} today={props.today} />
          </span>
        </span>
        <span class="hidden flex-none sm:block">
          <Badge occ={props.occ} day={props.day} today={props.today} />
        </span>
      </button>
    </li>
  );
};

const CalendarList = props => {
  const [stagger, setStagger] = createSignal(true);
  let timer;
  createEffect(
    on(
      () => props.month,
      () => {
        setStagger(true);
        clearTimeout(timer);
        timer = setTimeout(() => setStagger(false), 800);
      }
    )
  );

  const [showEarlier, setShowEarlier] = createSignal(false);
  createEffect(
    on(
      () => props.month,
      () => setShowEarlier(false),
      { defer: true }
    )
  );

  const inMonth = createMemo(() =>
    [...props.groups].filter(([day]) => day.startsWith(props.month))
  );
  const hidden = createMemo(() =>
    showEarlier() || props.day || !props.today.startsWith(props.month)
      ? 0
      : inMonth().filter(([day]) => day < props.today).length
  );
  const days = createMemo(() =>
    inMonth()
      .map(([day]) => day)
      .filter(day => !hidden() || day >= props.today)
  );

  let revealed = "";
  createEffect(() => {
    const key = `${props.month} ${props.day}`;
    if (!props.day || !days().length || revealed === key) return;
    revealed = key;
    const [list, target] = [days(), props.day];
    queueMicrotask(() => reveal(list, target));
  });
  onCleanup(() => clearTimeout(timer));

  return (
    <Show
      when={inMonth().length}
      fallback={
        <EmptyState title="Nothing on" body="Good weekend for a pickup game." />
      }
    >
      <section aria-label="Calendar" class={clsx(stagger() && "stagger")}>
        <Show when={hidden()}>
          <button
            type="button"
            onClick={() => setShowEarlier(true)}
            class="mt-2 inline-flex min-h-[44px] items-center rounded-xl px-3.5 text-sm font-bold text-field-peacock-700 hover:bg-gray-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500"
          >
            {`Show ${hidden()} earlier day${hidden() > 1 ? "s" : ""} this month`}
          </button>
        </Show>
        <For each={days()}>
          {day => (
            <div>
              <h2
                id={`d-${day}`}
                class={clsx(
                  "sticky top-0 z-10 flex items-center gap-2 bg-white pb-2 pt-4 font-display text-sm font-bold tracking-wide",
                  day === props.today ? "text-gray-900" : "text-gray-600"
                )}
              >
                {dayHeading(day)}
                <Show when={day === props.today}>
                  <span class="rounded-full bg-field-marigold-500 px-2 py-0.5 text-xs tracking-normal text-gray-900">
                    Today
                  </span>
                </Show>
              </h2>
              <ul class="flex flex-col gap-2">
                <Index each={props.groups.get(day)}>
                  {occ => (
                    <Row
                      occ={occ()}
                      day={day}
                      today={props.today}
                      selected={props.selected}
                      onSelect={props.setSelected}
                    />
                  )}
                </Index>
              </ul>
            </div>
          )}
        </For>
      </section>
    </Show>
  );
};

export default CalendarList;
