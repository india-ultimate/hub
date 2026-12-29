import { createMemo, For, Show } from "solid-js";

import { signed } from "../../powerRating";

// How well a set of Power Ratings explains the games: one dot per game, the
// score differential the ratings estimate across, the actual one up. On the
// dashed line a game is explained exactly; least squares keeps the dots as close
// to it as it can. One team's games stand out, each with its miss drawn in.
// games: [[team1, team2, score1, score2]]; ratings: { team: rating }.
const PLOT = { left: 44, right: 292, top: 12, bottom: 260 };

const FitChart = props => {
  const points = createMemo(() =>
    props.games.map(([a, b, x, y]) => {
      // From the picked team's side; otherwise the higher-rated team's.
      const flip =
        b === props.team ||
        (a !== props.team && props.ratings[b] > props.ratings[a]);
      const [team, other, scored, conceded] = flip
        ? [b, a, y, x]
        : [a, b, x, y];
      return {
        key: `${a}-${b}-${x}-${y}`,
        team,
        other,
        scored,
        conceded,
        actual: scored - conceded,
        estimated: props.ratings[team] - props.ratings[other],
        mine: team === props.team
      };
    })
  );
  // One scale both ways, so the perfect-fit line is 45°; from the lowest value
  // shown (games are drawn from the stronger side, so mostly above zero).
  const scale = createMemo(() => {
    const values = points().flatMap(p => [p.actual, p.estimated]);
    const [lo, hi] = [Math.min(0, ...values), Math.max(1, ...values)];
    const step = hi - lo <= 8 ? 2 : hi - lo <= 30 ? 5 : 10;
    const pad = (hi - lo) * 0.08;
    return {
      lo: Math.floor((lo - (lo < 0 ? pad : 0)) / step) * step,
      hi: Math.ceil((hi + pad) / step) * step,
      step
    };
  });
  const tickValues = createMemo(() => {
    const { lo, hi, step } = scale();
    const out = [];
    for (let v = lo; v <= hi; v += step) out.push(v);
    return out;
  });
  const share = v => (v - scale().lo) / (scale().hi - scale().lo);
  const sx = v => PLOT.left + share(v) * (PLOT.right - PLOT.left);
  const sy = v => PLOT.bottom - share(v) * (PLOT.bottom - PLOT.top);
  const tick = v => (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : "0");
  const total = () =>
    points().reduce((sum, p) => sum + (p.actual - p.estimated) ** 2, 0);
  // The picked team's games last, so they sit on top.
  const ordered = () =>
    [...points()].sort((p, q) => Number(p.mine) - Number(q.mine));

  return (
    <figure data-testid="fit-chart" class={props.class}>
      <p class="flex items-baseline justify-between gap-2 text-sm text-gray-700">
        Sum of squared differences
        <span class="font-display text-xl font-extrabold tabular-nums text-gray-900">
          {total().toFixed(2)}
        </span>
      </p>
      <p class="text-xs text-gray-600">
        Across {points().length} games. No other ratings make it smaller.
      </p>
      <svg
        viewBox="0 0 300 300"
        class="mx-auto mt-2 w-full max-w-sm"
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
                font-size="10"
                fill="#6B7280"
              >
                {tick(v)}
              </text>
              <text
                x={PLOT.left - 6}
                y={sy(v) + 3.5}
                text-anchor="end"
                font-size="10"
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
          stroke-dasharray="6 4"
        />
        {/* Below the line near its low end, where the dots are fewest. */}
        <text
          x={sx(scale().lo + (scale().hi - scale().lo) * 0.18) + 6}
          y={sy(scale().lo + (scale().hi - scale().lo) * 0.18) + 4}
          text-anchor="start"
          font-size="11"
          font-weight="600"
          fill="#374151"
        >
          Perfect fit
        </text>
        <For each={ordered()}>
          {p => (
            <g>
              <title>
                {`${props.name(p.team)} ${p.scored}-${p.conceded} ${props.name(p.other)}: actual ${signed(p.actual, 0)}, estimated ${signed(p.estimated)}`}
              </title>
              <Show when={p.mine}>
                <line
                  x1={sx(p.estimated)}
                  x2={sx(p.estimated)}
                  y1={sy(p.estimated)}
                  y2={sy(p.actual)}
                  stroke="#F7941D"
                  stroke-width="2"
                />
              </Show>
              <circle
                data-game
                data-mine={p.mine ? "true" : "false"}
                cx={sx(p.estimated)}
                cy={sy(p.actual)}
                r={p.mine ? 5.5 : 4}
                fill={p.mine ? "#21388E" : "#D1D5DB"}
                stroke="#fff"
                stroke-width="2"
              />
            </g>
          )}
        </For>
        <text
          x={(PLOT.left + PLOT.right) / 2}
          y="296"
          text-anchor="middle"
          font-size="11"
          fill="#374151"
        >
          Estimated score differential
        </text>
        <text
          transform={`translate(11 ${(PLOT.top + PLOT.bottom) / 2}) rotate(-90)`}
          text-anchor="middle"
          font-size="11"
          fill="#374151"
        >
          Actual score differential
        </text>
      </svg>
      <ul
        class="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-700"
        aria-hidden="true"
      >
        <li class="flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-full bg-field-indigo-500" />
          {props.name(props.team)}'s games
        </li>
        <li class="flex items-center gap-1.5">
          <span class="h-0.5 w-3 bg-field-saffron-500" />
          Difference
        </li>
        <li class="flex items-center gap-1.5">
          <span class="h-2.5 w-2.5 rounded-full bg-gray-300" />
          Other games
        </li>
      </ul>
    </figure>
  );
};

export default FitChart;
