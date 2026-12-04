import clsx from "clsx";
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

import EmptyState from "../ui/EmptyState";
import { ConesScene } from "./art";
import { reveal } from "./calendarModel";
import Row from "./CalendarRow";

const dayHeading = day => {
  const d = new Date(`${day}T00:00:00Z`);
  const part = opts =>
    d.toLocaleDateString("en-US", { timeZone: "UTC", ...opts });
  return `${part({ weekday: "short" })} ${+day.slice(8)} ${part({ month: "short" })}`.toUpperCase();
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
        <Show
          when={props.month > props.today.slice(0, 7)}
          fallback={
            <EmptyState
              title="Nothing on"
              body="Good month for a pickup game."
            />
          }
        >
          <EmptyState
            art={<ConesScene />}
            title="Nothing scheduled yet"
            body="New tournaments land here as soon as they're announced."
          />
        </Show>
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
