import clsx from "clsx";
import { createMemo, createSignal, For, onCleanup, Show } from "solid-js";

import { signed } from "../../powerRating";
import { ratingDomain, ticks } from "./tour.mjs";

// Opponent rating, then the score differential added to it, ending at their sum:
// the doc's Power Rating = Average Opponent Rating + Average Score Differential,
// one row per team, or one row per game with its implied rating.
// rows: [{ key, label, opp, diff }], drawn in the order given; a reorder slides.
// labelsLeft: on a wide screen, names sit left of their bars instead of above.
// wrap: labels above their bars may take two lines instead of being cut short.
const RatingBars = props => {
  const screen = window.matchMedia?.("(min-width: 768px)");
  const [wide, setWide] = createSignal(screen?.matches ?? false);
  const onScreen = e => setWide(e.matches);
  screen?.addEventListener("change", onScreen);
  onCleanup(() => screen?.removeEventListener("change", onScreen));
  const side = () => props.labelsLeft && wide();
  // Label and bars sit tight; the space falls between rows, so each label reads
  // with its own bars.
  const rowHeight = () =>
    (side() ? 30 : props.compact ? 44 : 48) + (props.wrap && !side() ? 16 : 0);
  const total = row => row.opp + row.diff;
  // A value label sits past the row's outer end, on the side away from zero,
  // so it never crosses the axis or a bar.
  const outer = row =>
    total(row) < 0
      ? Math.min(row.opp, total(row))
      : Math.max(row.opp, total(row));
  const domain = createMemo(() =>
    ratingDomain(
      props.rows
        .flatMap(r => [r.opp, total(r)])
        .concat(props.reference ? [props.reference.value] : []),
      [props.rows.some(r => total(r) < 0), props.rows.some(r => total(r) >= 0)]
    )
  );
  const at = value => {
    const [lo, hi] = domain();
    return ((value - lo) / (hi - lo)) * 100;
  };
  const span = (from, to) => ({
    left: `${Math.min(at(from), at(to))}%`,
    width: `${Math.abs(at(to) - at(from))}%`
  });
  const stableRows = createMemo(() =>
    [...props.rows].sort((a, b) => `${a.key}`.localeCompare(`${b.key}`))
  );
  // By key: a prop like rows={x.map(...)} hands out new objects on every read.
  const place = createMemo(
    () => new Map(props.rows.map((row, i) => [row.key, i]))
  );
  const digits = () => props.digits ?? 2;
  const oppName = () => props.legend[0];
  const diffName = () => props.legend[1];
  const sumName = () => props.legend[2];

  return (
    <figure class={props.class}>
      <ul
        class="flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-700"
        aria-hidden="true"
      >
        {/* The legend reads as the sum the chart draws. */}
        <li class="flex items-center gap-1.5">
          <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />
          {oppName()}
        </li>
        {/* Each operator leads its term, so a wrapped line starts "= ...". */}
        <li class="flex items-center gap-1.5">
          <span class="font-semibold text-gray-500">+</span>
          <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
          {diffName()}
        </li>
        <li class="flex items-center gap-1.5">
          <span class="font-semibold text-gray-500">=</span>
          <span class="h-2.5 w-2.5 rounded-full bg-field-indigo-500" />
          {sumName()}
        </li>
      </ul>
      <div
        class={clsx("relative mt-2", side() ? "ml-48 mr-6" : "mx-6")}
        style={{
          height: `${props.rows.length * rowHeight() + (props.reference ? 18 : 0)}px`
        }}
        aria-hidden="true"
      >
        <div
          class="absolute inset-x-0 bottom-0"
          style={{ top: props.reference ? "18px" : "0" }}
        >
          <For each={ticks(...domain())}>
            {tick => (
              <span
                class={clsx(
                  "absolute inset-y-0 w-px",
                  tick === 0 ? "bg-gray-400" : "bg-gray-100"
                )}
                style={{ left: `${at(tick)}%` }}
              />
            )}
          </For>
          {/* DOM order stays fixed and each row moves to its place, so a
              reorder slides: a moved DOM node would jump instead. */}
          <For each={stableRows()}>
            {row => (
              <div
                class="absolute inset-x-0 transition-transform duration-700 ease-out motion-reduce:transition-none"
                style={{
                  height: `${rowHeight()}px`,
                  transform: `translateY(${place().get(row.key) * rowHeight()}px)`
                }}
                title={row.title}
              >
                {/* A white halo, like the SVG charts', keeps gridlines off the
                    words on a white card and on the tour's grey stage alike. */}
                <p
                  class={clsx(
                    "text-xs font-semibold text-gray-900 [-webkit-text-stroke:3px_#fff] [paint-order:stroke_fill]",
                    props.wrap && !side() ? "line-clamp-2" : "truncate",
                    side() &&
                      "absolute right-full top-0 mr-3 w-44 text-right leading-[18px]"
                  )}
                >
                  {row.label}
                </p>
                <div class={clsx("relative h-5", !side() && "mt-0.5")}>
                  <span
                    class={clsx(
                      "absolute top-0 h-2 bg-field-peacock-500",
                      row.opp >= 0 ? "rounded-r" : "rounded-l"
                    )}
                    style={span(0, row.opp)}
                  />
                  {/* Like the opponent bar, only the data end is round. */}
                  <span
                    class={clsx(
                      "absolute top-3 h-2 bg-field-saffron-500",
                      row.diff >= 0 ? "rounded-r" : "rounded-l"
                    )}
                    style={span(row.opp, total(row))}
                  />
                  <span
                    class="absolute top-[11px] h-2.5 w-2.5 -translate-x-1/2 rounded-full bg-field-indigo-500 ring-2 ring-white"
                    style={{ left: `${at(row.opp + row.diff)}%` }}
                  />
                  <span
                    class={clsx(
                      "absolute top-[16px] -translate-y-1/2 whitespace-nowrap text-[11px] font-bold tabular-nums leading-none text-gray-900 [-webkit-text-stroke:3px_#fff] [paint-order:stroke_fill]",
                      total(row) >= 0 ? "ml-2.5" : "-ml-2.5 -translate-x-full"
                    )}
                    style={{ left: `${at(outer(row))}%` }}
                  >
                    {signed(row.opp + row.diff, digits())}
                  </span>
                </div>
              </div>
            )}
          </For>
        </div>
        <Show when={props.reference}>
          <span
            class="absolute bottom-0 top-3.5 w-[1.5px] bg-[repeating-linear-gradient(to_bottom,#6B7280_0_5px,transparent_5px_9px)]"
            style={{ left: `${at(props.reference.value)}%` }}
          />
          {/* Centred on its line, unless that would push it off an edge. */}
          <span
            class={clsx(
              "absolute top-0 whitespace-nowrap text-[11px] font-semibold text-gray-700",
              at(props.reference.value) > 70
                ? "-translate-x-full"
                : at(props.reference.value) >= 30 && "-translate-x-1/2"
            )}
            style={{ left: `${at(props.reference.value)}%` }}
          >
            {props.reference.label} {signed(props.reference.value)}
          </span>
        </Show>
      </div>
      <div
        class={clsx(
          "relative mt-1 h-4 text-[11px] text-gray-500",
          side() ? "ml-48 mr-6" : "mx-6"
        )}
        aria-hidden="true"
      >
        <For each={ticks(...domain())}>
          {tick => (
            <span
              class="absolute -translate-x-1/2 tabular-nums"
              style={{ left: `${at(tick)}%` }}
            >
              {tick > 0 ? `+${tick}` : tick < 0 ? `−${-tick}` : "0"}
            </span>
          )}
        </For>
      </div>
      {/* A table ignores the 1px width that hides it, so a div clips it. */}
      <div class="sr-only">
        <table>
          <caption>{props.caption}</caption>
          <thead>
            <tr>
              <th scope="col">{props.rowName ?? "Team"}</th>
              <th scope="col">{oppName()}</th>
              <th scope="col">{diffName()}</th>
              <th scope="col">{sumName()}</th>
            </tr>
          </thead>
          <tbody>
            <For each={props.rows}>
              {row => (
                <tr>
                  <th scope="row">{row.label}</th>
                  <td>{signed(row.opp, digits())}</td>
                  <td>{signed(row.diff, digits())}</td>
                  <td>{signed(row.opp + row.diff, digits())}</td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <Show when={props.reference}>
        <p class="sr-only">
          {props.reference.label} {signed(props.reference.value)}
        </p>
      </Show>
    </figure>
  );
};

export default RatingBars;
