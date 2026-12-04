import clsx from "clsx";
import { For, Show } from "solid-js";

import { TodayDisc } from "./art";
import { kindOf, longDay, monthWeeks } from "./calendarModel";

const DOT = {
  green: "bg-field-green-500",
  peacock: "bg-field-peacock-500",
  saffron: "bg-field-saffron-500",
  marigold: "bg-field-marigold-500",
  indigo: "bg-field-indigo-500",
  red: "bg-red-600",
  gray: "bg-gray-500"
};

const WEEKDAYS = ["M", "T", "W", "T", "F", "S", "S"];

const MonthStrip = props => {
  const tones = day => [
    ...new Set((props.groups.get(day) ?? []).map(o => kindOf(o.item.kind).tone))
  ];
  return (
    <div class="rounded-2xl border border-gray-200 bg-white px-2 pb-2 pt-2.5">
      <div
        aria-hidden="true"
        class="grid grid-cols-7 pb-1 text-center text-[13px] font-bold text-gray-600"
      >
        <For each={WEEKDAYS}>{w => <span>{w}</span>}</For>
      </div>
      <div class="grid grid-cols-7 text-center">
        <For each={monthWeeks(props.month).flat()}>
          {day => {
            const count = () => props.groups.get(day)?.length ?? 0;
            const selected = () => day === props.selected;
            const today = () => day === props.today;
            return (
              <button
                type="button"
                aria-pressed={selected()}
                aria-label={`${longDay(day)}${today() ? ", today" : ""}, ${count() ? `${count()} ${count() > 1 ? "things" : "thing"}` : "nothing on"}`}
                onClick={() => props.onPick(day)}
                class={clsx(
                  "flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-xl text-[15px] font-bold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500 motion-reduce:transition-none",
                  selected()
                    ? "bg-gray-900 text-white"
                    : day.startsWith(props.month)
                      ? "text-gray-900 hover:bg-gray-50"
                      : "text-gray-500 hover:bg-gray-50"
                )}
              >
                <span
                  data-cal-today={today() || undefined}
                  class="relative grid h-[30px] w-[30px] place-items-center rounded-full"
                >
                  <Show when={today()}>
                    <TodayDisc />
                  </Show>
                  {+day.slice(8)}
                </span>
                <span class="flex h-[5px] gap-[3px]" aria-hidden="true">
                  <For each={tones(day).slice(0, 3)}>
                    {tone => (
                      <i class={`h-[5px] w-[5px] rounded-full ${DOT[tone]}`} />
                    )}
                  </For>
                </span>
              </button>
            );
          }}
        </For>
      </div>
    </div>
  );
};

export default MonthStrip;
