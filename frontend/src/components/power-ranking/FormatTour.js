import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowDown, arrowLeft, arrowRight } from "solid-heroicons/solid";
import {
  createEffect,
  createSignal,
  For,
  Index,
  Match,
  on,
  onCleanup,
  Show,
  Switch
} from "solid-js";

import { gameBreakdown, powerRatings, signed } from "../../powerRating";
import Button from "../ui/Button";
import { OPEN_NATIONALS_GAMES } from "./openNationals2026.mjs";
import RatingBars from "./RatingBars";
import {
  discLayout,
  FEATURED,
  GAMES,
  OPPONENTS,
  rankedSpot,
  settle,
  STAGE,
  ticks,
  TOUR_STEPS,
  TRIANGLE
} from "./tour.mjs";
import { useTourStep } from "./tourStep.mjs";

// How long each step's own animation runs before it settles, in ms.
const INTRO = {
  phases: 400,
  points: 1200,
  connected: 1400,
  simultaneous: 3200,
  wins: 1000,
  published: 1400
};

const BANDS = [
  { label: "1-8 Championship Bracket", fill: "#FFF8DB" },
  { label: "9-16 Placement Bracket", fill: "#E7F5FC" },
  { label: "17-24 Placement Bracket", fill: "#E7F5EE" },
  { label: "25-31 Placement Bracket", fill: "#FEF3E6" }
];

// Open Nationals, as in the format doc.
const teams = [...new Set(OPEN_NATIONALS_GAMES.flatMap(([a, b]) => [a, b]))];
const rated = powerRatings(OPEN_NATIONALS_GAMES, teams);
const ratings = Object.fromEntries(teams.map(t => [t, rated[t].rating]));
const AIRBENDERS_GAMES = gameBreakdown(
  "Airbenders One",
  OPEN_NATIONALS_GAMES,
  ratings
).map(g => ({
  key: g.opponent,
  label: `v ${g.opponent} ${g.scored}-${g.conceded}`,
  opp: g.oppRating,
  diff: g.diff,
  title: `v ${g.opponent} ${g.scored}-${g.conceded}: Opponent Rating ${g.oppRating.toFixed(2)}, Score Differential ${g.diff}, implied rating ${g.implied.toFixed(2)}`
}));
const teamRow = team => ({
  key: team,
  label: `${team} · ${rated[team].wins}-${rated[team].losses}`,
  opp: rated[team].oppRating,
  diff: rated[team].avgDiff
});
const AIRBENDERS = teamRow("Airbenders One");
const FLIGHT_CLUB = teamRow("Flight Club");
const EXAMPLE_1 = [
  {
    key: "a",
    label: "Team A wins 13-5 against an opponent rated -4",
    opp: -4,
    diff: 8
  },
  {
    key: "b",
    label: "Team B wins 13-10 against an opponent rated +3",
    opp: 3,
    diff: 3
  }
];

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

const FormatTour = () => {
  const [step, go] = useTourStep();
  const count = TOUR_STEPS.length;
  const current = () => TOUR_STEPS[step() - 1];
  const id = () => current().id;

  // 0 to 1 through the step's own animation; 1 at once with reduced motion.
  const [progress, setProgress] = createSignal(
    INTRO[id()] && !reducedMotion() ? 0 : 1
  );
  createEffect(
    on(id, n => {
      const ms = INTRO[n];
      if (!ms || reducedMotion()) return setProgress(1);
      setProgress(0);
      const start = performance.now();
      let frame = requestAnimationFrame(function tick(now) {
        setProgress(Math.min(1, (now - start) / ms));
        if (now - start < ms) frame = requestAnimationFrame(tick);
      });
      onCleanup(() => cancelAnimationFrame(frame));
    })
  );
  const settled = () => progress() >= 1;
  const discs = () => discLayout(step(), settled());

  let swipe = null;
  const onKeyDown = e => {
    if (e.altKey || e.metaKey || e.ctrlKey || e.shiftKey) return; // browser keys
    if (e.target.closest("input, select, textarea")) return;
    if (e.key === "ArrowRight") go(step() + 1);
    else if (e.key === "ArrowLeft") go(step() - 1);
    else return;
    e.preventDefault();
  };
  // Scrolls without touching the URL: a #anchor there would make the router
  // scroll back to it on every later step.
  // Focus moves there too, so the next Tab carries on from it.
  const jumpTo = id => {
    const target = document.getElementById(id);
    if (!target) return;
    target.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth" });
    target.setAttribute("tabindex", "-1");
    target.focus({ preventScroll: true });
  };
  const onStageClick = e => {
    const box = e.currentTarget.getBoundingClientRect();
    go(step() + (e.clientX - box.left < box.width / 3 ? -1 : 1));
  };

  return (
    <section
      class="mx-auto w-full max-w-sm rounded-[2rem] border border-gray-200 bg-white p-4 shadow-xl shadow-field-indigo-500/10"
      aria-roledescription="carousel"
      aria-label="How the Power Ranking and Brackets format works"
      onKeyDown={onKeyDown}
    >
      <div class="flex gap-1" aria-hidden="true">
        <For each={TOUR_STEPS}>
          {(_, i) => (
            <span
              class={clsx(
                "h-1 flex-1 rounded-full transition-colors duration-300",
                i() < step() ? "bg-field-indigo-500" : "bg-gray-200"
              )}
            />
          )}
        </For>
      </div>
      <div class="mt-2 flex items-center justify-between text-xs font-semibold text-gray-600">
        <span>
          Step {step()} of {count}
        </span>
        {/* One button whose job changes, so focus stays on it. */}
        <button
          type="button"
          class="-my-3 py-3 font-semibold text-field-indigo-500 underline"
          onClick={() => (step() < count ? jumpTo("go-deeper") : go(1))}
        >
          {step() < count ? "Skip" : "Start again"}
        </button>
      </div>

      <div
        class="relative mt-3 aspect-square min-h-[21rem] w-full cursor-pointer select-none overflow-hidden rounded-2xl bg-gradient-to-b from-field-indigo-50 to-white"
        onClick={onStageClick}
        onTouchStart={e =>
          (swipe =
            e.touches.length === 1
              ? { clientX: e.touches[0].clientX, clientY: e.touches[0].clientY }
              : null)
        }
        onTouchEnd={e => {
          const start = swipe;
          swipe = null;
          if (start === null || e.touches.length) return; // a pinch, not a swipe
          const dx = e.changedTouches[0].clientX - start.clientX;
          const dy = e.changedTouches[0].clientY - start.clientY;
          if (Math.abs(dx) < 40 || Math.abs(dy) >= Math.abs(dx)) return; // a scroll
          e.preventDefault(); // no tap after a swipe
          go(step() + (dx < 0 ? 1 : -1));
        }}
        data-testid="tour-stage"
      >
        <Field id={id()} discs={discs()} />
        <Switch>
          <Match when={id() === "points"}>
            <Scoreboard progress={progress()} settled={settled()} />
          </Match>
          <Match when={id() === "opposition"}>
            <Overlay>
              <RatingBars
                rows={EXAMPLE_1}
                wrap
                digits={0}
                legend={[
                  "Opponent Rating",
                  "Score Differential",
                  "Implied Rating"
                ]}
                caption="Example 1: Accounting for opponent strength"
              />
            </Overlay>
          </Match>
          <Match when={id() === "formula"}>
            <Overlay>
              <RatingBars
                rows={AIRBENDERS_GAMES}
                compact
                reference={{
                  label: "Power Rating",
                  value: rated["Airbenders One"].rating
                }}
                rowName="Game"
                legend={[
                  "Opponent Rating",
                  "Score Differential",
                  "Implied Rating"
                ]}
                caption="Airbenders One's games at Open Nationals"
              />
            </Overlay>
          </Match>
          <Match when={id() === "connected" || id() === "simultaneous"}>
            <Overlay>
              <Triangle
                all={id() === "simultaneous"}
                progress={progress()}
                settled={settled()}
              />
            </Overlay>
          </Match>
          <Match when={id() === "wins"}>
            <Overlay>
              <RatingBars
                rows={
                  settled()
                    ? [AIRBENDERS, FLIGHT_CLUB]
                    : [FLIGHT_CLUB, AIRBENDERS]
                }
                legend={[
                  "Avg Opponent Rating",
                  "Avg Score Differential",
                  "Power Rating"
                ]}
                caption="Airbenders One and Flight Club at Open Nationals"
              />
              <p
                class="mt-2 text-xs font-semibold text-gray-700"
                aria-hidden="true"
              >
                {settled() ? "Ordered by Power Rating" : "Ordered by W-L"}
              </p>
            </Overlay>
          </Match>
          <Match when={id() === "published"}>
            <p
              class="absolute inset-x-0 top-2 mx-auto w-fit rounded-full bg-white px-3 py-1 text-xs font-bold text-gray-900 shadow"
              aria-hidden="true"
            >
              {settled()
                ? "Power Ranking published"
                : `${Math.round(progress() * GAMES)} of ${GAMES} games completed`}
            </p>
          </Match>
        </Switch>
      </div>

      {/* Tall enough for the longest step, so Back and Next never move. */}
      <div class="mt-4 min-h-[11.5rem]" aria-live="polite" aria-atomic="true">
        <h3 class="font-display text-xl font-extrabold leading-tight text-gray-900 [text-wrap:balance]">
          {current().title}
        </h3>
        <p class="mt-2 text-sm text-gray-700 [text-wrap:pretty]">
          {current().body}
        </p>
      </div>

      <div class="mt-3 flex gap-3">
        {/* aria-disabled, not disabled, and one Next button whose job changes,
            so the focused button never disappears from under a keyboard. */}
        <Button
          variant="ghost"
          aria-disabled={step() === 1 ? "true" : undefined}
          onClick={() => step() > 1 && go(step() - 1)}
        >
          <Icon path={arrowLeft} class="h-4 w-4" aria-hidden="true" />
          Back
        </Button>
        <Button
          class="flex-1 whitespace-nowrap"
          onClick={() => (step() < count ? go(step() + 1) : jumpTo("try-it"))}
        >
          {step() < count ? "Next" : "Try it yourself"}
          <Icon
            path={step() < count ? arrowRight : arrowDown}
            class="h-4 w-4"
            aria-hidden="true"
          />
        </Button>
      </div>
    </section>
  );
};

const Overlay = props => (
  <div class="absolute inset-0 flex animate-dialog-in flex-col justify-center bg-white/95 p-3 motion-reduce:animate-none">
    {props.children}
  </div>
);

const Scoreboard = props => (
  <div
    class="absolute inset-0 flex animate-dialog-in flex-col items-center justify-center gap-3 motion-reduce:animate-none"
    aria-hidden="true"
  >
    <div class="flex items-start gap-4 font-display font-extrabold text-gray-900">
      <span class="flex flex-col items-center gap-1">
        <span class="flex h-14 w-14 items-center justify-center rounded-full bg-field-marigold-500 text-2xl tabular-nums">
          {Math.round(props.progress * 13)}
        </span>
        <span class="text-xs font-semibold">Team A</span>
      </span>
      <span class="flex h-14 items-center text-2xl text-gray-400">–</span>
      <span class="flex flex-col items-center gap-1">
        <span class="flex h-14 w-14 items-center justify-center rounded-full bg-field-indigo-500 text-2xl tabular-nums text-white">
          {Math.round(props.progress * 5)}
        </span>
        <span class="text-xs font-semibold">Opponent</span>
      </span>
    </div>
    <span
      class={clsx(
        "rounded-full bg-field-saffron-50 px-3 py-1 text-sm font-bold text-gray-900 transition-opacity duration-300",
        props.settled ? "opacity-100" : "opacity-0"
      )}
    >
      Score Differential +8
    </span>
  </div>
);

// The doc's Example 3 as a picture: three teams joined by their games. With
// `all`, a third game joins them, and their ratings settle round by round on a
// number line until each is its Average Opponent Rating + Average Score
// Differential.
const TRIANGLE_TEAMS = ["Team A", "Team B", "Team C"];
const ROUNDS = settle(TRIANGLE, TRIANGLE_TEAMS, 8);
const SOLVED = powerRatings(
  TRIANGLE.map(([a, b, by]) => [a, b, 13, 13 - by]),
  TRIANGLE_TEAMS
);
const lineX = value => 150 + value * 22;

const Pill = props => {
  const width = () => props.text.length * 6.2 + 14;
  return (
    <g transform={`translate(${props.x} ${props.y})`}>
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

const Triangle = props => {
  const nodes = () =>
    props.all
      ? { "Team A": [80, 38], "Team B": [150, 100], "Team C": [220, 38] }
      : { "Team A": [62, 64], "Team B": [150, 184], "Team C": [238, 64] };
  const r = () => (props.all ? 15 : 18);
  const at = team => nodes()[team];
  const mid = (a, b) => [(at(a)[0] + at(b)[0]) / 2, (at(a)[1] + at(b)[1]) / 2];
  const games = () => (props.all ? TRIANGLE : TRIANGLE.slice(0, 2));
  // Round by round while the step plays, then the solved ratings.
  const rating = team =>
    props.settled
      ? SOLVED[team].rating
      : ROUNDS[
          Math.min(
            ROUNDS.length - 1,
            Math.floor(props.progress * ROUNDS.length)
          )
        ][team];
  const lane = team => 150 + TRIANGLE_TEAMS.indexOf(team) * 26;
  const a = () => SOLVED["Team A"];
  const reduce = reducedMotion();
  return (
    <>
      <svg
        viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
        class="w-full"
        aria-hidden="true"
      >
        <Show when={!props.all}>
          <line
            x1={at("Team A")[0]}
            y1={at("Team A")[1]}
            x2={at("Team C")[0]}
            y2={at("Team C")[1]}
            stroke="#6B7280"
            stroke-width="1.5"
            stroke-dasharray="6 4"
            class="transition-opacity duration-300"
            style={{ opacity: props.settled ? 1 : 0 }}
          />
        </Show>
        <For each={games()}>
          {([winner, loser]) => (
            <line
              x1={at(winner)[0]}
              y1={at(winner)[1]}
              x2={at(loser)[0]}
              y2={at(loser)[1]}
              pathLength="1"
              stroke="#F7941D"
              stroke-width="2"
              stroke-linecap="round"
              class="animate-draw motion-reduce:animate-none"
            />
          )}
        </For>
        <For each={games()}>
          {([winner, loser, by]) => (
            <Pill
              x={mid(winner, loser)[0]}
              y={mid(winner, loser)[1]}
              text={`${winner.slice(-1)} by ${by}`}
            />
          )}
        </For>
        <Show when={!props.all}>
          <g
            class="transition-opacity duration-300"
            style={{ opacity: props.settled ? 1 : 0 }}
          >
            <Pill
              x={mid("Team A", "Team C")[0]}
              y={mid("Team A", "Team C")[1]}
              text="seven-point difference"
            />
          </g>
        </Show>
        <For each={TRIANGLE_TEAMS}>
          {team => (
            <g transform={`translate(${at(team)[0]} ${at(team)[1]})`}>
              <circle
                r={r()}
                fill={team === "Team A" ? "#FFC20E" : "#21388E"}
                stroke="#fff"
                stroke-width="2"
              />
              <text
                text-anchor="middle"
                dy="5"
                font-size="14"
                font-weight="800"
                fill={team === "Team A" ? "#111827" : "#fff"}
              >
                {team.slice(-1)}
              </text>
            </g>
          )}
        </For>
        <Show when={props.all}>
          <For each={ticks(-5, 5)}>
            {tick => (
              <>
                <line
                  x1={lineX(tick)}
                  x2={lineX(tick)}
                  y1="136"
                  y2="214"
                  stroke={tick === 0 ? "#9CA3AF" : "#F3F4F6"}
                />
                <text
                  x={lineX(tick)}
                  y="230"
                  text-anchor="middle"
                  font-size="10"
                  fill="#6B7280"
                >
                  {tick > 0 ? `+${tick}` : tick < 0 ? `−${-tick}` : "0"}
                </text>
              </>
            )}
          </For>
          <For each={TRIANGLE_TEAMS}>
            {team => (
              <g
                style={{
                  transform: `translate(${lineX(rating(team))}px, ${lane(team)}px)`,
                  transition: reduce ? "none" : "transform 300ms ease-out"
                }}
              >
                <circle
                  r="10"
                  fill={team === "Team A" ? "#FFC20E" : "#21388E"}
                  stroke="#fff"
                  stroke-width="2"
                />
                <text
                  text-anchor="middle"
                  dy="4"
                  font-size="11"
                  font-weight="800"
                  fill={team === "Team A" ? "#111827" : "#fff"}
                >
                  {team.slice(-1)}
                </text>
                <text
                  x={rating(team) >= 0 ? 15 : -15}
                  dy="4"
                  text-anchor={rating(team) >= 0 ? "start" : "end"}
                  font-size="11"
                  font-weight="700"
                  fill="#111827"
                  class="transition-opacity duration-300"
                  style={{ opacity: props.settled ? 1 : 0 }}
                >
                  {signed(SOLVED[team].rating)}
                </text>
              </g>
            )}
          </For>
        </Show>
      </svg>
      <Show when={props.all}>
        <p class="sr-only">
          Power Ratings:{" "}
          {TRIANGLE_TEAMS.map(t => `${t} ${signed(SOLVED[t].rating)}`).join(
            ", "
          )}
          .
        </p>
      </Show>
      <Show when={props.all}>
        {/* Team A's sum, in the charts' colours; there from the start, so
            nothing jumps when it fades in. */}
        <ul
          class={clsx(
            "mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-700 transition-opacity duration-300",
            props.settled ? "opacity-100" : "opacity-0"
          )}
        >
          <li class="font-bold text-gray-900">Team A</li>
          <li class="flex items-center gap-1.5">
            <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />
            Avg Opponent Rating {signed(a().oppRating)}
          </li>
          <li class="flex items-center gap-1.5">
            <span class="font-semibold text-gray-500">+</span>
            <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
            Avg Score Differential {signed(a().avgDiff)}
          </li>
          <li class="flex items-center gap-1.5">
            <span class="font-semibold text-gray-500">=</span>
            <span class="h-2.5 w-2.5 rounded-full bg-field-indigo-500" />
            Power Rating {signed(a().rating)}
          </li>
        </ul>
      </Show>
    </>
  );
};

// 31 discs that move between the field, the ranking and the brackets.
const Field = props => {
  const featured = () => props.discs[FEATURED];
  const reduce = reducedMotion();
  return (
    <svg
      viewBox={`0 0 ${STAGE.width} ${STAGE.height}`}
      class="absolute inset-0 h-full w-full"
      aria-hidden="true"
    >
      <Show when={props.id === "brackets" || props.id === "placements"}>
        <Index each={BANDS}>
          {(band, row) => (
            <g class="animate-dialog-in motion-reduce:animate-none">
              <rect
                x="4"
                y={rankedSpot(row * 8 + 1).y - 30}
                width={STAGE.width - 8}
                height="48"
                rx="10"
                fill={band().fill}
              />
              <text
                x="12"
                y={rankedSpot(row * 8 + 1).y - 17}
                font-size="10"
                font-weight="700"
                fill="#374151"
              >
                {band().label}
              </text>
            </g>
          )}
        </Index>
      </Show>
      <Show when={props.id === "fixtures"}>
        <For each={OPPONENTS}>
          {i => (
            <line
              x1={featured().x}
              y1={featured().y}
              x2={props.discs[i].x}
              y2={props.discs[i].y}
              pathLength="1"
              stroke="#F7941D"
              stroke-width="2"
              stroke-linecap="round"
              class="animate-draw motion-reduce:animate-none"
            />
          )}
        </For>
      </Show>
      <Index each={props.discs}>
        {(disc, i) => (
          <g
            style={{
              transform: `translate(${disc().x}px, ${disc().y}px) scale(${disc().r / 12})`,
              opacity: disc().opacity,
              transition: reduce
                ? "none"
                : `transform 700ms cubic-bezier(.2,.7,.2,1) ${i * 12}ms, opacity 400ms ease ${i * 12}ms`
            }}
          >
            <circle
              r="12"
              fill={i === FEATURED ? "#FFC20E" : "#21388E"}
              stroke="#fff"
              stroke-width="2"
            />
            <Show when={disc().label}>
              <text
                text-anchor="middle"
                dy="4"
                font-size="11"
                font-weight="700"
                fill={i === FEATURED ? "#111827" : "#fff"}
              >
                {disc().label}
              </text>
            </Show>
          </g>
        )}
      </Index>
      <Show when={props.id === "brackets"}>
        <text
          x={rankedSpot(25).x}
          y={rankedSpot(25).y + 24}
          text-anchor="middle"
          font-size="10"
          font-weight="700"
          fill="#374151"
        >
          bye
        </text>
      </Show>
    </svg>
  );
};

export default FormatTour;
