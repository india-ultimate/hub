import { createMemo, For, Show } from "solid-js";

import { signed } from "../../powerRating";
import { fitLayout, PLOT } from "./fitChart.mjs";

// How well a set of Power Ratings explains the games: one dot per game, the
// score differential the ratings estimate across, the actual one up. On the
// dashed line a game is explained exactly; least squares keeps the dots as close
// to it as it can. One team's games stand out, each with its miss drawn in.
// games: [[team1, team2, score1, score2]]; ratings: { team: rating }.
const FitChart = props => {
  const layout = createMemo(() =>
    fitLayout(props.games, props.ratings, props.team, props.name)
  );
  const points = () => layout().points;
  const scale = () => layout().scale;
  const tickValues = () => layout().ticks;
  const placed = () => layout().placed;
  const labelled = () => layout().labelled;
  const sx = v => layout().sx(v);
  const sy = v => layout().sy(v);
  const tick = v => (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : "0");
  const squares = list =>
    list.reduce((sum, p) => sum + (p.actual - p.estimated) ** 2, 0);
  const mine = () => points().filter(p => p.mine);
  const perfect = () => scale().lo + (scale().hi - scale().lo) * 0.75;

  return (
    <figure data-testid="fit-chart" class={props.class}>
      <p class="text-sm font-semibold text-gray-700">
        Sum of squared differences
      </p>
      <dl class="mt-1 flex flex-wrap items-start gap-x-6 gap-y-1">
        <div>
          <dt class="text-xs text-gray-600">All {points().length} games</dt>
          <dd class="font-display text-xl font-extrabold tabular-nums text-gray-900">
            {squares(points()).toFixed(2)}
          </dd>
        </div>
        <div>
          <dt class="text-xs text-gray-600">
            {props.name(props.team)}'s games
          </dt>
          <dd class="font-display text-xl font-extrabold tabular-nums text-field-indigo-500">
            {squares(mine()).toFixed(2)}
          </dd>
        </div>
      </dl>
      <p class="mt-1 text-xs text-gray-600">
        Least squares picks the ratings that make the total for all games as
        small as possible.
      </p>
      <ul
        class="mb-2 mt-3 flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-700"
        aria-hidden="true"
      >
        <li class="flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-full bg-field-indigo-500" />
          {props.name(props.team)}'s games
        </li>
        <li class="flex items-center gap-1.5">
          <span class="h-3 w-0.5 rounded-full bg-field-saffron-500" />
          Difference
        </li>
        <li class="flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-full bg-gray-300" />
          Other games
        </li>
      </ul>
      <svg
        viewBox="0 0 300 300"
        class="w-full max-w-[320px] overflow-visible"
        role="img"
        aria-label={`${points().length} games: actual against estimated score differential`}
      >
        <For each={tickValues()}>
          {v => (
            <>
              <line
                x1={sx(v)}
                x2={sx(v)}
                y1={PLOT.top}
                y2={PLOT.bottom}
                stroke={v === 0 ? "#9CA3AF" : "#F3F4F6"}
              />
              <line
                x1={PLOT.left}
                x2={PLOT.right}
                y1={sy(v)}
                y2={sy(v)}
                stroke={v === 0 ? "#9CA3AF" : "#F3F4F6"}
              />
              <text
                x={sx(v)}
                y={PLOT.bottom + 14}
                text-anchor="middle"
                font-size="11"
                fill="#6B7280"
              >
                {tick(v)}
              </text>
              <text
                x={PLOT.left - 6}
                y={sy(v) + 4}
                text-anchor="end"
                font-size="11"
                fill="#6B7280"
              >
                {tick(v)}
              </text>
            </>
          )}
        </For>
        <line
          x1={sx(scale().lo)}
          y1={sy(scale().lo)}
          x2={sx(scale().hi)}
          y2={sy(scale().hi)}
          stroke="#6B7280"
          stroke-width="1.5"
          stroke-dasharray="5 4"
        />
        {/* Along the line, above it: both scales match, so −45° is exact. */}
        <text
          transform={`translate(${sx(perfect())} ${sy(perfect())}) rotate(-45)`}
          dy="-6"
          text-anchor="middle"
          font-size="11"
          font-weight="600"
          fill="#374151"
          stroke="#fff"
          stroke-width="3"
          paint-order="stroke"
        >
          Perfect fit
        </text>
        <For each={placed()}>
          {p => (
            <g>
              <title>
                {`${props.name(p.team)} ${p.scored}–${p.conceded} ${props.name(p.other)}: actual ${signed(p.actual, 0)}, estimated ${signed(p.estimated)}`}
              </title>
              {/* Under the dot, as in the tour; the cap marks where the miss
                  meets the perfect-fit line, so even a short miss shows. */}
              <Show when={p.mine}>
                <line
                  x1={p.x}
                  x2={p.x}
                  y1={sy(p.estimated)}
                  y2={p.y}
                  stroke="#F7941D"
                  stroke-width="2"
                  stroke-linecap="round"
                />
              </Show>
              <circle
                data-game
                data-mine={p.mine ? "true" : "false"}
                cx={p.x}
                cy={p.y}
                r={p.mine ? 6 : 5}
                fill={p.mine ? "#21388E" : "#D1D5DB"}
                stroke="#fff"
                stroke-width="2"
              />
              <Show when={p.mine}>
                <line
                  x1={p.x - 4}
                  x2={p.x + 4}
                  y1={sy(p.estimated)}
                  y2={sy(p.estimated)}
                  stroke="#F7941D"
                  stroke-width="2"
                  stroke-linecap="round"
                />
              </Show>
            </g>
          )}
        </For>
        <For each={labelled()}>
          {p => (
            <text
              x={p.x0}
              y={p.cy + 4}
              font-size="11"
              font-weight="700"
              fill="#111827"
              stroke="#fff"
              stroke-width="3"
              paint-order="stroke"
              aria-hidden="true"
            >
              {p.text}
            </text>
          )}
        </For>
        <text
          x={(PLOT.left + PLOT.right) / 2}
          y="296"
          text-anchor="middle"
          font-size="11"
          fill="#6B7280"
        >
          Estimated score differential
        </text>
        <text
          transform={`translate(11 ${(PLOT.top + PLOT.bottom) / 2}) rotate(-90)`}
          text-anchor="middle"
          font-size="11"
          fill="#6B7280"
        >
          Actual score differential
        </text>
      </svg>
    </figure>
  );
};

export default FitChart;
