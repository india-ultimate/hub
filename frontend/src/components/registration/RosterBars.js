import clsx from "clsx";
import { For, Show } from "solid-js";

import { hasBars, rowsOf } from "../../rosterRows";

const RosterBars = props => {
  const m = () => props.meter;
  const rows = () => rowsOf(m());
  return (
    <Show when={hasBars(props.meter)}>
      <div
        data-roster-bars
        role="group"
        aria-label="Roster limits"
        class={clsx("space-y-2", props.class)}
      >
        <For each={rows()}>
          {r => (
            <div data-bar-row>
              <div class="flex items-baseline justify-between gap-3 text-sm">
                <span class="text-gray-700">{r.label}</span>{" "}
                <span
                  class={clsx(
                    "whitespace-nowrap tabular-nums",
                    r.over || r.short
                      ? "font-semibold text-amber-800"
                      : "text-gray-600"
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
                    data-min-tick
                    class="absolute inset-y-0 w-0.5 bg-gray-700"
                    style={{ left: `${r.tick}%` }}
                  />
                </Show>
              </div>
            </div>
          )}
        </For>
        <Show when={m().non_players}>
          <p data-roster-bars-note class="text-xs text-gray-600">
            + {m().non_players} non-player{m().non_players === 1 ? "" : "s"},
            not counted
          </p>
        </Show>
      </div>
    </Show>
  );
};

export default RosterBars;
