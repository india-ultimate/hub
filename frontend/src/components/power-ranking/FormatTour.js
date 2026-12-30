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
import MathStep from "./MathSteps";
import { OPEN_NATIONALS_GAMES } from "./openNationals2026.mjs";
import RatingBars from "./RatingBars";
import { richText } from "./richText.mjs";
import {
  BYE,
  discLayout,
  FEATURED,
  GAMES,
  OPPONENTS,
  rankedSpot,
  STAGE,
  TOUR_STEPS
} from "./tour.mjs";
import { useTourStep } from "./tourStep.mjs";

// How long each step's own animation runs before it settles, in ms.
const INTRO = {
  phases: 400,
  points: 1200,
  ratings: 1600,
  equations: 1500,
  disagree: 1600,
  "least-squares": 2600,
  smallest: 1800,
  dots: 1500,
  unplayed: 1400,
  centred: 1600,
  intuitive: 1500,
  simultaneous: 3200,
  expectations: 1400,
  practice: 1000,
  wins: 1000,
  published: 1400
};
const MATHS = new Set([
  "ratings",
  "equations",
  "disagree",
  "compare",
  "least-squares",
  "smallest",
  "dots",
  "unplayed",
  "centred",
  "intuitive",
  "simultaneous",
  "expectations"
]);

// Plain bands: marigold, peacock and saffron already mean something.
const BANDS = [
  { label: "1–8 Championship Bracket", fill: "#EEF1FA" },
  { label: "9–16 Placement Bracket", fill: "#FFFFFF" },
  { label: "17–24 Placement Bracket", fill: "#FFFFFF" },
  { label: "25–31 Placement Bracket", fill: "#FFFFFF" }
];
// The fixtures step's rows: competitive levels, not yet brackets.
const LEVELS = ["Stronger teams", "", "", "Weaker teams"];
// Step 1: some of the Power Ranking Phase's games, drawn faintly.
const PHASE_GAMES = Array.from({ length: 16 }, (_, k) => [
  2 * k,
  (2 * k + 5) % 31
]);

// Open Nationals, as in the format doc.
const teams = [...new Set(OPEN_NATIONALS_GAMES.flatMap(([a, b]) => [a, b]))];
const rated = powerRatings(OPEN_NATIONALS_GAMES, teams);
const ratings = Object.fromEntries(teams.map(t => [t, rated[t].rating]));
const AIRBENDERS_GAMES = gameBreakdown(
  "Airbenders One",
  OPEN_NATIONALS_GAMES,
  ratings
);
const teamRow = team => ({
  key: team,
  label: `${team} · ${rated[team].wins}W ${rated[team].losses}L`,
  opp: rated[team].oppRating,
  diff: rated[team].avgDiff
});
const AIRBENDERS = teamRow("Airbenders One");
const FLIGHT_CLUB = teamRow("Flight Club");
const EXAMPLE_1 = [
  {
    key: "a",
    label: "Team A wins 13–5 against an opponent rated −4",
    opp: -4,
    diff: 8
  },
  {
    key: "b",
    label: "Team B wins 13–10 against an opponent rated +3",
    opp: 3,
    diff: 3
  }
];

// The doc's own working for Airbenders One: average every opponent's rating,
// average every score differential, then add the two averages.
const fade = on =>
  clsx(
    "transition duration-300 motion-reduce:transition-none",
    on ? "opacity-100" : "translate-y-1 opacity-0"
  );
const Averages = props => {
  const team = rated["Airbenders One"];
  const cell = "py-1 text-right";
  return (
    <figure>
      <table class="w-full text-xs tabular-nums text-gray-900">
        <caption class="sr-only">
          Airbenders One's games at Open Nationals
        </caption>
        <thead class="text-[11px] leading-4 text-gray-600">
          <tr class="border-b border-gray-200">
            <th scope="col" class="py-1 text-left align-bottom font-semibold">
              Game
            </th>
            <th scope="col" class="py-1 text-right align-bottom font-semibold">
              <span class="mr-1 inline-block h-2 w-3 rounded-sm bg-field-peacock-500" />
              Opponent Rating
            </th>
            <th scope="col" class="py-1 text-right align-bottom font-semibold">
              <span class="mr-1 inline-block h-2 w-3 rounded-sm bg-field-saffron-500" />
              Score Differential
            </th>
          </tr>
        </thead>
        <tbody>
          <For each={AIRBENDERS_GAMES}>
            {g => (
              <tr class="border-t border-gray-100">
                <th scope="row" class="py-1 text-left font-normal">
                  v {g.opponent}{" "}
                  <span class="whitespace-nowrap text-gray-500">
                    {g.scored}–{g.conceded}
                  </span>
                </th>
                <td class={cell}>{signed(g.oppRating)}</td>
                <td class={cell}>{signed(g.diff, 0)}</td>
              </tr>
            )}
          </For>
          <tr
            class={clsx(
              "border-t border-gray-300 font-bold",
              fade(props.settled)
            )}
          >
            <th scope="row" class="py-1 text-left">
              Average
            </th>
            <td class={clsx(cell, "text-field-peacock-700")}>
              {signed(team.oppRating)}
            </td>
            <td class={clsx(cell, "text-field-saffron-700")}>
              {signed(team.avgDiff)}
            </td>
          </tr>
        </tbody>
      </table>
      <p
        class={clsx(
          "mt-2 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-center text-xs leading-5 text-gray-900",
          fade(props.settled)
        )}
      >
        {/* Each operator leads its term, so no line ends on a "+" or "=". */}
        <span class="whitespace-nowrap text-field-peacock-700">
          Avg Opponent Rating ({signed(team.oppRating)})
        </span>{" "}
        <span class="whitespace-nowrap">
          <span class="text-gray-500">+</span>{" "}
          <span class="text-field-saffron-700">
            Avg Score Differential ({signed(team.avgDiff)})
          </span>
        </span>{" "}
        <span class="whitespace-nowrap">
          <span class="text-gray-500">=</span>{" "}
          <span class="text-sm font-bold text-field-indigo-500">
            Power Rating ({signed(team.rating)})
          </span>
        </span>
      </p>
    </figure>
  );
};

const reducedMotion = () =>
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

const FormatTour = () => {
  const [step, go] = useTourStep();
  const count = TOUR_STEPS.length;
  const current = () => TOUR_STEPS[step() - 1];
  const id = () => current().id;
  // Names the example, so a reader sees when Team A becomes a new team.
  const example = () =>
    id() === "ratings"
      ? "Sample ratings"
      : MATHS.has(id())
        ? "Four-team example"
        : null;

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
      class="mx-auto w-full max-w-sm rounded-2xl border border-gray-200 bg-white p-4 shadow-xl shadow-field-indigo-500/10 lg:max-w-md"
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
        class="relative mt-3 aspect-square min-h-[21rem] w-full cursor-pointer select-none overflow-hidden rounded-lg bg-gray-50"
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
        data-settled={settled() ? "true" : "false"}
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
          <Match when={id() === "practice"}>
            <Overlay>
              <Averages settled={settled()} />
            </Overlay>
          </Match>
          <Match when={MATHS.has(id())}>
            <Overlay tagged>
              <MathStep id={id()} progress={progress()} settled={settled()} />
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
                {settled() ? "Ordered by Power Rating" : "Ordered by W–L"}
              </p>
              {/* Coloured like the bars; the "+" stays and the value keeps its
                  sign. Two columns, so both teams' chips line up. */}
              <div class="mt-2 grid w-fit grid-cols-[auto_auto] items-center gap-x-2 gap-y-1 text-xs font-bold tabular-nums text-gray-900">
                <For each={[AIRBENDERS, FLIGHT_CLUB]}>
                  {row => (
                    <>
                      <span class="font-semibold">{row.key}</span>
                      <span class="flex items-center gap-1 whitespace-nowrap">
                        <span class="rounded-full bg-field-peacock-50 px-1.5 py-0.5 text-field-peacock-700">
                          {signed(row.opp)}
                        </span>
                        <span class="text-gray-500">+</span>
                        <span class="rounded-full bg-field-saffron-50 px-1.5 py-0.5 text-field-saffron-700">
                          {signed(row.diff)}
                        </span>
                        <span class="text-gray-500">=</span>
                        <span class="rounded-full bg-field-indigo-50 px-1.5 py-0.5 text-field-indigo-500">
                          {signed(row.opp + row.diff)}
                        </span>
                      </span>
                    </>
                  )}
                </For>
              </div>
            </Overlay>
          </Match>
          <Match when={id() === "published"}>
            <p
              class="absolute inset-x-0 top-3 mx-auto w-fit rounded-full border border-gray-200 bg-white px-3 py-1 text-xs font-bold text-gray-900"
              aria-hidden="true"
            >
              {settled()
                ? "Power Ranking published"
                : `${Math.round(progress() * GAMES)} of ${GAMES} games completed`}
            </p>
          </Match>
        </Switch>
        <Show when={example()}>
          <p class="absolute left-2 top-2 rounded-full border border-gray-200 bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-gray-600">
            {example()}
          </p>
        </Show>
      </div>

      {/* Tall enough for the longest step, so Back and Next never move. */}
      <div class="mt-4 min-h-[13rem]" aria-live="polite" aria-atomic="true">
        <p class="mb-1 text-xs font-bold uppercase tracking-wider text-field-saffron-700">
          {current().chapter}
        </p>
        <h3 class="font-display text-xl font-extrabold leading-tight text-gray-900 [text-wrap:balance]">
          {current().title}
        </h3>
        <p class="mt-2 text-sm text-gray-700 [text-wrap:pretty]">
          <Rich text={current().body} />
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

// Words coloured like their chart marks; the -700 steps keep text at 4.5:1 or
// better on white and gray-50, and the weight means colour never works alone.
const ROLE = {
  rating: "font-semibold text-field-indigo-500",
  diff: "font-semibold text-field-saffron-700",
  opp: "font-semibold text-field-peacock-700",
  miss: "font-semibold text-red-700",
  you: "font-semibold text-field-marigold-700 underline decoration-field-marigold-500 decoration-2 underline-offset-2"
};
// The colour goes outermost, so bold words inside it keep both.
const Rich = props => (
  <For each={richText(props.text)}>
    {s => {
      let words = s.text;
      if (s.italic) words = <em>{words}</em>;
      if (s.bold)
        words = (
          <strong class={clsx("font-bold", !s.role && "text-gray-900")}>
            {words}
          </strong>
        );
      if (s.role) words = <span class={ROLE[s.role]}>{words}</span>;
      return words;
    }}
  </For>
);

// tagged: the corner tag is showing, so the content centres in the space below it.
const Overlay = props => (
  <div
    class={clsx(
      "absolute inset-0 flex animate-dialog-in flex-col justify-center bg-gray-50/95 p-3 motion-reduce:animate-none",
      props.tagged && "pt-11"
    )}
  >
    {props.children}
  </div>
);

const diffChip = on =>
  clsx(
    "rounded-full bg-field-saffron-50 px-2.5 py-0.5 text-sm font-bold tabular-nums transition-opacity duration-300",
    on ? "opacity-100" : "opacity-0"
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
        <span class={diffChip(props.settled)}>+8</span>
      </span>
      <span class="flex h-14 items-center text-2xl text-gray-400">–</span>
      <span class="flex flex-col items-center gap-1">
        {/* Gray, not navy: navy discs mean ratings from step 5 on. */}
        <span class="flex h-14 w-14 items-center justify-center rounded-full bg-gray-700 text-2xl tabular-nums text-white">
          {Math.round(props.progress * 5)}
        </span>
        <span class="text-xs font-semibold">Opponent</span>
        <span class={diffChip(props.settled)}>−8</span>
      </span>
    </div>
    <p
      class={clsx(
        "text-xs text-gray-600 transition-opacity duration-300",
        props.settled ? "opacity-100" : "opacity-0"
      )}
    >
      Score differential
    </p>
  </div>
);

// The yellow disc is one team followed from step to step.
const YOUR_TEAM = {
  phases: "Your team",
  fixtures: "Your team",
  published: "Your team",
  brackets: "Your team",
  placements: "Your team: ranked 4th, finished 3rd"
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
      <Show
        when={
          props.id === "brackets" ||
          props.id === "placements" ||
          props.id === "fixtures"
        }
      >
        <Index each={BANDS}>
          {(band, row) => (
            <g class="animate-dialog-in motion-reduce:animate-none">
              <rect
                x="4"
                y={rankedSpot(row * 8 + 1).y - 32}
                width={STAGE.width - 8}
                height="50"
                rx="8"
                fill={props.id === "fixtures" ? "#FFFFFF" : band().fill}
                stroke="#E5E7EB"
              />
              <text
                x="12"
                y={rankedSpot(row * 8 + 1).y - 18}
                font-size="12.5"
                font-weight="600"
                fill="#374151"
              >
                {props.id === "fixtures" ? LEVELS[row] : band().label}
              </text>
            </g>
          )}
        </Index>
      </Show>
      <Show when={props.id === "phases"}>
        <g class="animate-dialog-in motion-reduce:animate-none">
          <For each={PHASE_GAMES}>
            {([a, b]) => (
              <line
                x1={props.discs[a].x}
                y1={props.discs[a].y}
                x2={props.discs[b].x}
                y2={props.discs[b].y}
                stroke="#9CA3AF"
                stroke-opacity="0.45"
              />
            )}
          </For>
          <text
            x="74"
            y="48"
            text-anchor="middle"
            font-size="11"
            font-weight="700"
            fill="#374151"
          >
            Power Ranking Phase
          </text>
          <text
            x="226"
            y="48"
            text-anchor="middle"
            font-size="11"
            font-weight="700"
            fill="#374151"
          >
            Placement Bracket Phase
          </text>
          <path
            d="M143 128 h10 m-4 -4 l4 4 l-4 4"
            fill="none"
            stroke="#6B7280"
            stroke-width="1.5"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
          {/* A preview of the four brackets; the followed team ranks 4th. */}
          <Index each={BANDS}>
            {(band, row) => (
              <g transform={`translate(158 ${70 + row * 30})`}>
                <rect
                  width="136"
                  height="24"
                  rx="6"
                  fill={band().fill}
                  stroke="#E5E7EB"
                />
                <For each={Array.from({ length: row === 3 ? 7 : 8 })}>
                  {(_, k) => (
                    <circle
                      cx={15 + k() * 15}
                      cy="12"
                      r="5"
                      fill={row === 0 && k() === 3 ? "#FFC20E" : "#21388E"}
                      fill-opacity={row === 0 && k() === 3 ? 1 : 0.55}
                    />
                  )}
                </For>
              </g>
            )}
          </Index>
        </g>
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
              stroke="#21388E"
              stroke-opacity="0.5"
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
              style={{
                fill:
                  i === FEATURED
                    ? "#FFC20E"
                    : disc().muted
                      ? "#B8C0DE"
                      : "#21388E",
                transition: reduce ? "none" : "fill 400ms ease"
              }}
              stroke="#fff"
              stroke-width="2"
            />
            <Show when={disc().label}>
              <text
                text-anchor="middle"
                dy="4.5"
                font-size="12"
                font-weight="700"
                fill={i === FEATURED ? "#111827" : "#fff"}
              >
                {disc().label}
              </text>
            </Show>
          </g>
        )}
      </Index>
      <Show when={YOUR_TEAM[props.id]}>
        <circle cx="12" cy="246" r="5" fill="#FFC20E" />
        <text x="22" y="250" font-size="12" fill="#374151">
          {YOUR_TEAM[props.id]}
        </text>
      </Show>
      <Show when={props.id === "brackets"}>
        {/* The 25th-ranked team and its bye, paired in one outline. */}
        <rect
          x={rankedSpot(BYE).x - 16}
          y={rankedSpot(BYE).y - 16}
          width={rankedSpot(BYE + 1).x - rankedSpot(BYE).x + 32}
          height="32"
          rx="16"
          fill="none"
          stroke="#9CA3AF"
          class="animate-dialog-in motion-reduce:animate-none"
        />
        <g
          transform={`translate(${rankedSpot(BYE + 1).x} ${rankedSpot(BYE + 1).y})`}
          class="animate-dialog-in motion-reduce:animate-none"
        >
          <circle
            r="12"
            fill="none"
            stroke="#9CA3AF"
            stroke-width="1.5"
            stroke-dasharray="3 3"
          />
          <text
            text-anchor="middle"
            dy="3.5"
            font-size="10"
            font-weight="600"
            fill="#6B7280"
          >
            bye
          </text>
        </g>
      </Show>
    </svg>
  );
};

export default FormatTour;
