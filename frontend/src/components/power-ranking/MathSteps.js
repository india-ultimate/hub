import clsx from "clsx";
import { For, Index, Match, Show, Switch } from "solid-js";

import { powerRatings, signed } from "../../powerRating";
import {
  BEST,
  between,
  BIGGER_WIN,
  DOC_RATINGS,
  EXAMPLE_GAMES,
  EXAMPLE_TEAMS,
  EXPECTED,
  GUESS,
  residuals,
  settle,
  sumOfSquares,
  TRIANGLE
} from "./tour.mjs";

// The tour's "Understanding the mathematics" chapter: one picture per step,
// all on the same three teams and three games.

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

const letter = team => team.slice(-1);
const isA = team => team === "Team A";
const DISC = { a: "#FFC20E", other: "#21388E" };
const ease = t => 1 - (1 - t) ** 3;
// Shown once the step's animation reaches `at` (0 to 1).
const shown = (props, at) => props.settled || props.progress >= at;
const fade = on =>
  clsx(
    "transition duration-300 motion-reduce:transition-none",
    on ? "opacity-100" : "translate-y-1 opacity-0"
  );

// A number line from -6 to +6, 300 units wide.
const x = value => 150 + value * 20;
// Every number-line step puts its axis here, so the line holds still on Next.
const AXIS_Y = 36;
// White outline that keeps a label readable over lines and dots.
const HALO = {
  stroke: "#fff",
  "stroke-width": 3,
  "stroke-linejoin": "round",
  "paint-order": "stroke"
};

const Caption = props => (
  <p class="mb-2 text-xs text-gray-600">{props.children}</p>
);

const Axis = props => (
  <>
    <line
      x1="20"
      x2="280"
      y1={props.y}
      y2={props.y}
      stroke="#D1D5DB"
      stroke-width="1"
    />
    <For each={[-6, -4, -2, 0, 2, 4, 6]}>
      {tick => (
        <>
          <line
            x1={x(tick)}
            x2={x(tick)}
            y1={props.y - (tick === 0 ? 8 : 4)}
            y2={props.y + (tick === 0 ? 8 : 4)}
            stroke={tick === 0 ? "#6B7280" : "#D1D5DB"}
            stroke-width={tick === 0 ? 1.5 : 1}
          />
          <Show when={props.labels !== false || tick === 0}>
            <text
              x={x(tick)}
              y={props.y + 26}
              text-anchor="middle"
              font-size="11"
              fill="#6B7280"
            >
              {tick > 0 ? `+${tick}` : tick < 0 ? `−${-tick}` : "0"}
            </text>
          </Show>
        </>
      )}
    </For>
  </>
);

// A team on the number line; it glides when its rating changes.
const Disc = props => (
  <g
    style={{
      transform: `translate(${x(props.value)}px, ${props.y}px)`,
      transition:
        props.instant || reducedMotion() ? "none" : "transform 500ms ease-out"
    }}
  >
    <circle
      r="12"
      fill={isA(props.team) ? DISC.a : DISC.other}
      stroke="#fff"
      stroke-width="2"
    />
    <text
      text-anchor="middle"
      dy="4.5"
      font-size="12"
      font-weight="800"
      fill={isA(props.team) ? "#111827" : "#fff"}
    >
      {letter(props.team)}
    </text>
    <Show when={props.label}>
      <text
        y="-18"
        text-anchor="middle"
        font-size="11"
        font-weight="700"
        fill="#111827"
        {...HALO}
      >
        {props.label}
      </text>
    </Show>
  </g>
);

// A rounded label with a white backing.
const Pill = props => {
  const width = () => props.text.length * 6.2 + 14;
  return (
    <g transform={`translate(${props.x} ${props.y})`} class={props.class}>
      <rect
        x={-width() / 2}
        y="-9"
        width={width()}
        height="18"
        rx="9"
        fill="#fff"
        stroke="#E5E7EB"
      />
      <text
        text-anchor="middle"
        dy="4"
        font-size="11"
        font-weight="700"
        fill="#111827"
      >
        {props.text}
      </text>
    </g>
  );
};

const Game = props => (
  <span class="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-field-saffron-50 px-2.5 py-0.5 font-semibold tabular-nums text-gray-900">
    {letter(props.game[0])} {props.game[2]}–{props.game[3]}{" "}
    {letter(props.game[1])}
  </span>
);

const Equation = props => (
  <span
    class={clsx(
      "inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 font-bold tabular-nums text-gray-900",
      props.dashed
        ? "border-[1.5px] border-dashed border-gray-400"
        : "bg-field-indigo-50"
    )}
  >
    {props.children}
  </span>
);

// Step: every team can be assigned a numerical rating ######################
const Ratings = props => {
  // Brackets hang under the line, arms up to the two teams, pill below.
  const gaps = [
    { from: "Team B", to: "Team A", y: 82, at: 0.2 },
    { from: "Team C", to: "Team B", y: 118, at: 0.5 },
    { from: "Team C", to: "Team A", y: 154, at: 0.8 }
  ];
  return (
    <div>
      <Caption>Expected score differentials, from the ratings</Caption>
      <svg viewBox="0 0 300 180" class="w-full" aria-hidden="true">
        <For each={gaps}>
          {gap => {
            const [a, b] = [DOC_RATINGS[gap.from], DOC_RATINGS[gap.to]];
            return (
              <g
                class="transition-opacity duration-300 motion-reduce:transition-none"
                style={{ opacity: shown(props, gap.at) ? 1 : 0 }}
              >
                <path
                  d={`M${x(a)} ${gap.y - 6} V${gap.y} H${x(b)} V${gap.y - 6}`}
                  fill="none"
                  stroke="#9CA3AF"
                  stroke-width="1.5"
                />
                <Pill
                  x={(x(a) + x(b)) / 2}
                  y={gap.y + 12}
                  text={`${letter(gap.to)} by ${b - a}`}
                />
              </g>
            );
          }}
        </For>
        <Axis y={AXIS_Y} labels={false} />
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <Disc
              team={team}
              value={DOC_RATINGS[team]}
              y={AXIS_Y}
              label={signed(DOC_RATINGS[team], 0)}
            />
          )}
        </For>
      </svg>
    </div>
  );
};

// Step: every game becomes an equation ####################################
const Equations = props => (
  <div class="text-sm">
    <p class="mb-2 text-xs text-gray-600">
      A, B and C are the three teams' ratings. We don't know them yet.
    </p>
    <ul class="space-y-2.5">
      <Index each={EXAMPLE_GAMES}>
        {(game, i) => (
          <li
            class={clsx(
              "flex items-center gap-2",
              fade(shown(props, (i + 0.3) / 3))
            )}
          >
            <span class="w-24 shrink-0">
              <Game game={game()} />
            </span>
            <span class="text-gray-400" aria-hidden="true">
              →
            </span>
            <Equation>
              {letter(game()[0])} − {letter(game()[1])} ≈{" "}
              {game()[2] - game()[3]}
            </Equation>
          </li>
        )}
      </Index>
    </ul>
    <p class={clsx("mt-3 text-xs text-gray-600", fade(shown(props, 0.95)))}>
      Gap between ratings ≈ score differential.
    </p>
  </div>
);

// Step: real results never fit perfectly ##################################
const Disagree = props => (
  <div class="text-sm">
    <ul class="space-y-2">
      <li class="flex items-center gap-2">
        <Equation>A − B ≈ 4</Equation>
        <span class="text-xs text-gray-600">game 1</span>
      </li>
      <li class="flex items-center gap-2">
        <Equation>B − C ≈ 3</Equation>
        <span class="text-xs text-gray-600">game 2</span>
      </li>
      <li
        class={clsx(
          "flex items-center gap-2 border-t border-gray-300 pt-2",
          fade(shown(props, 0.3))
        )}
      >
        <Equation dashed>A − C ≈ 7</Equation>
        <span class="text-xs text-gray-600">(A − B) + (B − C) = A − C</span>
      </li>
      <li class={clsx("flex items-center gap-2", fade(shown(props, 0.6)))}>
        <Equation>A − C ≈ 5</Equation>
        <span class="text-xs text-gray-600">game 3</span>
      </li>
    </ul>
    <p
      class={clsx(
        "mt-3 rounded-lg bg-field-marigold-50 px-3 py-2 text-xs font-semibold text-gray-900",
        fade(shown(props, 0.85))
      )}
    >
      7 or 5? No ratings fit all three games exactly, so the algorithm looks for
      the ratings that fit them best.
    </p>
  </div>
);

// Steps: compare, then least-squares regression ###########################
const Fit = props => {
  const ratings = () =>
    props.moving
      ? props.settled
        ? BEST
        : between(GUESS, BEST, ease(props.progress))
      : GUESS;
  const rows = () => residuals(EXAMPLE_GAMES, ratings());
  // A square's area is the squared miss; 20px at most so rows stay compact.
  const side = d => Math.min(20, Math.abs(d) * 6.5);
  return (
    <div class="text-xs">
      <Caption>Estimated = first team's rating − second's</Caption>
      <svg viewBox="0 0 300 70" class="w-full" aria-hidden="true">
        <Axis y={AXIS_Y} />
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <Disc
              team={team}
              value={ratings()[team]}
              y={AXIS_Y}
              label={signed(ratings()[team], props.moving ? 2 : 0)}
              instant
            />
          )}
        </For>
      </svg>
      <p class="mb-1 text-center text-gray-600">
        Difference = actual − estimated
      </p>
      <table class="w-full tabular-nums">
        <thead class="text-[11px] text-gray-600">
          <tr class="border-b border-gray-200">
            <th class="py-1 text-left font-semibold">Game</th>
            <th class="py-1 text-right font-semibold">Actual</th>
            <th class="py-1 text-right font-semibold">Estimated</th>
            <th class="py-1 text-right font-semibold">Difference</th>
            <th class="py-1 pl-2 text-right font-semibold">Difference²</th>
          </tr>
        </thead>
        <tbody>
          <For each={rows()}>
            {row => (
              <tr class="border-t border-gray-100">
                <td class="py-1 font-semibold text-gray-900">
                  {letter(row.a)} v {letter(row.b)}
                </td>
                <td class="py-1 text-right">{signed(row.actual, 0)}</td>
                <td class="py-1 text-right">{signed(row.estimated)}</td>
                <td class="py-1 text-right">{signed(row.difference)}</td>
                <td class="py-1 pl-2">
                  <span class="flex h-5 items-center justify-end gap-2">
                    <span class="flex w-5 justify-center">
                      <Show when={side(row.difference) >= 2}>
                        <span
                          class="block rounded-[1px] bg-field-saffron-500/30 ring-1 ring-field-saffron-500"
                          style={{
                            width: `${side(row.difference)}px`,
                            height: `${side(row.difference)}px`
                          }}
                        />
                      </Show>
                    </span>
                    {(row.difference ** 2).toFixed(2)}
                  </span>
                </td>
              </tr>
            )}
          </For>
        </tbody>
      </table>
      <p class="flex items-baseline justify-between border-t border-gray-300 pt-1.5 font-bold text-gray-900">
        Sum of squared differences
        <span class="font-display text-xl font-extrabold tabular-nums">
          {sumOfSquares(rows()).toFixed(2)}
        </span>
      </p>
    </div>
  );
};

// Step: ratings are centred around zero ###################################
const Centred = props => {
  const shift = () => (props.settled ? 0 : 2 * (1 - ease(props.progress)));
  const at = team => BEST[team] + shift();
  const mean = () => shift();
  return (
    <div>
      <Caption>Shift them all: the gaps stay the same</Caption>
      <svg viewBox="0 0 300 146" class="w-full" aria-hidden="true">
        <For
          each={[
            ["Team C", "Team B"],
            ["Team B", "Team A"]
          ]}
        >
          {([from, to]) => (
            <>
              <path
                d={`M${x(at(from))} 110 V116 H${x(at(to))} V110`}
                fill="none"
                stroke="#9CA3AF"
                stroke-width="1.5"
              />
              <Pill
                x={(x(at(from)) + x(at(to))) / 2}
                y={128}
                text={(BEST[to] - BEST[from]).toFixed(2)}
              />
            </>
          )}
        </For>
        <Axis y={AXIS_Y} />
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <Disc
              team={team}
              value={at(team)}
              y={AXIS_Y}
              label={signed(at(team))}
              instant
            />
          )}
        </For>
        <g
          style={{
            transform: `translateX(${x(mean()) - 150}px)`,
            transition: reducedMotion() ? "none" : "transform 500ms ease-out"
          }}
        >
          <path d="M150 70 l-6 10 h12 z" fill="#6B7280" />
          <text
            x="150"
            y="95"
            text-anchor="middle"
            font-size="11"
            font-weight="600"
            fill="#374151"
            {...HALO}
          >
            average {signed(mean())}
          </text>
        </g>
      </svg>
    </div>
  );
};

// Step: Power Rating = Average Opponent Rating + Average Score Differential
const rated = powerRatings(EXAMPLE_GAMES, EXAMPLE_TEAMS);
const results = team =>
  TRIANGLE.flatMap(([a, b, by]) =>
    a === team
      ? [{ opponent: b, by }]
      : b === team
        ? [{ opponent: a, by: -by }]
        : []
  );
const words = list =>
  list
    .map(
      r =>
        `${r.by > 0 ? "beat" : "lost to"} ${letter(r.opponent)} by ${Math.abs(r.by)}`
    )
    .join(", ");

const Intuitive = props => (
  <div class="space-y-3 text-xs text-gray-700">
    <ul class="flex flex-wrap items-center gap-x-3 gap-y-1" aria-hidden="true">
      <li class="flex items-center gap-1.5">
        <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />
        Avg Opponent Rating
      </li>
      <li class="flex items-center gap-1.5">
        <span class="font-semibold text-gray-500">+</span>
        <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
        Avg Score Differential
      </li>
      <li class="flex items-center gap-1.5">
        <span class="font-semibold text-gray-500">=</span>
        <span class="h-2.5 w-2.5 rounded-full bg-field-indigo-500" />
        Power Rating
      </li>
    </ul>
    <Index each={EXAMPLE_TEAMS}>
      {(team, i) => (
        <div class={fade(shown(props, (i + 0.3) / 3))}>
          <p class="flex items-center gap-2 text-sm font-bold tabular-nums text-gray-900">
            <span
              class={clsx(
                "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-extrabold",
                isA(team())
                  ? "bg-field-marigold-500"
                  : "bg-field-indigo-500 text-white"
              )}
            >
              {letter(team())}
            </span>
            <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />
            {signed(rated[team()].oppRating)}
            <span class="text-gray-500">
              {rated[team()].avgDiff >= 0 ? "+" : "−"}
            </span>
            <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
            {Math.abs(rated[team()].avgDiff).toFixed(2)}
            <span class="text-gray-500">=</span>
            <span class="h-2.5 w-2.5 rounded-full bg-field-indigo-500" />
            {signed(rated[team()].rating)}
          </p>
          <p class="ml-8 text-gray-600">
            Opponents{" "}
            {results(team())
              .map(
                r => `${letter(r.opponent)} ${signed(rated[r.opponent].rating)}`
              )
              .join(" and ")}
            ; {words(results(team()))}
          </p>
        </div>
      )}
    </Index>
  </div>
);

// Step: all team ratings calculated simultaneously ########################
const ROUNDS = settle(TRIANGLE, EXAMPLE_TEAMS, 8);
const SHOWN_ROUNDS = [0, 1, 2, 3];

const Simultaneous = props => {
  const round = () => Math.floor(props.progress * (SHOWN_ROUNDS.length + 1));
  const avgDiff = team => rated[team].avgDiff;
  const others = team =>
    EXAMPLE_TEAMS.filter(t => t !== team)
      .map(letter)
      .join(" and ");
  return (
    <div class="text-sm">
      <ul class="space-y-1 font-semibold tabular-nums text-gray-900">
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <li class="flex flex-wrap items-center gap-x-1.5">
              {letter(team)} =
              <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />
              average of {others(team)}
              <span class="text-gray-500">
                {avgDiff(team) >= 0 ? "+" : "−"}
              </span>
              <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
              {Math.abs(avgDiff(team)).toFixed(2)}
            </li>
          )}
        </For>
      </ul>
      <p class="mt-1 text-xs text-gray-600">
        Avg Opponent Rating + Avg Score Differential, as on the last step. Each
        line needs the other two ratings first.
      </p>
      <table class="mt-2 w-full text-xs tabular-nums">
        <thead class="text-[11px] text-gray-600">
          <tr class="border-b border-gray-200">
            <th class="py-1 text-left font-semibold" />
            <For each={EXAMPLE_TEAMS}>
              {team => <th class="py-1 text-right font-semibold">{team}</th>}
            </For>
          </tr>
        </thead>
        <tbody class="text-gray-900">
          <Index each={SHOWN_ROUNDS}>
            {(n, i) => (
              <tr
                class={clsx(
                  "border-t border-gray-100",
                  fade(props.settled || round() >= n())
                )}
              >
                <th class="py-1 text-left font-semibold">
                  {i === 0 ? "Start" : `Round ${n()}`}
                </th>
                <For each={EXAMPLE_TEAMS}>
                  {team => (
                    <td class="py-1 text-right">{signed(ROUNDS[n()][team])}</td>
                  )}
                </For>
              </tr>
            )}
          </Index>
          <tr
            class={clsx(
              "border-t border-gray-300 font-bold",
              fade(props.settled)
            )}
          >
            <th class="py-1 text-left">Settled</th>
            <For each={EXAMPLE_TEAMS}>
              {team => <td class="py-1 text-right">{signed(BEST[team])}</td>}
            </For>
          </tr>
        </tbody>
      </table>
      <p class={clsx("mt-1.5 text-xs text-gray-600", fade(props.settled))}>
        The same ratings least squares found.
      </p>
    </div>
  );
};

// Step: performance against expectations ##################################
const Expectations = props => {
  const after = () => shown(props, 0.25);
  const ratings = () => (after() ? EXPECTED : BEST);
  return (
    <div class="text-sm">
      <Caption>Dashed circles show where the teams started</Caption>
      <svg viewBox="0 0 300 70" class="w-full" aria-hidden="true">
        <Axis y={AXIS_Y} />
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <circle
              cx={x(BEST[team])}
              cy={AXIS_Y}
              r="12"
              fill="#F9FAFB"
              stroke="#9CA3AF"
              stroke-dasharray="3 3"
            />
          )}
        </For>
        <For
          each={EXAMPLE_TEAMS.filter(
            t => Math.abs(EXPECTED[t] - BEST[t]) > 0.01
          )}
        >
          {team => {
            const [from, to] = [x(BEST[team]), x(EXPECTED[team])];
            const head = Math.sign(to - from) * 4;
            return (
              <path
                d={`M${from} 12 H${to} M${to - head} 8 L${to} 12 L${to - head} 16`}
                fill="none"
                stroke="#F7941D"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                class={fade(after())}
              />
            );
          }}
        </For>
        <For each={EXAMPLE_TEAMS}>
          {team => <Disc team={team} value={ratings()[team]} y={AXIS_Y} />}
        </For>
      </svg>
      <p class="mt-2 flex items-center gap-2">
        <Game game={EXAMPLE_GAMES[0]} />
        <span class="text-gray-400" aria-hidden="true">
          →
        </span>
        <span class={fade(after())}>
          <Game game={BIGGER_WIN[0]} />
        </span>
      </p>
      <ul
        class={clsx(
          "mt-2 space-y-0.5 text-xs text-gray-700",
          fade(props.settled)
        )}
      >
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <li class="tabular-nums">
              Team {letter(team)}: {signed(BEST[team])} →{" "}
              <span class="font-bold text-gray-900">
                {signed(EXPECTED[team])}
              </span>
            </li>
          )}
        </For>
      </ul>
    </div>
  );
};

// Step: no other ratings give a smaller total ##############################
const total = a =>
  sumOfSquares(residuals(EXAMPLE_GAMES, { ...BEST, "Team A": a }));
// Team A's rating from +1.5 to +4.5 across, the total from 0 to 4 up.
const curveX = a => 40 + (a - 1.5) * 80;
const curveY = t => 186 - t * 40;
const CURVE = Array.from({ length: 41 }, (_, i) => 2 + i * 0.05)
  .map((a, i) => `${i ? "L" : "M"}${curveX(a)} ${curveY(total(a))}`)
  .join(" ");
// Side labels sit under the arms; "lowest" sits inside the bowl, above
// the minimum and clear of the curve and the two nudged dots.
const NUDGES = [
  { a: 2.5, at: 0.4, dx: -32, dy: 0 },
  { a: 3.5, at: 0.4, dx: 32, dy: 0 },
  { a: 3, at: 0.8, dx: 0, dy: -40, lowest: true }
];

const Smallest = props => (
  <svg viewBox="0 0 300 230" class="w-full" aria-hidden="true">
    <text
      transform={`translate(12 ${curveY(2)}) rotate(-90)`}
      text-anchor="middle"
      font-size="11"
      fill="#6B7280"
    >
      Sum of squared differences
    </text>
    <For each={[0, 1, 2, 3, 4]}>
      {t => (
        <>
          <line
            x1="40"
            x2="280"
            y1={curveY(t)}
            y2={curveY(t)}
            stroke={t === 0 ? "#9CA3AF" : "#F3F4F6"}
          />
          <text
            x="32"
            y={curveY(t) + 3.5}
            text-anchor="end"
            font-size="11"
            fill="#6B7280"
          >
            {t}
          </text>
        </>
      )}
    </For>
    <For each={[2, 3, 4]}>
      {a => (
        <text
          x={curveX(a)}
          y="202"
          text-anchor="middle"
          font-size="11"
          fill="#6B7280"
        >
          +{a}
        </text>
      )}
    </For>
    <text x="160" y="222" text-anchor="middle" font-size="11" fill="#6B7280">
      Team A's rating (B and C unchanged)
    </text>
    <path
      d={CURVE}
      fill="none"
      stroke="#21388E"
      stroke-width="2"
      pathLength="1"
      stroke-dasharray="1"
      stroke-dashoffset={
        props.settled ? 0 : 1 - Math.min(1, props.progress * 2)
      }
    />
    <For each={NUDGES}>
      {n => (
        <g
          class="transition-opacity duration-300 motion-reduce:transition-none"
          style={{ opacity: shown(props, n.at) ? 1 : 0 }}
        >
          <line
            x1={curveX(n.a)}
            x2={curveX(n.a)}
            y1={curveY(0)}
            y2={curveY(total(n.a))}
            stroke="#9CA3AF"
            stroke-width="1.5"
            stroke-dasharray="5 4"
          />
          <circle
            cx={curveX(n.a)}
            cy={curveY(total(n.a))}
            r={n.lowest ? 6 : 5}
            fill={n.lowest ? "#FFC20E" : "#21388E"}
            stroke="#fff"
            stroke-width="2"
          />
          <Pill
            x={curveX(n.a) + n.dx}
            y={curveY(total(n.a)) + n.dy}
            text={`${total(n.a).toFixed(2)}${n.lowest ? " lowest" : ""}`}
          />
        </g>
      )}
    </For>
  </svg>
);

// Step: one dot per game ##################################################
// Estimated across, actual up, both from 0 to 7.
const dotX = v => 44 + v * 34;
const dotY = v => 250 - v * 34;
const DOTS = residuals(EXAMPLE_GAMES, BEST);

const Dots = props => (
  <svg viewBox="0 4 300 290" class="w-full" aria-hidden="true">
    <For each={[0, 1, 2, 3, 4, 5, 6, 7]}>
      {v => (
        <>
          <line
            x1={dotX(0)}
            x2={dotX(7)}
            y1={dotY(v)}
            y2={dotY(v)}
            stroke={v === 0 ? "#9CA3AF" : "#F3F4F6"}
          />
          <line
            x1={dotX(v)}
            x2={dotX(v)}
            y1={dotY(0)}
            y2={dotY(7)}
            stroke={v === 0 ? "#9CA3AF" : "#F3F4F6"}
          />
          <text
            x={dotX(v)}
            y={dotY(0) + 15}
            text-anchor="middle"
            font-size="11"
            fill="#6B7280"
          >
            {v ? `+${v}` : "0"}
          </text>
          <text
            x={dotX(0) - 8}
            y={dotY(v) + 3.5}
            text-anchor="end"
            font-size="11"
            fill="#6B7280"
          >
            {v ? `+${v}` : "0"}
          </text>
        </>
      )}
    </For>
    <text
      x={dotX(3.5)}
      y="292"
      text-anchor="middle"
      font-size="11"
      fill="#6B7280"
    >
      Estimated score differential
    </text>
    <text
      transform={`translate(12 ${dotY(3.5)}) rotate(-90)`}
      text-anchor="middle"
      font-size="11"
      fill="#6B7280"
    >
      Actual score differential
    </text>
    <line
      x1={dotX(0)}
      y1={dotY(0)}
      x2={dotX(7)}
      y2={dotY(7)}
      stroke="#6B7280"
      stroke-width="1.5"
      stroke-dasharray="5 4"
    />
    {/* Along the line, just above it; both scales match, so −45° is exact. */}
    <text
      transform={`translate(${dotX(1.3)} ${dotY(1.3)}) rotate(-45)`}
      dy="-6"
      text-anchor="middle"
      font-size="11"
      font-weight="600"
      fill="#374151"
      {...HALO}
    >
      Perfect fit
    </text>
    <Index each={DOTS}>
      {(d, i) => (
        <g
          class="transition-opacity duration-300 motion-reduce:transition-none"
          style={{ opacity: shown(props, (i + 0.3) / 3) ? 1 : 0 }}
        >
          <path
            d={`M${dotX(d().estimated)} ${dotY(d().estimated)} V${dotY(d().actual)} M${dotX(d().estimated) - 4} ${dotY(d().estimated)} h8`}
            fill="none"
            stroke="#F7941D"
            stroke-width="2"
            stroke-linecap="round"
          />
          <circle
            cx={dotX(d().estimated)}
            cy={dotY(d().actual)}
            r="5"
            fill="#21388E"
            stroke="#fff"
            stroke-width="2"
          />
          <text
            x={dotX(d().estimated) + (d().difference > 0 ? -10 : 10)}
            y={dotY(d().actual) + 4}
            text-anchor={d().difference > 0 ? "end" : "start"}
            font-size="11"
            font-weight="700"
            fill="#111827"
            {...HALO}
          >
            {letter(d().a)} v {letter(d().b)}
          </text>
        </g>
      )}
    </Index>
  </svg>
);

const named = ratings =>
  EXAMPLE_TEAMS.map(t => `${t} ${signed(ratings[t])}`).join(", ");
// What each picture shows, for screen readers.
const SUMMARY = {
  ratings:
    "Team A +5, Team B +2, Team C −3: Team A expected to beat Team B by 3, Team B to beat Team C by 5, Team A to beat Team C by 8.",
  centred: `Power Ratings ${named(BEST)}, averaging zero.`,
  simultaneous: `Power Ratings: ${named(BEST)}.`,
  smallest:
    "With Team B and Team C unchanged, moving Team A to +2.50 or +3.50 raises the sum of squared differences from 1.33 to 1.83.",
  dots: "Team A v Team B: estimated 3.33, actual 4. Team B v Team C: estimated 2.33, actual 3. Team A v Team C: estimated 5.67, actual 5.",
  expectations: `Power Ratings after Team A beats Team B 13–7: ${named(EXPECTED)}.`
};

const MathStep = props => (
  <figure class="w-full tabular-nums">
    <Show when={SUMMARY[props.id]}>
      <figcaption class="sr-only">{SUMMARY[props.id]}</figcaption>
    </Show>
    <Switch>
      <Match when={props.id === "ratings"}>
        <Ratings {...props} />
      </Match>
      <Match when={props.id === "equations"}>
        <Equations {...props} />
      </Match>
      <Match when={props.id === "disagree"}>
        <Disagree {...props} />
      </Match>
      <Match when={props.id === "compare"}>
        <Fit {...props} />
      </Match>
      <Match when={props.id === "least-squares"}>
        <Fit {...props} moving />
      </Match>
      <Match when={props.id === "smallest"}>
        <Smallest {...props} />
      </Match>
      <Match when={props.id === "dots"}>
        <Dots {...props} />
      </Match>
      <Match when={props.id === "centred"}>
        <Centred {...props} />
      </Match>
      <Match when={props.id === "intuitive"}>
        <Intuitive {...props} />
      </Match>
      <Match when={props.id === "simultaneous"}>
        <Simultaneous {...props} />
      </Match>
      <Match when={props.id === "expectations"}>
        <Expectations {...props} />
      </Match>
    </Switch>
  </figure>
);

export default MathStep;
