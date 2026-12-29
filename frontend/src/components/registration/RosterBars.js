import clsx from "clsx";
import { createUniqueId, For, Show } from "solid-js";

import { minimumsOf, rowsOf } from "../../rosterRows";

const RosterBars = props => {
  const m = () => props.meter;
  const headingId = createUniqueId();
  const hintId = createUniqueId();
  const hasMinimum = () =>
    m().min_total > 0 || m().min_male > 0 || m().min_female > 0;
  const rows = () => (props.meter ? rowsOf(m(), props.compact) : []);
  return (
    <Show when={rows().length}>
      <div class={props.class}>
        <div
          data-roster-bars
          role="group"
          aria-labelledby={headingId}
          aria-describedby={hintId}
          class="space-y-2"
        >
          <p class="text-sm">
            <span id={headingId} class="font-semibold text-gray-900">
              Roster maximums
            </span>{" "}
            <span id={hintId} class="block text-gray-600">
              {hasMinimum()
                ? "Maximum per team."
                : "Maximum per team. You can have fewer."}
            </span>
          </p>
          <For each={rows()}>
            {r => (
              <div data-bar-row>
                <div class="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                  <span class="text-gray-700">{r.label}</span>{" "}
                  <span
                    class={clsx(
                      "whitespace-nowrap tabular-nums",
                      r.over ? "font-semibold text-amber-800" : "text-gray-600"
                    )}
                  >
                    <For each={r.parts}>
                      {(part, i) => (
                        <>
                          <Show when={i() > 0}>
                            {" "}
                            <span aria-hidden="true">·</span>
                            <span class="sr-only">, </span>{" "}
                          </Show>
                          {part}
                        </>
                      )}
                    </For>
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
                          ? "bg-gray-600"
                          : "bg-gray-400"
                    )}
                    style={{ width: `${r.pct}%` }}
                  />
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
        <For each={minimumsOf(m())}>
          {line => (
            <p
              data-roster-minimum
              class="mt-2 text-sm font-semibold text-amber-800"
            >
              {line}
            </p>
          )}
        </For>
      </div>
    </Show>
  );
};

export default RosterBars;
