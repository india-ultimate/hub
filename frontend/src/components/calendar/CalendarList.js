import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  on,
  onCleanup,
  Show
} from "solid-js";

import { clock, ink, matchClock, matchState, tint } from "../../homeTones";
import EmptyState from "../ui/EmptyState";
import TeamLogo from "../ui/TeamLogo";
import { itemDays, kindOf } from "./calendarModel";

const DAY_MS = 864e5;

const dayHeading = (day, today) => {
  const d = new Date(`${day}T00:00:00Z`);
  const part = opts =>
    d.toLocaleDateString("en-US", { timeZone: "UTC", ...opts });
  const text = `${part({ weekday: "short" })} ${+day.slice(8)} ${part({ month: "short" })}`;
  return day === today ? `${text} · Today` : text;
};

const NOTES = { election: ["Voting opens", "Voting closes"] };

const note = (item, day) => {
  const days = itemDays(item);
  if (days.length < 2) return "";
  if (item.kind === "tournament")
    return `Day ${days.indexOf(day) + 1} of ${days.length}`;
  const [opens, closes] = NOTES[item.kind] ?? ["Starts", "Ends"];
  return day === days[0] ? opens : closes;
};

const meta = (item, day) => {
  const bits = [];
  const text = note(item, day);
  if (item.kind === "match") {
    bits.push(`${matchClock(item.start)}–${matchClock(item.end)}`);
    bits.push(item.extra.match?.field?.name);
    bits.push(item.extra.tournament?.title);
  } else if (item.kind === "election") {
    const edge =
      day === itemDays(item)[0] ? item.start : (item.end ?? item.start);
    bits.push(`${text} ${clock(edge)}`.trim());
  } else {
    bits.push(item.all_day ? text || "All day" : clock(item.start));
    bits.push(
      item.kind === "tournament" ? item.location : item.extra.tournament?.title
    );
  }
  return bits.filter(Boolean).join(" · ");
};

const asMatch = item => ({
  ...item.extra.match,
  time: item.start,
  duration_mins: (Date.parse(item.end) - Date.parse(item.start)) / 60000
});

const badge = (item, day, today) => {
  if (item.kind === "match") {
    const state = matchState(asMatch(item));
    if (state === "live") return { live: "Live" };
    if (item.extra.match?.score)
      return { text: item.extra.match.score.join("–") };
    return null;
  }
  if (item.kind === "tournament" && day === today) return { live: "On now" };
  const days = itemDays(item);
  const deadline =
    kindOf(item.kind).group === "deadlines" || day === days[days.length - 1];
  const left = (Date.parse(day) - Date.parse(today)) / DAY_MS;
  if (deadline && left >= 0 && left <= 10)
    return {
      text: left === 0 ? "today" : left === 1 ? "tomorrow" : `${left} days`,
      tone: true
    };
  return null;
};

const Badge = props => {
  const b = () => badge(props.item, props.day, props.today);
  return (
    <Show when={b()}>
      {b => (
        <span
          class={clsx(
            "inline-flex items-center gap-1.5 whitespace-nowrap text-[13px] font-bold",
            b().tone ? ink[kindOf(props.item.kind).tone] : "text-gray-900"
          )}
        >
          <Show when={b().live}>
            <span class="livedot h-2 w-2 rounded-full bg-field-marigold-500" />
          </Show>
          {b().live ?? b().text}
        </span>
      )}
    </Show>
  );
};

const Row = props => {
  const kind = () => kindOf(props.item.kind);
  const past = () => props.day < props.today;
  const text = () => meta(props.item, props.day);
  const teams = () =>
    props.item.kind === "match"
      ? [props.item.extra.match.team_1, props.item.extra.match.team_2]
      : [];
  return (
    <li>
      <button
        type="button"
        data-id={props.item.uid}
        aria-label={`${kind().label}: ${props.item.title}, ${text()}`}
        onClick={() => props.onSelect(props.item)}
        class={clsx(
          "lift flex min-h-[64px] w-full items-start gap-3 rounded-2xl border p-3 text-left",
          props.selected?.uid === props.item.uid
            ? "border-field-indigo-500 bg-white"
            : past()
              ? "border-gray-100 bg-gray-50"
              : "border-gray-200 bg-white"
        )}
      >
        <span
          aria-hidden="true"
          class={clsx(
            "grid h-10 w-10 flex-none place-items-center rounded-xl",
            tint[kind().tone],
            ink[kind().tone],
            past() && "opacity-60"
          )}
        >
          <Icon path={kind().icon} class="h-5 w-5" />
        </span>
        <span class="flex min-w-0 flex-1 flex-col gap-0.5">
          <span
            class={clsx(
              "text-xs font-bold uppercase tracking-wider",
              ink[kind().tone]
            )}
          >
            {kind().label}
          </span>
          <span
            class={clsx(
              "flex items-center gap-2 font-display text-base font-bold leading-snug [overflow-wrap:anywhere]",
              past() ? "text-gray-700" : "text-gray-900"
            )}
          >
            <Show when={teams().length}>
              <span class="flex flex-none">
                <TeamLogo
                  team={{ ...teams()[0], image: teams()[0].logo }}
                  class="!h-6 !w-6 !text-[10px]"
                  ring="ring-white"
                />
                <TeamLogo
                  team={{ ...teams()[1], image: teams()[1].logo }}
                  class="-ml-2 !h-6 !w-6 !text-[10px]"
                  ring="ring-white"
                />
              </span>
            </Show>
            {props.item.title}
          </span>
          <span class="text-sm text-gray-600">{text()}</span>
          <span class="mt-0.5 sm:hidden">
            <Badge item={props.item} day={props.day} today={props.today} />
          </span>
        </span>
        <span class="hidden flex-none self-center sm:block">
          <Badge item={props.item} day={props.day} today={props.today} />
        </span>
      </button>
    </li>
  );
};

const CalendarList = props => {
  const days = createMemo(() =>
    [...props.groups].filter(([day]) => day.startsWith(props.month))
  );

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
  onCleanup(() => clearTimeout(timer));

  const reduced = () =>
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const reveal = (day, opts) => {
    const target = (days().find(([d]) => d >= day) ?? [])[0];
    if (target)
      document.getElementById(`d-${target}`)?.scrollIntoView({
        block: "start",
        behavior: reduced() ? "auto" : "smooth",
        ...opts
      });
  };

  let landed = false;
  createEffect(() => {
    if (landed || !days().length) return;
    landed = true;
    if (!props.month.startsWith(props.today.slice(0, 7)) || props.day) return;
    reveal(props.today, { block: "nearest", behavior: "auto" });
  });
  createEffect(
    on(
      () => props.day,
      day => day && reveal(day),
      { defer: true }
    )
  );

  return (
    <Show
      when={days().length}
      fallback={
        <EmptyState title="Nothing on" body="Good weekend for a pickup game." />
      }
    >
      <section aria-label="Calendar" class={clsx(stagger() && "stagger")}>
        <For each={days()}>
          {([day, list]) => (
            <div>
              <h2
                id={`d-${day}`}
                class={clsx(
                  "sticky top-0 z-10 bg-white pb-2 pt-4 font-display text-sm font-bold tracking-wide",
                  day === props.today ? "text-gray-900" : "text-gray-600"
                )}
              >
                {dayHeading(day, props.today)}
              </h2>
              <ul class="flex flex-col gap-2">
                <For each={list}>
                  {item => (
                    <Row
                      item={item}
                      day={day}
                      today={props.today}
                      selected={props.selected}
                      onSelect={props.setSelected}
                    />
                  )}
                </For>
              </ul>
            </div>
          )}
        </For>
      </section>
    </Show>
  );
};

export default CalendarList;
