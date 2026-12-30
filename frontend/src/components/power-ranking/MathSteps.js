import clsx from "clsx";
import { createSignal, For, Index, Match, Show, Switch } from "solid-js";

import { powerRatings, signed } from "../../powerRating";
import { labelNudges, rowBaselines } from "./mathSteps.mjs";
import {
  BEST,
  between,
  BIGGER,
  BIGGER_WIN,
  DOC_RATINGS,
  EXAMPLE_GAMES,
  EXAMPLE_TEAMS,
  EXPECTED,
  GUESS,
  LOOP,
  residuals,
  settle,
  sumOfSquares,
  TEAM_COLOUR
} from "./tour.mjs";

// The tour's "Understanding the mathematics" chapter: one picture per step,
// all on the same four teams and the four games that link them in a loop.

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

const letter = team => team.slice(-1);
const ease = t => 1 - (1 - t) ** 3;
// Shown once the step's animation reaches `at` (0 to 1).
const shown = (props, at) => props.settled || props.progress >= at;
const fade = on =>
  clsx(
    "transition duration-300 motion-reduce:transition-none",
    on ? "opacity-100" : "translate-y-1 opacity-0"
  );

// A number line from about -5.5 to +5.5, 300 units wide: a point is wide
// enough for two discs a point apart to sit side by side.
const x = value => 150 + value * 22;
// Labels on discs closer than this slide apart.
const LABEL_GAP = 40;
const nudgesFor = ratings =>
  labelNudges(
    EXAMPLE_TEAMS.map(t => x(ratings[t])),
    LABEL_GAP
  );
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

// flat: no heavier zero tick, for a second line drawn under the first.
const zero = (tick, props) => tick === 0 && !props.flat;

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
    <For each={[-4, -2, 0, 2, 4]}>
      {tick => (
        <>
          <line
            x1={x(tick)}
            x2={x(tick)}
            y1={props.y - (zero(tick, props) ? 8 : 4)}
            y2={props.y + (zero(tick, props) ? 8 : 4)}
            stroke={zero(tick, props) ? "#6B7280" : "#D1D5DB"}
            stroke-width={zero(tick, props) ? 1.5 : 1}
          />
          <Show when={!props.bare && (props.labels !== false || tick === 0)}>
            <text
              x={x(tick)}
              y={props.y + 26}
              text-anchor="middle"
              font-size="12"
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
      r="9"
      fill={TEAM_COLOUR[props.team]}
      stroke="#fff"
      stroke-width="2"
    />
    <text
      text-anchor="middle"
      dy="4.5"
      font-size="12"
      font-weight="800"
      fill="#fff"
    >
      {letter(props.team)}
    </text>
    <Show when={props.label}>
      <text
        x={props.nudge ?? 0}
        y="-15"
        text-anchor="middle"
        font-size="12"
        font-weight="700"
        fill="#111827"
        {...HALO}
      >
        {props.label}
      </text>
    </Show>
  </g>
);

// A rounded label in the colour of what it counts: a score differential, a
// gap between ratings, or a difference.
const TONES = {
  diff: ["#FEF3E6", "#A45A06"],
  gap: ["#EEF1FA", "#21388E"],
  red: ["#FDF2F2", "#C81E1E"]
};
const Pill = props => {
  const width = () => props.text.length * 6.8 + 14;
  return (
    <g transform={`translate(${props.x} ${props.y})`} class={props.class}>
      <rect
        x={-width() / 2}
        y="-10"
        width={width()}
        height="20"
        rx="10"
        fill={TONES[props.tone][0]}
      />
      <text
        text-anchor="middle"
        dy="4.5"
        font-size="12"
        font-weight="700"
        fill={TONES[props.tone][1]}
      >
        {props.text}
      </text>
    </g>
  );
};

const GAME_PILL =
  "inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-field-saffron-50 px-2.5 py-0.5 font-semibold tabular-nums text-gray-900";
const Game = props => (
  <span class={GAME_PILL}>
    {props.game[0]} {props.game[2]}–{props.game[3]} {props.game[1]}
  </span>
);

// A team's rating, drawn as its disc from the number line.
const Rating = props => (
  <span
    class={clsx(
      "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-extrabold leading-none",
      "text-white"
    )}
    style={{ background: TEAM_COLOUR[props.team] }}
  >
    {letter(props.team)}
  </span>
);

// First team's rating minus the second's, about `by`.
const Equation = props => (
  <span class="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-field-indigo-50 px-2 py-0.5 font-bold tabular-nums text-gray-900">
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
    // The third adds up from the first two: ratings always agree.
    { from: "Team C", to: "Team A", y: 154, at: 0.8, sum: "3 + 5 = " }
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
                  text={`${letter(gap.to)} by ${gap.sum ?? ""}${b - a}`}
                  tone="gap"
                />
              </g>
            );
          }}
        </For>
        <Axis y={AXIS_Y} labels={false} />
        <For each={Object.keys(DOC_RATINGS)}>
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
        <b class="font-bold text-field-indigo-500">rating</b>.
      </span>
    </p>
    <ul class="space-y-2.5 text-xs">
      <Index each={EXAMPLE_GAMES}>
        {(game, i) => (
          <li
            class={clsx(
              "flex items-center gap-1.5",
              fade(shown(props, (i + 0.3) / EXAMPLE_GAMES.length))
            )}
          >
            <span class="w-36 shrink-0">
              <Game game={game()} />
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
      ≈ means about.
    </p>
  </div>
);

// Step: results rarely fit perfectly ##################################
// Games 1 to 3 chain the discs 4, 3 and 2 points apart, so A sits 9 above D;
// game 4 says 5. Placed on the number line's own scale, with room on the left
// for game 4's name.
const GAME_4_END = GUESS["Team D"] + 5;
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
      <line x1="30" x2="290" y1="58" y2="58" stroke="#D1D5DB" />
      <For
        each={[
          ["Team D", "Team C", "game 3", "2"],
          ["Team C", "Team B", "game 2", "3"],
          ["Team B", "Team A", "game 1", "4"]
        ]}
      >
        {([from, to, game, by]) => {
          const mid = (x(GUESS[from]) + x(GUESS[to])) / 2;
          return (
            <>
              <text
                x={mid}
                y="13"
                text-anchor="middle"
                font-size="12"
                fill="#6B7280"
              >
                {game}
              </text>
              <Bracket from={GUESS[from]} to={GUESS[to]} y={30} arm={10} />
              <Pill x={mid} y={30} text={by} tone="diff" />
            </>
          );
        }}
      </For>
      <For each={EXAMPLE_TEAMS}>
        {team => <Disc team={team} value={GUESS[team]} y={58} instant />}
      </For>
      <g class={fade(shown(props, 0.3))}>
        <Bracket from={GUESS["Team D"]} to={GUESS["Team A"]} y={88} arm={-10} />
        <Pill
          x={x((GUESS["Team D"] + GUESS["Team A"]) / 2)}
          y={88}
          text="4 + 3 + 2 = 9"
          tone="diff"
        />
      </g>
      <g class={fade(shown(props, 0.6))}>
        <Bracket from={GUESS["Team D"]} to={GAME_4_END} y={118} arm={-8} />
        <Pill
          x={x((GUESS["Team D"] + GAME_4_END) / 2)}
          y={118}
          text="5"
          tone="diff"
        />
        <text
          x={x(GUESS["Team D"]) - 8}
          y="122"
          text-anchor="end"
          font-size="12"
          fill="#6B7280"
        >
          game 4
        </text>
      </g>
      <g class={fade(shown(props, 0.85))}>
        <rect
          x={x(GAME_4_END)}
          y="111"
          width={x(GUESS["Team A"]) - x(GAME_4_END)}
          height="14"
          rx="2"
          fill="#F05252"
          fill-opacity="0.16"
          stroke="#F05252"
          stroke-width="1.5"
        />
        <text
          x={(x(GAME_4_END) + x(GUESS["Team A"])) / 2}
          y="143"
          text-anchor="middle"
          font-size="12"
          font-weight="700"
          fill="#C81E1E"
        >
          4 points that don't fit
        </text>
      </g>
    </svg>
    <p
      class={clsx(
        "mt-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs text-gray-900",
        fade(shown(props, 0.85))
      )}
    >
      <b class="font-bold text-red-700">9 or 5?</b> No ratings fit all four
      games exactly, so the algorithm looks for the ratings that fit them best.
    </p>
  </div>
);

// Steps: compare, then least-squares regression ###########################
// Each game's score differentials sit on a scale from 0 to +10, 16 units a
// point, so a square drawn across a difference has its square as its area.
const PT = 16;
const mx = v => 64 + v * PT;
// Saffron is a score differential; red is actual minus estimated; gray-700
// marks a score, as on the dots step.
const SAFFRON_TEXT = "#A45A06";
const RED = "#F05252";
const RED_TEXT = "#C81E1E";
const MARK = "#374151";
const ROWS_TOP = 78;
const sideOf = row => Math.abs(row.difference) * PT;
// The total square stands right of the plot on the bottom row and rises with
// it as the rows close up; the card keeps the guess's height.
const GUESS_ROWS = residuals(EXAMPLE_GAMES, GUESS);
const FLOOR = rowBaselines(GUESS_ROWS.map(sideOf), ROWS_TOP).at(-1);
const GUESS_TOTAL = Math.sqrt(sumOfSquares(GUESS_ROWS)) * PT;
const TOTAL_X = 296 - GUESS_TOTAL;
const BOTTOM = FLOOR + 34;
// "4", "1", "0.5": a square's side, as short as it reads.
// The area goes inside a square at least this wide.
const INSIDE = 44;
const sideText = d => String(+Math.abs(d).toFixed(2));

// The ratings on their own labelled line, so no disc reads off the score
// scale below it.
const RatingsLine = props => (
  <>
    <Axis y={AXIS_Y} bare />
    <rect x="0" y={AXIS_Y - 9} width="48" height="18" fill="#F9FAFB" />
    <text x="0" y={AXIS_Y + 4} font-size="12" font-weight="700" fill="#21388E">
      Ratings
    </text>
    <For each={EXAMPLE_TEAMS}>
      {(team, i) => (
        <Disc
          team={team}
          value={props.ratings[team]}
          y={AXIS_Y}
          label={signed(props.ratings[team], props.moving ? 2 : 0)}
          nudge={nudgesFor(props.ratings)[i()]}
          instant
        />
      )}
    </For>
  </>
);

// Steps 7 and 8 show the same games as squares or as a table; the choice
// carries from one step to the other.
// Not destructured: at module level that makes babel-preset-solid with
// preset-env drop this file's earlier templates.
// eslint-disable-next-line solid/reactivity
const viewSignal = createSignal("chart");
const view = viewSignal[0];
const setView = viewSignal[1];
const VIEWS = [
  ["chart", "Chart"],
  ["table", "Table"]
];
const ViewTabs = () => {
  const onKey = e => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    // The tour's own arrow keys move between steps; here they pick a view.
    e.stopPropagation();
    e.preventDefault();
    const next = view() === "chart" ? "table" : "chart";
    setView(next);
    e.currentTarget.querySelector(`[data-view=${next}]`)?.focus();
  };
  return (
    <div
      class="absolute right-2 top-1.5 flex gap-0.5 rounded-xl bg-gray-200/70 p-0.5"
      role="tablist"
      aria-label="Show the games as"
      onKeyDown={onKey}
      onClick={e => e.stopPropagation()}
      // A swipe on the tabs isn't a swipe between steps.
      onTouchStart={e => e.stopPropagation()}
      onTouchEnd={e => e.stopPropagation()}
    >
      <For each={VIEWS}>
        {([key, label]) => (
          <button
            type="button"
            role="tab"
            id={`fit-tab-${key}`}
            aria-controls="fit-panel"
            data-view={key}
            aria-selected={view() === key}
            tabindex={view() === key ? 0 : -1}
            onClick={() => setView(key)}
            class={clsx(
              "relative min-h-[32px] rounded-lg px-3 text-xs font-bold after:absolute after:-inset-y-1.5 after:inset-x-0 after:content-[''] focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500",
              view() === key
                ? "bg-white text-gray-900 shadow-sm"
                : "text-gray-600 hover:text-gray-900"
            )}
          >
            {label}
          </button>
        )}
      </For>
    </div>
  );
};

// The same numbers as the chart, one row per game.
const FitTable = props => (
  <>
    <svg viewBox="0 6 300 46" class="w-full" aria-hidden="true">
      <RatingsLine ratings={props.ratings} moving={props.moving} />
    </svg>
    <table class="mb-2 w-full tabular-nums">
      <thead class="text-[11px] leading-4 text-gray-600">
        <tr class="border-b border-gray-200">
          <th scope="col" class="py-1 text-left font-semibold">
            Game
          </th>
          <th scope="col" class="py-1 text-right font-semibold">
            Estimated
          </th>
          <th scope="col" class="py-1 text-right font-semibold">
            Actual
          </th>
          <th scope="col" class="py-1 text-right font-semibold">
            Difference
          </th>
          <th scope="col" class="py-1 text-right font-semibold">
            Squared
          </th>
        </tr>
      </thead>
      <tbody class="text-gray-900">
        <For each={props.rows}>
          {row => (
            <tr class="border-t border-gray-100">
              <th scope="row" class="py-1.5 text-left font-semibold">
                {letter(row.a)} v {letter(row.b)}
              </th>
              <td class="py-1.5 text-right">{plain(row.estimated)}</td>
              <td class="py-1.5 text-right">{row.actual}</td>
              <td class="py-1.5 text-right text-red-700">
                {signed(row.difference)}
              </td>
              <td class="py-1.5 text-right font-bold text-red-700">
                {(row.difference ** 2).toFixed(2)}
              </td>
            </tr>
          )}
        </For>
      </tbody>
    </table>
  </>
);

const Fit = props => {
  const ratings = () =>
    props.moving
      ? props.settled
        ? BEST
        : between(GUESS, BEST, ease(props.progress))
      : GUESS;
  const rows = () => residuals(EXAMPLE_GAMES, ratings());
  // The rows close up as their squares shrink, gliding with the discs.
  const ys = () => rowBaselines(rows().map(sideOf), ROWS_TOP);
  const last = () => ys().at(-1);
  const sum = () => sumOfSquares(rows());
  // Capped at its width on a 360px phone: any wider and it grows taller than
  // the stage, which stops growing there, and the sum below is cut off.
  return (
    <div class="mx-auto max-w-[17rem] text-xs">
      <ViewTabs />
      <Caption>
        Estimated = first team's{" "}
        <b class="font-bold text-field-indigo-500">rating</b> − second's
      </Caption>
      <div
        role="tabpanel"
        id="fit-panel"
        tabindex="0"
        aria-labelledby={`fit-tab-${view()}`}
      >
        <Show
          when={view() === "chart"}
          fallback={
            <FitTable rows={rows()} ratings={ratings()} moving={props.moving} />
          }
        >
          <svg
            viewBox={`0 6 300 ${BOTTOM - 6}`}
            class="w-full"
            aria-hidden="true"
          >
            <RatingsLine ratings={ratings()} moving={props.moving} />
            <line x1="0" x2="300" y1="56.5" y2="56.5" stroke="#E5E7EB" />
            <g font-size="12">
              <text x="0" y="72" font-weight="700" fill={SAFFRON_TEXT}>
                Score differential
              </text>
              <path
                d="M116 62.5 l5 5 -5 5 -5 -5z"
                fill="#fff"
                stroke={MARK}
                stroke-width="1.5"
              />
              <text x="126" y="72" fill="#4B5563">
                estimated
              </text>
              <circle cx="193" cy="67.5" r="3.5" fill={MARK} />
              <text x="201" y="72" fill="#4B5563">
                actual
              </text>
            </g>
            <For each={[0, 2, 4, 6, 8, 10]}>
              {tick => (
                <>
                  <line
                    x1={mx(tick)}
                    x2={mx(tick)}
                    y1={ROWS_TOP}
                    y2={last() + 6}
                    stroke={tick === 0 ? "#D1D5DB" : "#F3F4F6"}
                  />
                  <text
                    x={mx(tick)}
                    y={last() + 30}
                    text-anchor="middle"
                    font-size="12"
                    fill="#6B7280"
                  >
                    {tick ? `+${tick}` : "0"}
                  </text>
                </>
              )}
            </For>
            <Index each={rows()}>
              {(row, i) => {
                const y = () => ys()[i];
                const side = () => sideOf(row());
                const left = () => mx(Math.min(row().actual, row().estimated));
                return (
                  <g>
                    <text
                      x="0"
                      y={y() + 4}
                      font-size="12"
                      font-weight="700"
                      fill="#111827"
                    >
                      {letter(row().a)} v {letter(row().b)}
                    </text>
                    <line
                      x1={mx(0)}
                      x2={mx(10)}
                      y1={y()}
                      y2={y()}
                      stroke="#E5E7EB"
                      stroke-width="2"
                      stroke-linecap="round"
                    />
                    <Show when={side() >= 1}>
                      <rect
                        x={left()}
                        y={y() - side()}
                        width={side()}
                        height={side()}
                        rx="0.5"
                        fill={RED}
                        fill-opacity="0.16"
                        stroke={RED}
                        stroke-width="1.5"
                      />
                    </Show>
                    <path
                      d={`M${mx(row().estimated)} ${y() - 5} l5 5 -5 5 -5 -5z`}
                      fill="#fff"
                      stroke={MARK}
                      stroke-width="1.5"
                    />
                    <circle
                      cx={mx(row().actual)}
                      cy={y()}
                      r="3.5"
                      fill={MARK}
                    />
                    <Switch>
                      <Match when={side() >= 1}>
                        {/* The side under the gap it spans, the area beside it.
                        A square under a point wide has no room under it, so
                        one label beside it says both. */}
                        <Show when={side() >= PT - 0.01}>
                          <text
                            x={left() + side() / 2}
                            y={y() + 15}
                            text-anchor="middle"
                            font-size="12"
                            font-weight="600"
                            fill={RED_TEXT}
                            {...HALO}
                          >
                            {sideText(row().difference)}
                          </text>
                        </Show>
                        {/* Inside a square big enough to hold it, so it can't
                        be read as the total's. */}
                        <text
                          x={
                            side() >= INSIDE
                              ? left() + side() / 2
                              : left() + side() + 8
                          }
                          y={y() - Math.max(side(), 8) / 2 + 4}
                          text-anchor={side() >= INSIDE ? "middle" : "start"}
                          font-size="12"
                          font-weight="700"
                          fill={RED_TEXT}
                          {...HALO}
                          stroke-width={side() >= INSIDE ? 0 : 3}
                        >
                          {side() < PT - 0.01
                            ? `${sideText(row().difference)}² `
                            : ""}
                          = {(row().difference ** 2).toFixed(2)}
                        </text>
                      </Match>
                      <Match when={Math.abs(row().difference) < 0.005}>
                        <text
                          x={mx(row().actual) + 9}
                          y={y() + 4}
                          font-size="12"
                          font-style="italic"
                          fill="#6B7280"
                        >
                          exact
                        </text>
                      </Match>
                    </Switch>
                  </g>
                );
              }}
            </Index>
            {/* All the squares merged into one: its area is their total. */}
            <text
              x={TOTAL_X + GUESS_TOTAL / 2}
              y={last() - GUESS_TOTAL - 6}
              text-anchor="middle"
              font-size="12"
              font-weight="700"
              fill="#111827"
            >
              Total
            </text>
            <Show when={props.moving}>
              <rect
                x={TOTAL_X}
                y={last() - GUESS_TOTAL}
                width={GUESS_TOTAL}
                height={GUESS_TOTAL}
                fill="none"
                stroke="#F8B4B4"
                stroke-width="1.5"
                stroke-dasharray="4 3"
              />
              <text
                x={TOTAL_X + GUESS_TOTAL / 2}
                y={last() + 15}
                text-anchor="middle"
                font-size="12"
                fill="#6B7280"
              >
                was {sumOfSquares(GUESS_ROWS).toFixed(2)}
              </text>
            </Show>
            <rect
              x={TOTAL_X}
              y={last() - Math.sqrt(sum()) * PT}
              width={Math.sqrt(sum()) * PT}
              height={Math.sqrt(sum()) * PT}
              rx="0.5"
              fill={RED}
              fill-opacity="0.16"
              stroke={RED}
              stroke-width="1.5"
            />
          </svg>
        </Show>
      </div>
      <p class="flex items-baseline justify-between font-bold text-gray-900">
        Sum of squared differences
        <span class="font-display text-xl font-extrabold tabular-nums">
          {sum().toFixed(2)}
        </span>
      </p>
    </div>
  );
};

// Step: ratings are centred around zero ###################################
// Brackets under the line between neighbours, each with its gap.
const NEIGHBOURS = [
  ["Team D", "Team C"],
  ["Team C", "Team B"],
  ["Team B", "Team A"]
];
const Gaps = props => (
  <>
    <text x="20" y={props.y + 22} font-size="12" fill="#6B7280">
      gaps
    </text>
    <For each={NEIGHBOURS}>
      {([from, to]) => (
        <>
          <path
            d={`M${x(props.at(from))} ${props.y} v6 H${x(props.at(to))} v-6`}
            fill="none"
            stroke="#9CA3AF"
            stroke-width="1.5"
          />
          <Pill
            x={(x(props.at(from)) + x(props.at(to))) / 2}
            y={props.y + 18}
            text={String(+(BEST[to] - BEST[from]).toFixed(2))}
            tone="gap"
          />
        </>
      )}
    </For>
  </>
);

const Centred = props => {
  const shift = () => (props.settled ? 0 : 1 - ease(props.progress));
  const at = team => BEST[team] + shift();
  const mean = () => shift();
  const shifted = Object.fromEntries(EXAMPLE_TEAMS.map(t => [t, BEST[t] + 1]));
  return (
    <div>
      <Caption>Shift them all: the gaps stay the same</Caption>
      <svg viewBox="0 4 300 254" class="w-full" aria-hidden="true">
        <Gaps at={at} y={110} />
        <Axis y={AXIS_Y} />
        <For each={EXAMPLE_TEAMS}>
          {(team, i) => (
            <Disc
              team={team}
              value={at(team)}
              y={AXIS_Y}
              label={signed(at(team))}
              nudge={
                nudgesFor(
                  Object.fromEntries(EXAMPLE_TEAMS.map(t => [t, at(t)]))
                )[i()]
              }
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
            font-size="12"
            font-weight="600"
            fill="#374151"
            {...HALO}
          >
            average {signed(mean())}
          </text>
        </g>
        {/* Once settled, a copy of the line with 1 added to every rating:
            the same gaps, read off without measuring. */}
        <g class={fade(props.settled)}>
          <text x="20" y="160" font-size="12" font-weight="700" fill="#374151">
            Add 1 to every rating
          </text>
          <Axis y={196} bare flat />
          <For each={EXAMPLE_TEAMS}>
            {(team, i) => (
              <Disc
                team={team}
                value={shifted[team]}
                y={196}
                label={signed(shifted[team])}
                nudge={nudgesFor(shifted)[i()]}
                instant
              />
            )}
          </For>
          <Gaps at={team => shifted[team]} y={228} />
        </g>
      </svg>
    </div>
  );
};

// Step: Power Rating = Average Opponent Rating + Average Score Differential
const rated = powerRatings(EXAMPLE_GAMES, EXAMPLE_TEAMS);
const results = team =>
  LOOP.flatMap(([a, b, by]) =>
    a === team
      ? [{ opponent: b, by }]
      : b === team
        ? [{ opponent: a, by: -by }]
        : []
  );
// A signed number in its colour's chip, so "−0.50" reads as one value.
const Value = props => (
  <span class={clsx("rounded-full px-2 py-0.5", props.class)}>
    {props.children}
  </span>
);

const Intuitive = props => (
  <div class="space-y-2 text-xs text-gray-700">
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
        <span>
          Power Rating,{" "}
          <b class="font-semibold text-gray-900">as least squares found it</b>
        </span>
      </li>
    </ul>
    <Index each={EXAMPLE_TEAMS}>
      {(team, i) => (
        <div class={fade(shown(props, (i + 0.3) / EXAMPLE_TEAMS.length))}>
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
          {/* Each opponent by its letter, so both games fit on one line, its
              rating in the colour of the chip above it feeds. */}
          <p class="ml-[26px] mt-0.5 text-gray-600">
            <Index each={results(team())}>
              {(r, j) => (
                <>
                  {j ? " " : ""}
                  <span class="whitespace-nowrap">
                    {r().by > 0
                      ? j
                        ? "beat"
                        : "Beat"
                      : j
                        ? "lost to"
                        : "Lost to"}{" "}
                    {letter(r().opponent)} (
                    <span class="font-semibold text-field-peacock-700">
                      {signed(rated[r().opponent].rating)}
                    </span>
                    ) by {Math.abs(r().by)}
                    {j ? "" : ","}
                  </span>
                </>
              )}
            </Index>
          </p>
        </div>
      )}
    </Index>
  </div>
);

// Step: all team ratings calculated simultaneously ########################
const ROUNDS = settle(LOOP, EXAMPLE_TEAMS, 8);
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
              <For each={results(team).map(r => r.opponent)}>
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
        Each pass is then re-centred on zero.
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
      <svg viewBox="0 -10 300 80" class="w-full" aria-hidden="true">
        <Axis y={AXIS_Y} />
        <For
          each={EXAMPLE_TEAMS.filter(
            t => Math.abs(EXPECTED[t] - BEST[t]) >= 0.5
          )}
        >
          {team => {
            const [from, to] = [x(BEST[team]), x(EXPECTED[team])];
            const head = Math.sign(to - from) * 4;
            // A change of rating, so rating indigo.
            const colour = "#21388E";
            return (
              <g class={fade(after())}>
                <path
                  d={`M${from} 12 H${to} M${to - head} 8 L${to} 12 L${to - head} 16`}
                  fill="none"
                  stroke={colour}
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
                <text
                  x={(from + to) / 2}
                  y="2"
                  text-anchor="middle"
                  font-size="12"
                  font-weight="700"
                  fill={colour}
                >
                  moves {signed(EXPECTED[team] - BEST[team])}
                </text>
              </g>
            );
          }}
        </For>
        {/* Under the discs, so only the crescent a disc left from shows. */}
        <For each={EXAMPLE_TEAMS}>
          {team => (
            <circle
              cx={x(BEST[team])}
              cy={AXIS_Y}
              r="9"
              fill="#F9FAFB"
              stroke="#6B7280"
              stroke-width="1.5"
              stroke-dasharray="3 3"
            />
          )}
        </For>
        <For each={EXAMPLE_TEAMS}>
          {team => <Disc team={team} value={ratings()[team]} y={AXIS_Y} />}
        </For>
      </svg>
      {/* One score, its losing total struck through for the new one. */}
      <p class="mt-2">
        <span class={GAME_PILL}>
          {EXAMPLE_GAMES[BIGGER][0]}
          <span>
            {EXAMPLE_GAMES[BIGGER][2]}–
            <span
              class={clsx(
                after() &&
                  "text-gray-600 line-through decoration-gray-600 decoration-2"
              )}
            >
              {EXAMPLE_GAMES[BIGGER][3]}
            </span>{" "}
            <span class={clsx("inline-block", fade(after()))}>
              {BIGGER_WIN[BIGGER][3]}
            </span>
          </span>
          {EXAMPLE_GAMES[BIGGER][1]}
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
              <span class="font-bold text-field-indigo-500">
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
// Team A's rating from +2 to +5 across, the total from 0 to 6 up.
const curveX = a => 40 + (a - 2) * 80;
const curveY = t => 186 - t * 26;
const CURVE = Array.from({ length: 41 }, (_, i) => 2.5 + i * 0.05)
  .map((a, i) => `${i ? "L" : "M"}${curveX(a)} ${curveY(total(a))}`)
  .join(" ");
// Side labels sit under the arms; "lowest" sits inside the bowl, above
// the minimum and clear of the curve and the two nudged dots.
const NUDGES = [
  { a: 3, at: 0.4, dx: -36, dy: 0 },
  { a: 4, at: 0.4, dx: 36, dy: 0 },
  { a: 3.5, at: 0.8, dx: 0, dy: -40, lowest: true }
];

const Smallest = props => (
  <svg viewBox="0 0 300 230" class="w-full" aria-hidden="true">
    <text
      transform={`translate(12 ${curveY(3)}) rotate(-90)`}
      text-anchor="middle"
      font-size="12"
      fill="#6B7280"
    >
      Sum of squared differences
    </text>
    <For each={[0, 2, 4, 6]}>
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
            font-size="12"
            fill="#6B7280"
          >
            {t}
          </text>
        </>
      )}
    </For>
    <For each={[3, 3.5, 4]}>
      {a => (
        <text
          x={curveX(a)}
          y="202"
          text-anchor="middle"
          font-size="12"
          fill="#6B7280"
        >
          {signed(a)}
        </text>
      )}
    </For>
    <text x="160" y="222" text-anchor="middle" font-size="12" fill="#6B7280">
      Team A's rating (B, C and D unchanged)
    </text>
    <path
      d={CURVE}
      fill="none"
      stroke="#F05252"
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
            fill={n.lowest ? "#21388E" : "#F05252"}
            stroke="#fff"
            stroke-width="2"
          />
          <Pill
            x={curveX(n.a) + n.dx}
            y={curveY(total(n.a)) + n.dy}
            text={`${total(n.a).toFixed(2)}${n.lowest ? " lowest" : ""}`}
            tone="red"
          />
          <Show when={n.lowest}>
            <text
              x={curveX(n.a)}
              y={curveY(total(n.a)) + n.dy - 16}
              text-anchor="middle"
              font-size="12"
              font-weight="600"
              fill="#21388E"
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

// Step: how close each game came ##########################################
// Estimated across, actual up, both from 0 to 7.
const dotX = v => 48 + v * 33;
const dotY = v => 250 - v * 33;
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
            font-size="12"
            fill="#6B7280"
          >
            {v ? `+${v}` : "0"}
          </text>
          <text
            x={dotX(0) - 8}
            y={dotY(v) + 3.5}
            text-anchor="end"
            font-size="12"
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
      font-size="12"
      fill="#6B7280"
    >
      Estimated score differential
    </text>
    <text
      transform={`translate(12 ${dotY(3.5)}) rotate(-90)`}
      text-anchor="middle"
      font-size="12"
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
    {/* Along the line, just above it, between the games; both scales match,
        so −45° is exact. */}
    <text
      transform={`translate(${dotX(4.6)} ${dotY(4.6)}) rotate(-45)`}
      dy="-6"
      text-anchor="middle"
      font-size="12"
      font-weight="600"
      fill="#374151"
      {...HALO}
    >
      Perfect fit
    </text>
    <Index each={DOTS}>
      {(d, i) => {
        // The name sits off the dot's corner away from the dashed line:
        // up and left above it, down and right below it.
        const side = () => Math.sign(d().difference);
        const lx = () => dotX(d().estimated) - side() * 18;
        const ly = () => dotY(d().actual) - side() * 22;
        return (
          <g
            class="transition-opacity duration-300 motion-reduce:transition-none"
            style={{
              opacity: shown(props, (i + 0.3) / DOTS.length) ? 1 : 0
            }}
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
              x={lx()}
              y={ly() - 1}
              text-anchor="middle"
              font-size="12"
              font-weight="700"
              fill="#111827"
              {...HALO}
            >
              {letter(d().a)} v {letter(d().b)}
              <tspan x={lx()} dy="13" font-weight="600" fill="#C81E1E">
                {signed(d().difference)}
              </tspan>
            </text>
          </g>
        );
      }}
    </Index>
  </svg>
);

// Step: comparing teams that haven't played each other ####################
// The same picture as the ratings step: the pair that never met gets a
// bracket under the line, and their gap is the expected score differential.
const Unplayed = props => (
  <div>
    <Caption>Never met: the gap between their ratings</Caption>
    <svg viewBox="0 0 300 146" class="w-full" aria-hidden="true">
      {/* Team C to Team A, the pair that never met. */}
      <g
        class="transition-opacity duration-300 motion-reduce:transition-none"
        style={{ opacity: shown(props, 0.25) ? 1 : 0 }}
      >
        <path
          d={`M${x(BEST["Team C"])} 78 V84 H${x(BEST["Team A"])} V78`}
          fill="none"
          stroke="#9CA3AF"
          stroke-width="1.5"
        />
        <Pill
          x={(x(BEST["Team C"]) + x(BEST["Team A"])) / 2}
          y={96}
          text={`A by ${plain(BEST["Team A"] - BEST["Team C"])}`}
          tone="gap"
        />
      </g>
      <Axis y={AXIS_Y} labels={false} />
      <For each={EXAMPLE_TEAMS}>
        {(team, i) => (
          <Disc
            team={team}
            value={BEST[team]}
            y={AXIS_Y}
            label={signed(BEST[team])}
            nudge={nudgesFor(BEST)[i()]}
          />
        )}
      </For>
    </svg>
    {/* Why 5: the two routes from A to C disagree, and the ratings land
        between them. */}
    <p
      class={clsx(
        "mt-1 rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs text-gray-700",
        fade(shown(props, 0.9))
      )}
    >
      <span class="block">
        Through Team B: 4 + 3 ={" "}
        <b class="font-bold text-field-saffron-700">Team A by 7</b>
      </span>
      <span class="block">
        Through Team D: 5 + (−2) ={" "}
        <b class="font-bold text-field-saffron-700">Team A by 3</b>
      </span>
      <span class="mt-1 block">
        The ratings land in between:{" "}
        <b class="font-bold text-field-indigo-500">Team A by 5</b>.
      </span>
    </p>
  </div>
);

const named = ratings =>
  EXAMPLE_TEAMS.map(t => `${t} ${signed(ratings[t])}`).join(", ");
const plain = v => String(+v.toFixed(2));
// Each game's estimated and actual score differential, and its difference.
const describe = ratings =>
  residuals(EXAMPLE_GAMES, ratings)
    .map(
      r =>
        `${r.a} v ${r.b}: estimated ${plain(r.estimated)}, actual ${r.actual}, difference ${signed(r.difference)}` +
        (Math.abs(r.difference) > 0.005
          ? `, squared ${plain(r.difference ** 2)}.`
          : ".")
    )
    .join(" ");
// What each picture shows, for screen readers.
const SUMMARY = {
  compare: `Ratings ${named(GUESS)}. ${describe(GUESS)} Total ${plain(sumOfSquares(residuals(EXAMPLE_GAMES, GUESS)))}.`,
  "least-squares": `Ratings ${named(BEST)}. ${describe(BEST)} Total ${plain(sumOfSquares(residuals(EXAMPLE_GAMES, BEST)))}.`,
  ratings:
    "Team A +5, Team B +2, Team C −3: Team A expected to beat Team B by 3, Team B to beat Team C by 5, Team A to beat Team C by 8.",
  centred: `Power Ratings ${named(BEST)}, averaging zero. Adding 1 to every rating keeps the same gaps, 1, 2 and 3.`,
  simultaneous: `Power Ratings: ${named(BEST)}.`,
  intuitive: `Each Power Rating, as least squares found it, is Average Opponent Rating plus Average Score Differential. ${EXAMPLE_TEAMS.map(t => `${t}: ${signed(rated[t].oppRating)} + ${signed(rated[t].avgDiff)} = ${signed(rated[t].rating)}`).join(". ")}.`,
  smallest:
    "With Team B, Team C and Team D unchanged, moving Team A to +3.00 or +4.00 raises the sum of squared differences from 4.00 to 4.50.",
  dots: residuals(EXAMPLE_GAMES, BEST)
    .map(
      r =>
        `${r.a} v ${r.b}: estimated ${plain(r.estimated)}, actual ${r.actual}.`
    )
    .join(" "),
  unplayed: `Ratings ${named(BEST)}. Team A and Team C never met; their ratings are ${plain(BEST["Team A"] - BEST["Team C"])} apart, so Team A would be expected to win by ${plain(BEST["Team A"] - BEST["Team C"])}. Through Team B the games say Team A by 7; through Team D, by 3.`,
  expectations: `Power Ratings after Team A beats Team D 13–6: ${named(EXPECTED)}.`
};

const MathStep = props => (
  <figure class="mx-auto w-full max-w-[20rem] tabular-nums">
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
      <Match when={props.id === "unplayed"}>
        <Unplayed {...props} />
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
