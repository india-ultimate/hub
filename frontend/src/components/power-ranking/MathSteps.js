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
          <text
            x={x(tick)}
            y={props.y + 20}
            text-anchor="middle"
            font-size="10"
            fill="#6B7280"
          >
            {tick > 0 ? `+${tick}` : tick < 0 ? `−${-tick}` : "0"}
          </text>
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
      r={props.r ?? 12}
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
        y={props.below ? 28 : -18}
        text-anchor="middle"
        font-size="11"
        font-weight="700"
        fill="#111827"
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
  <span class="inline-flex items-center gap-1 whitespace-nowrap rounded-lg bg-field-saffron-50 px-2 py-1 font-semibold tabular-nums text-gray-900">
    {letter(props.game[0])} {props.game[2]}–{props.game[3]}{" "}
    {letter(props.game[1])}
  </span>
);

const Equation = props => (
  <span
    class={clsx(
      "inline-flex items-center whitespace-nowrap rounded-lg px-2 py-1 font-bold tabular-nums text-gray-900",
      props.dashed
        ? "border-2 border-dashed border-gray-400"
        : "bg-field-indigo-50"
    )}
  >
    {props.children}
  </span>
);

// Step: every team can be assigned a numerical rating ######################
const Ratings = props => {
  const gaps = [
    { from: "Team B", to: "Team A", y: 132, at: 0.2 },
    { from: "Team C", to: "Team B", y: 100, at: 0.5 },
    { from: "Team C", to: "Team A", y: 68, at: 0.8 }
  ];
  return (
    <svg viewBox="0 0 300 240" class="w-full" aria-hidden="true">
      <text x="150" y="28" text-anchor="middle" font-size="11" fill="#6B7280">
        Expected score differentials, from the ratings
      </text>
      <For each={gaps}>
        {gap => {
          const [a, b] = [DOC_RATINGS[gap.from], DOC_RATINGS[gap.to]];
          return (
            <g
              class="transition-opacity duration-300 motion-reduce:transition-none"
              style={{ opacity: shown(props, gap.at) ? 1 : 0 }}
            >
              <path
                d={`M${x(a)} ${gap.y + 6} V${gap.y} H${x(b)} V${gap.y + 6}`}
                fill="none"
                stroke="#9CA3AF"
                stroke-width="1.5"
              />
              <Pill
                x={(x(a) + x(b)) / 2}
                y={gap.y}
                text={`${letter(gap.to)} by ${b - a}`}
              />
            </g>
          );
        }}
      </For>
      <Axis y={176} />
      <For each={EXAMPLE_TEAMS}>
        {team => (
          <Disc
            team={team}
            value={DOC_RATINGS[team]}
            y={176}
            label={signed(DOC_RATINGS[team], 0)}
          />
        )}
      </For>
    </svg>
  );
};

// Step: every game becomes an equation ####################################
const Equations = props => (
  <div class="text-sm">
    <p class="mb-2 text-xs text-gray-600">
      Game → Rating difference ≈ score differential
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
            <Game game={game()} />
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
      Three games, three equations, three unknown ratings.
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
        <span class="text-xs text-gray-600">adding games 1 and 2</span>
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
  const side = d => Math.min(30, Math.abs(d) * 10);
  return (
    <div class="text-xs">
      <svg viewBox="0 0 300 58" class="w-full" aria-hidden="true">
        <Axis y={24} />
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <Disc team={team} value={ratings()[team]} y={24} r={10} instant />
          )}
        </For>
      </svg>
      <p class="mb-1 text-center font-semibold tabular-nums text-gray-900">
        {EXAMPLE_TEAMS.map(
          t => `${letter(t)} ${signed(ratings()[t], props.moving ? 2 : 0)}`
        ).join(" · ")}
      </p>
      <p class="mb-1 text-center text-[11px] text-gray-600">
        Estimated = the first team's rating − the second's
      </p>
      <table class="w-full tabular-nums">
        <thead class="text-[11px] text-gray-600">
          <tr>
            <th class="py-1 text-left font-semibold">Game</th>
            <th class="py-1 text-right font-semibold">Actual</th>
            <th class="py-1 text-right font-semibold">Estimated</th>
            <th class="py-1 pl-2 text-left font-semibold">Difference²</th>
          </tr>
        </thead>
        <tbody>
          <For each={rows()}>
            {row => (
              <tr class="border-t border-gray-100">
                <td class="py-1 font-semibold text-gray-900">
                  {letter(row.a)} v {letter(row.b)}
                </td>
                <td class="py-1 text-right">{row.actual}</td>
                <td class="py-1 text-right">{row.estimated.toFixed(2)}</td>
                <td class="py-1 pl-2">
                  <span class="flex h-8 items-center gap-2">
                    <span class="flex w-8 justify-center">
                      <span
                        class="block rounded-sm bg-field-saffron-500/30 ring-1 ring-field-saffron-500"
                        style={{
                          width: `${side(row.difference)}px`,
                          height: `${side(row.difference)}px`
                        }}
                      />
                    </span>
                    {(row.difference ** 2).toFixed(2)}
                  </span>
                </td>
              </tr>
            )}
          </For>
        </tbody>
      </table>
      <p class="mt-1 flex items-baseline justify-between border-t border-gray-300 pt-1.5 font-semibold text-gray-900">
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
    <svg viewBox="0 0 300 240" class="w-full" aria-hidden="true">
      <For
        each={[
          ["Team C", "Team B"],
          ["Team B", "Team A"]
        ]}
      >
        {([from, to]) => (
          <>
            <path
              d={`M${x(at(from))} 96 V88 H${x(at(to))} V96`}
              fill="none"
              stroke="#9CA3AF"
              stroke-width="1.5"
            />
            <Pill
              x={(x(at(from)) + x(at(to))) / 2}
              y={88}
              text={(BEST[to] - BEST[from]).toFixed(2)}
            />
          </>
        )}
      </For>
      <text x="150" y="36" text-anchor="middle" font-size="11" fill="#6B7280">
        The same differences, wherever the line starts
      </text>
      <Axis y={130} />
      <For each={EXAMPLE_TEAMS}>
        {team => (
          <Disc
            team={team}
            value={at(team)}
            y={130}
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
        <path d="M150 180 l-6 10 h12 z" fill="#6B7280" />
        <text
          x="150"
          y="206"
          text-anchor="middle"
          font-size="11"
          font-weight="700"
          fill="#111827"
        >
          average {signed(mean())}
        </text>
      </g>
    </svg>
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
    <ul class="flex flex-wrap items-center gap-x-2 gap-y-1" aria-hidden="true">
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
            {signed(rated[team()].oppRating)}
            <span class="text-gray-500">+</span>
            {signed(rated[team()].avgDiff)}
            <span class="text-gray-500">=</span>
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

const Simultaneous = props => {
  const round = () =>
    Math.min(ROUNDS.length - 1, Math.floor(props.progress * ROUNDS.length));
  const ratings = () => (props.settled ? BEST : ROUNDS[round()]);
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
        line needs the other two ratings.
      </p>
      <svg viewBox="0 0 300 92" class="mt-1 w-full" aria-hidden="true">
        <text x="20" y="14" font-size="11" font-weight="700" fill="#111827">
          {props.settled
            ? "Settled"
            : round() === 0
              ? "Start at 0"
              : `Round ${round()}`}
        </text>
        <Axis y={56} />
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <Disc
              team={team}
              value={ratings()[team]}
              y={56}
              r={10}
              label={props.settled ? signed(BEST[team]) : ""}
            />
          )}
        </For>
      </svg>
    </div>
  );
};

// Step: performance against expectations ##################################
const Expectations = props => {
  const after = () => shown(props, 0.25);
  const ratings = () => (after() ? EXPECTED : BEST);
  return (
    <div class="text-sm">
      <p class="flex items-center gap-2">
        <Game game={EXAMPLE_GAMES[0]} />
        <span class="text-gray-400" aria-hidden="true">
          →
        </span>
        <span class={fade(after())}>
          <Game game={BIGGER_WIN[0]} />
        </span>
      </p>
      <svg viewBox="0 0 300 120" class="mt-2 w-full" aria-hidden="true">
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <circle
              cx={x(BEST[team])}
              cy="60"
              r="10"
              fill="none"
              stroke="#9CA3AF"
              stroke-dasharray="3 2"
            />
          )}
        </For>
        <Axis y={60} />
        <For each={EXAMPLE_TEAMS}>
          {team => <Disc team={team} value={ratings()[team]} y={60} r={10} />}
        </For>
      </svg>
      <ul
        class={clsx(
          "mt-1 space-y-0.5 text-xs text-gray-700",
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

const named = ratings =>
  EXAMPLE_TEAMS.map(t => `${t} ${signed(ratings[t])}`).join(", ");
// What each picture shows, for screen readers.
const SUMMARY = {
  ratings:
    "Team A +5, Team B +2, Team C −3: Team A expected to beat Team B by 3, Team B to beat Team C by 5, Team A to beat Team C by 8.",
  centred: `Power Ratings ${named(BEST)}, averaging zero.`,
  simultaneous: `Power Ratings: ${named(BEST)}.`,
  expectations: `Power Ratings after Team A beats Team B 13–7: ${named(EXPECTED)}.`
};

const MathStep = props => (
  <figure class="w-full">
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
