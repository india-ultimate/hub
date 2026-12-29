import clsx from "clsx";
import { createMemo, createSignal, For, onCleanup, Show } from "solid-js";

import { signed } from "../../powerRating";
import { ratingDomain, ticks } from "./tour.mjs";

// Opponent rating, then the score differential added to it, ending at their sum:
// the doc's Power Rating = Average Opponent Rating + Average Score Differential,
// one row per team, or one row per game with its implied rating.
// rows: [{ key, label, opp, diff }], drawn in the order given; a reorder slides.
// A row may add `sub`, a record that is never cut short, and `gap`, a note on a
// dashed line above it for rows left out.
// labelsLeft: on a wide screen, names sit left of their bars instead of above.
// wrap: labels above their bars may take two lines instead of being cut short.
const Gridlines = props => (
  <For each={props.ticks}>
    {tick => (
      <span
        class={clsx(
          "absolute inset-y-0 w-px",
          tick === 0 ? "bg-gray-400" : "bg-gray-100"
        )}
        style={{ left: `${props.at(tick)}%` }}
      />
    )}
  </For>
);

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
  const domain = createMemo(() =>
    ratingDomain(
      props.rows.flatMap(r => [r.opp, total(r)]),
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
  // Each row's top, by key: a prop like rows={x.map(...)} hands out new objects
  // on every read. A gap row starts lower, to make room for its dashed line.
  const GAP = 14;
  const place = createMemo(() => {
    let y = 0;
    return new Map(
      props.rows.map(row => {
        y += row.gap ? GAP : 0;
        const top = y;
        y += rowHeight();
        return [row.key, top];
      })
    );
  });
  const height = () =>
    props.rows.length * rowHeight() +
    props.rows.filter(r => r.gap).length * GAP;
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
        class={clsx("relative mt-2", side() ? "ml-56 mr-6" : "mx-6")}
        style={{ height: `${height()}px` }}
        aria-hidden="true"
      >
        {/* Names sit left of the plot here, so the gridlines run unbroken. */}
        <Show when={side()}>
          <Gridlines ticks={ticks(...domain())} at={at} />
        </Show>
        {/* DOM order stays fixed and each row moves to its place, so a
              reorder slides: a moved DOM node would jump instead. */}
        <For each={stableRows()}>
          {row => (
            <div
              class="absolute inset-x-0 transition-transform duration-700 ease-out motion-reduce:transition-none"
              style={{
                height: `${rowHeight()}px`,
                transform: `translateY(${place().get(row.key)}px)`
              }}
              title={row.title}
            >
              <Show when={row.gap}>
                {/* Halfway between the bars above and this row's top. */}
                <div
                  class="absolute inset-x-0 flex -translate-y-1/2 items-center gap-2 text-[11px] leading-none text-gray-500"
                  style={{ top: `${-(GAP + 10) / 2}px` }}
                >
                  <span
                    class={clsx(
                      "whitespace-nowrap",
                      side() && "absolute right-full mr-3"
                    )}
                  >
                    {row.gap}
                  </span>
                  <span class="flex-1 border-t border-dashed border-gray-300" />
                </div>
              </Show>
              <p
                class={clsx(
                  "text-xs font-semibold text-gray-900",
                  row.sub
                    ? "flex"
                    : props.wrap && !side()
                      ? "line-clamp-2"
                      : "truncate",
                  side() &&
                    "absolute right-full top-0 mr-3 w-52 justify-end text-right leading-[18px]"
                )}
              >
                {/* A long name gives way; the record stays whole. */}
                <Show when={row.sub} fallback={row.label}>
                  <span class="truncate">{row.label}</span>
                  <span class="shrink-0 whitespace-pre font-normal text-gray-600">
                    {` · ${row.sub}`}
                  </span>
                </Show>
              </p>
              <div class={clsx("relative h-5", !side() && "mt-0.5")}>
                {/* Gridlines only behind the bars, so none runs through the
                      name above them. */}
                <Show when={!side()}>
                  <Gridlines ticks={ticks(...domain())} at={at} />
                </Show>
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
                {/* Beside its dot, on the side away from the score
                      differential bar, so it never sits on a bar. */}
                <span
                  class={clsx(
                    "absolute top-[16px] -translate-y-1/2 whitespace-nowrap text-[11px] font-bold tabular-nums leading-none text-gray-900 [-webkit-text-stroke:3px_#fff] [paint-order:stroke_fill]",
                    row.diff >= 0 ? "ml-2.5" : "-ml-2.5 -translate-x-full"
                  )}
                  style={{ left: `${at(total(row))}%` }}
                >
                  {signed(row.opp + row.diff, digits())}
                </span>
              </div>
            </div>
          )}
        </For>
      </div>
      <div
        class={clsx(
          "relative mt-1 h-4 text-[11px] text-gray-500",
          side() ? "ml-56 mr-6" : "mx-6"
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
                  <th scope="row">
                    {row.sub ? `${row.label} · ${row.sub}` : row.label}
                  </th>
                  <td>{signed(row.opp, digits())}</td>
                  <td>{signed(row.diff, digits())}</td>
                  <td>{signed(row.opp + row.diff, digits())}</td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
    </figure>
  );
};

export default RatingBars;
