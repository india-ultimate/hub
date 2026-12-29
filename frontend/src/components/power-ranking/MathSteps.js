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
          <Show when={!props.bare && (props.labels !== false || tick === 0)}>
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

// Teams by letter, or by name with `full`.
const name = (props, i) => (props.full ? props.game[i] : letter(props.game[i]));
const Game = props => (
  <span class="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-field-saffron-50 px-2.5 py-0.5 font-semibold tabular-nums text-gray-900">
    {name(props, 0)} {props.game[2]}–{props.game[3]} {name(props, 1)}
  </span>
);

// A team's rating, drawn as its disc from the number line.
const Rating = props => (
  <span
    class={clsx(
      "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-extrabold leading-none",
      isA(props.team) ? "text-gray-900" : "text-white"
    )}
    style={{ background: isA(props.team) ? DISC.a : DISC.other }}
  >
    {letter(props.team)}
  </span>
);

// First team's rating minus the second's, about `by`.
const Equation = props => (
  <span
    class={clsx(
      "inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 font-bold tabular-nums text-gray-900",
      props.dashed
        ? "border-[1.5px] border-dashed border-gray-400"
        : "bg-field-indigo-50"
    )}
  >
    <Rating team={props.a} />
    <span class="text-gray-500">−</span>
    <Rating team={props.b} />
    <span class="text-gray-500">≈</span>
    <span class="text-field-saffron-700">{props.by}</span>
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
    <p class="mb-3 flex items-center gap-2 text-xs text-gray-600">
      <span class="flex shrink-0 gap-0.5">
        <For each={EXAMPLE_TEAMS}>{team => <Rating team={team} />}</For>
      </span>
      <span>
        Each disc is a team's{" "}
        <b class="font-bold text-field-indigo-500">rating</b>, its spot on the
        line. We don't know them yet.
      </span>
    </p>
    <ul class="space-y-2.5 text-xs">
      <Index each={EXAMPLE_GAMES}>
        {(game, i) => (
          <li
            class={clsx(
              "flex items-center gap-1.5",
              fade(shown(props, (i + 0.3) / 3))
            )}
          >
            <span class="w-36 shrink-0">
              <Game game={game()} full />
            </span>
            <span class="text-gray-400" aria-hidden="true">
              →
            </span>
            <Equation a={game()[0]} b={game()[1]} by={game()[2] - game()[3]} />
          </li>
        )}
      </Index>
    </ul>
    <p class={clsx("mt-3 text-xs text-gray-600", fade(shown(props, 0.95)))}>
      <b class="font-bold text-field-indigo-500">Gap between ratings</b> ≈{" "}
      <b class="font-bold text-field-saffron-700">score differential</b>
    </p>
  </div>
);

// Step: real results never fit perfectly ##################################
// Games 1 and 2 put the discs 4 and 3 points apart, so A sits 7 above C;
// game 3 says 5. Placed on the number line's own scale, centred.
const STACK = { "Team A": 3.5, "Team B": -0.5, "Team C": -3.5 };
const GAME_3_END = STACK["Team C"] + 5;
const Bracket = props => (
  <path
    d={`M${x(props.from)} ${props.y + props.arm} V${props.y} H${x(props.to)} V${props.y + props.arm}`}
    fill="none"
    stroke={props.stroke ?? "#9CA3AF"}
    stroke-width="1.5"
    stroke-linejoin="round"
  />
);
const Disagree = props => (
  <div class="text-sm">
    <svg viewBox="0 0 300 152" class="w-full" aria-hidden="true">
      <line x1="40" x2="260" y1="58" y2="58" stroke="#D1D5DB" />
      <For
        each={[
          ["Team C", "Team B", "game 2", "3"],
          ["Team B", "Team A", "game 1", "4"]
        ]}
      >
        {([from, to, game, by]) => {
          const mid = (x(STACK[from]) + x(STACK[to])) / 2;
          return (
            <>
              <text
                x={mid}
                y="13"
                text-anchor="middle"
                font-size="11"
                fill="#6B7280"
              >
                {game}
              </text>
              <Bracket from={STACK[from]} to={STACK[to]} y={30} arm={10} />
              <Pill x={mid} y={30} text={by} />
            </>
          );
        }}
      </For>
      <For each={EXAMPLE_TEAMS}>
        {team => <Disc team={team} value={STACK[team]} y={58} instant />}
      </For>
      <g class={fade(shown(props, 0.3))}>
        <Bracket from={STACK["Team C"]} to={STACK["Team A"]} y={88} arm={-10} />
        <Pill x={x(0)} y={88} text="3 + 4 = 7" />
      </g>
      <g class={fade(shown(props, 0.6))}>
        <Bracket from={STACK["Team C"]} to={GAME_3_END} y={118} arm={-8} />
        <Pill x={x((STACK["Team C"] + GAME_3_END) / 2)} y={118} text="5" />
        <text
          x={x(STACK["Team C"]) - 8}
          y="122"
          text-anchor="end"
          font-size="11"
          fill="#6B7280"
        >
          game 3
        </text>
      </g>
      <g class={fade(shown(props, 0.85))}>
        <rect
          x={x(GAME_3_END)}
          y="111"
          width={x(STACK["Team A"]) - x(GAME_3_END)}
          height="14"
          rx="2"
          fill="#F05252"
          fill-opacity="0.16"
          stroke="#F05252"
          stroke-width="1.5"
        />
        <text
          x={(x(GAME_3_END) + x(STACK["Team A"])) / 2}
          y="143"
          text-anchor="middle"
          font-size="11"
          font-weight="700"
          fill="#C81E1E"
        >
          2 points that don't fit
        </text>
      </g>
    </svg>
    <p
      class={clsx(
        "mt-2 rounded-lg bg-field-marigold-50 px-3 py-2 text-xs text-gray-900",
        fade(shown(props, 0.85))
      )}
    >
      <b class="font-bold">7 or 5?</b> No ratings fit all three games exactly,
      so the algorithm looks for the ratings that fit them best.
    </p>
  </div>
);

// Steps: compare, then least-squares regression ###########################
// Each game's score differentials sit on a scale from 0 to +10, 16 units a
// point, so a square drawn across a difference has its square as its area.
const PT = 16;
const mx = v => 64 + v * PT;
// Saffron is a score differential; red is actual minus estimated.
const SAFFRON_TEXT = "#A45A06";
const RED = "#F05252";
const RED_TEXT = "#C81E1E";
const NAVY = "#21388E";
// Each row is as tall as its biggest square, so nothing jumps as they shrink.
const BASELINES = (() => {
  const [guess, best] = [GUESS, BEST].map(r => residuals(EXAMPLE_GAMES, r));
  let y = 68;
  return guess.map((g, i) => {
    const miss = Math.max(Math.abs(g.difference), Math.abs(best[i].difference));
    y += Math.max(10, miss * PT);
    const baseline = y;
    y += 10;
    return baseline;
  });
})();
const LAST = BASELINES[BASELINES.length - 1];
// The squares pile into one bar of the same area: 12 high, so a point
// squared is PT * PT / 12 wide.
const BAR_H = 12;
const BAR_Y = LAST + 22;

const Fit = props => {
  const ratings = () =>
    props.moving
      ? props.settled
        ? BEST
        : between(GUESS, BEST, ease(props.progress))
      : GUESS;
  const rows = () => residuals(EXAMPLE_GAMES, ratings());
  const side = d => Math.abs(d) * PT;
  const bar = () => {
    let at = 0;
    return rows()
      .map(row => (row.difference ** 2 * PT * PT) / BAR_H)
      .filter(width => width >= 1)
      .map(width => {
        const piece = { x: at, width };
        at += width + 2;
        return piece;
      });
  };
  return (
    <div class="text-xs">
      <Caption>
        Estimated = first team's{" "}
        <b class="font-bold text-field-indigo-500">rating</b> − second's
      </Caption>
      <svg
        viewBox={`0 6 300 ${BAR_Y + BAR_H}`}
        class="w-full"
        aria-hidden="true"
      >
        <Axis y={AXIS_Y} bare />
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
        <g font-size="11">
          <text x="0" y="62" font-weight="700" fill={SAFFRON_TEXT}>
            Score differential
          </text>
          <path
            d="M118 52.5 l5 5 -5 5 -5 -5z"
            fill="#fff"
            stroke={NAVY}
            stroke-width="1.5"
          />
          <text x="128" y="62" fill="#4B5563">
            estimated
          </text>
          <circle cx="196" cy="57.5" r="3.5" fill={NAVY} />
          <text x="204" y="62" fill="#4B5563">
            actual
          </text>
        </g>
        <For each={[0, 2, 4, 6, 8, 10]}>
          {tick => (
            <>
              <line
                x1={mx(tick)}
                x2={mx(tick)}
                y1="68"
                y2={LAST + 4}
                stroke={tick === 0 ? "#D1D5DB" : "#F3F4F6"}
              />
              <text
                x={mx(tick)}
                y={LAST + 16}
                text-anchor="middle"
                font-size="11"
                fill="#6B7280"
              >
                {tick ? `+${tick}` : "0"}
              </text>
            </>
          )}
        </For>
        <Index each={rows()}>
          {(row, i) => {
            const y = BASELINES[i];
            const left = () => mx(Math.min(row().actual, row().estimated));
            return (
              <g>
                <text
                  x="0"
                  y={y + 4}
                  font-size="11"
                  font-weight="700"
                  fill="#111827"
                >
                  {letter(row().a)} v {letter(row().b)}
                </text>
                <line
                  x1={mx(0)}
                  x2={mx(10)}
                  y1={y}
                  y2={y}
                  stroke="#E5E7EB"
                  stroke-width="2"
                  stroke-linecap="round"
                />
                <Show when={side(row().difference) >= 1}>
                  <rect
                    x={left()}
                    y={y - side(row().difference)}
                    width={side(row().difference)}
                    height={side(row().difference)}
                    rx="2"
                    fill={RED}
                    fill-opacity="0.16"
                    stroke={RED}
                    stroke-width="1.5"
                  />
                </Show>
                <path
                  d={`M${mx(row().estimated)} ${y - 5} l5 5 -5 5 -5 -5z`}
                  fill="#fff"
                  stroke={NAVY}
                  stroke-width="1.5"
                />
                <circle cx={mx(row().actual)} cy={y} r="3.5" fill={NAVY} />
                <text
                  x="296"
                  y={y + 4}
                  text-anchor="end"
                  font-size="11"
                  font-weight="700"
                  fill={RED_TEXT}
                >
                  {(row().difference ** 2).toFixed(2)}
                </text>
              </g>
            );
          }}
        </Index>
        <Index each={bar()}>
          {piece => (
            <rect
              x={piece().x + 0.75}
              y={BAR_Y + 0.75}
              width={Math.max(0, piece().width - 1.5)}
              height={BAR_H - 1.5}
              rx="2"
              fill={RED}
              fill-opacity="0.16"
              stroke={RED}
              stroke-width="1.5"
            />
          )}
        </Index>
      </svg>
      <p class="mt-1 flex items-baseline justify-between font-bold text-gray-900">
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
        {/* Where the average started, so a still frame still shows the shift. */}
        <g class={fade(props.settled)}>
          <path
            d={`M${x(2)} 70 l-6 10 h12 z`}
            fill="none"
            stroke="#9CA3AF"
            stroke-width="1.5"
            stroke-dasharray="3 2"
            stroke-linejoin="round"
          />
          <path
            d={`M${x(2) - 10} 75 H${x(0) + 10} m4 -4 l-4 4 l4 4`}
            fill="none"
            stroke="#9CA3AF"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </g>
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

// A signed number in its colour's chip, so "−0.50" reads as one value.
const Value = props => (
  <span class={clsx("rounded-full px-2 py-0.5", props.class)}>
    {props.children}
  </span>
);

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
          <p class="flex items-center gap-1.5 text-sm font-bold tabular-nums text-gray-900">
            <Rating team={team()} />
            <Value class="bg-field-peacock-50 text-field-peacock-700">
              {signed(rated[team()].oppRating)}
            </Value>
            <span class="text-gray-500">+</span>
            <Value class="bg-field-saffron-50 text-field-saffron-700">
              {signed(rated[team()].avgDiff)}
            </Value>
            <span class="text-gray-500">=</span>
            <Value class="bg-field-indigo-50 text-field-indigo-500">
              {signed(rated[team()].rating)}
            </Value>
          </p>
          <p class="ml-[26px] mt-0.5 text-gray-600">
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
  return (
    <div class="text-sm">
      <ul class="space-y-1 text-xs font-semibold tabular-nums text-gray-900">
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <li class="flex items-center gap-x-1 whitespace-nowrap">
              <Rating team={team} />
              <span class="text-gray-500">=</span>
              <span class="text-field-peacock-700">average of</span>
              <For each={EXAMPLE_TEAMS.filter(t => t !== team)}>
                {(other, i) => (
                  <>
                    <Show when={i() > 0}>and</Show>
                    <Rating team={other} />
                  </>
                )}
              </For>
              <span class="text-gray-500">+</span>
              <Value class="bg-field-saffron-50 text-field-saffron-700">
                {signed(avgDiff(team))}
              </Value>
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
                  {i === 0 ? "Start" : `Pass ${n()}`}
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
                stroke={isA(team) ? "#8A6400" : DISC.other}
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
          <Show when={n.lowest}>
            <text
              x={curveX(n.a)}
              y={curveY(total(n.a)) + n.dy - 16}
              text-anchor="middle"
              font-size="11"
              font-weight="600"
              fill="#8A6400"
              {...HALO}
            >
              Team A at {signed(n.a)}
            </text>
          </Show>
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
            stroke="#F05252"
            stroke-width="2"
            stroke-linecap="round"
          />
          <circle
            cx={dotX(d().estimated)}
            cy={dotY(d().actual)}
            r="5"
            fill="#374151"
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
            <tspan
              x={dotX(d().estimated) + (d().difference > 0 ? -10 : 10)}
              dy="13"
              font-weight="600"
              fill="#C81E1E"
            >
              {signed(d().difference)}
            </tspan>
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
