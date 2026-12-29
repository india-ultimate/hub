import clsx from "clsx";
import { For, Show } from "solid-js";

// One bullet bar per limit the event has. A max of null is no limit, 0 is
// a real one. Every state is also written in words; colour is a backup.
const row = (label, n, max, min) => {
  if (max == null) return null;
  const over = n > max;
  const full = n === max && max > 0;
  const short = min != null && n < min;
  const text =
    max === 0 && n === 0
      ? "0 allowed"
      : over
        ? `${n} of ${max} · ${n - max} over`
        : `${n} of ${max}${full ? " · full" : ""}`;
  return {
    label,
    over,
    full,
    text: short ? `${text} · need ${min}` : text,
    pct: max === 0 ? (n > 0 ? 100 : 0) : Math.min(n / max, 1) * 100,
    tick: short && max > 0 && min <= max ? (min / max) * 100 : null
  };
};

const RosterBars = props => {
  const m = () => props.meter;
  const rows = () =>
    [
      row("Players", m().total, m().max_total, m().min_total),
      row("Male-matching", m().male_matching, m().max_male, m().min_male),
      row("Female-matching", m().female_matching, m().max_female, m().min_female)
    ].filter(Boolean);
  return (
    <Show when={props.meter && rows().length}>
      <div
        data-roster-bars
        role="group"
        aria-label="Roster limits"
        class="space-y-2"
      >
        <For each={rows()}>
          {r => (
            <div data-bar-row>
              <div class="flex items-baseline justify-between gap-3 text-sm">
                <span class="text-gray-700">{r.label}</span>{" "}
                <span
                  class={clsx(
                    "whitespace-nowrap tabular-nums",
                    r.over ? "font-semibold text-amber-800" : "text-gray-600"
                  )}
                >
                  {r.text}
                </span>
              </div>
              <div
                aria-hidden="true"
                class="relative mt-1 h-2 overflow-hidden rounded-full bg-gray-200"
              >
                <div
                  class={clsx(
                    "h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none",
                    r.over
                      ? "bg-amber-600"
                      : r.full
                        ? "bg-field-green-700"
                        : "bg-field-indigo-500"
                  )}
                  style={{ width: `${r.pct}%` }}
                />
                <Show when={r.tick != null}>
                  <div
                    class="absolute inset-y-0 w-0.5 bg-gray-700"
                    style={{ left: `${r.tick}%` }}
                  />
                </Show>
              </div>
            </div>
          )}
        </For>
      </div>
    </Show>
  );
};

export default RosterBars;
