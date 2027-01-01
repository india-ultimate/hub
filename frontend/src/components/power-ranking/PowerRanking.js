import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowDown, arrowRight, arrowUp } from "solid-heroicons/solid";
import { createMemo, createSignal, For, Index, Show } from "solid-js";
import { createStore } from "solid-js/store";

import { linkedGroups, powerRatings, signed } from "../../powerRating";
import Accordion from "../Accordion";
import { rankPowerPool } from "../simulations/powerFormat.mjs";
import PillTabs from "../tabs/PillTabs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import FormatTour from "./FormatTour";
import FormulaColumns from "./FormulaColumns";
import { NATIONALS, standings } from "./nationals2026.mjs";
import RatingBars from "./RatingBars";
import { TOUR_STEPS } from "./tour.mjs";
import { useTourStep } from "./tourStep.mjs";

// Words in the colour of their chart marks, in the darker step that reads on
// white: opponent rating peacock, score differential saffron, ratings indigo.
const OPP = "text-field-peacock-700";
const DIFF = "text-field-saffron-700";
const RATING = "text-field-indigo-500";
const KEY = "text-gray-900";

const Section = props => (
  <section id={props.id} class="scroll-mt-24 py-10 md:py-14">
    <p class="text-xs font-bold uppercase tracking-wider text-field-saffron-700">
      {props.eyebrow}
    </p>
    <h2 class="mt-1 font-display text-2xl font-extrabold text-gray-900 [text-wrap:balance] md:text-3xl">
      {props.title}
    </h2>
    <Show when={props.sub}>
      <p class="mt-2 max-w-2xl text-gray-600 [text-wrap:pretty]">{props.sub}</p>
    </Show>
    <div class="mt-6">{props.children}</div>
  </section>
);

// Hero ######################################################################

const Hero = () => (
  <section class="grid grid-cols-1 items-center gap-8 pb-6 pt-4 md:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] md:items-start md:gap-12 md:pt-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)]">
    <div>
      <span class="inline-flex items-center gap-2 whitespace-nowrap rounded-full bg-field-peacock-50 px-3 py-1 text-xs font-bold text-field-peacock-700 md:text-sm">
        Tournament format
      </span>
      <h1 class="mt-4 font-display text-[2.35rem] font-extrabold leading-none text-gray-900 [text-wrap:balance] md:text-[3.4rem] md:leading-[.98]">
        Power Ranking and Brackets
      </h1>
      <p class="mt-4 max-w-xl text-lg text-gray-700 [text-wrap:pretty]">
        The format is designed to reduce dependency on initial seeding, account
        for the <strong class={OPP}>strength of opposition</strong>, and
        consider <strong class={DIFF}>actual match scores</strong> rather than
        just win-loss records.
      </p>
      <TourSteps />
    </div>
    <div class="md:sticky md:top-24">
      <FormatTour />
    </div>
  </section>
);

// The tour's steps as a list beside it on wider screens.
const TourSteps = () => {
  const [step, go] = useTourStep();
  return (
    <ol class="mt-8 hidden space-y-1 md:block">
      <For each={TOUR_STEPS}>
        {(item, i) => (
          <li>
            <Show when={item.chapter !== TOUR_STEPS[i() - 1]?.chapter}>
              <p
                class={clsx(
                  "px-3 pb-1 text-xs font-bold uppercase tracking-wider text-field-saffron-700",
                  i() > 0 && "pt-4"
                )}
              >
                {item.chapter}
              </p>
            </Show>
            <button
              type="button"
              class={clsx(
                "flex min-h-[44px] w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm transition-colors",
                step() === i() + 1
                  ? "bg-field-indigo-50 font-bold text-gray-900"
                  : "text-gray-600 hover:bg-gray-50"
              )}
              aria-current={step() === i() + 1 ? "step" : undefined}
              onClick={() => go(i() + 1)}
            >
              <span
                class={clsx(
                  "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold",
                  step() === i() + 1
                    ? "bg-field-indigo-500 text-white"
                    : "bg-gray-100 text-gray-700"
                )}
              >
                {i() + 1}
              </span>
              {item.title}
            </button>
          </li>
        )}
      </For>
    </ol>
  );
};

// Playground ################################################################

const TEAMS = ["Sharks", "Comets", "Owls", "Tides", "Kites", "Dunes"];
const FIXTURES = [
  ["Sharks", "Owls"],
  ["Sharks", "Tides"],
  ["Sharks", "Kites"],
  ["Comets", "Kites"],
  ["Comets", "Dunes"],
  ["Comets", "Tides"],
  ["Owls", "Tides"],
  ["Owls", "Dunes"],
  ["Kites", "Dunes"]
];
const PRESETS = {
  schedule: {
    label: "Strength of opposition",
    note: () => (
      <>
        Tides won once and Comets twice, yet{" "}
        <strong class={KEY}>Tides rank higher</strong> because they faced
        considerably <strong class={OPP}>stronger opposition</strong>.
      </>
    ),
    scores: [
      [13, 11],
      [13, 6],
      [13, 4],
      [13, 11],
      [13, 12],
      [11, 13],
      [13, 7],
      [13, 5],
      [10, 13]
    ]
  },
  points: {
    label: "Every point matters",
    note: () => (
      <>
        Sharks are unbeaten and beat Owls, but only by{" "}
        <strong class={DIFF}>a point or two</strong> each time.{" "}
        <strong class={KEY}>Owls still rank first</strong>, because head-to-head
        results are not overriding criteria.
      </>
    ),
    scores: [
      [13, 12],
      [13, 11],
      [13, 11],
      [13, 9],
      [9, 13],
      [8, 13],
      [13, 3],
      [13, 2],
      [13, 10]
    ]
  },
  blank: {
    label: "Start empty",
    note: () => (
      <>
        Fill in scores one at a time. Each time, the algorithm{" "}
        <strong class={KEY}>recalculates the ratings</strong> using all
        completed games.
      </>
    ),
    scores: FIXTURES.map(() => ["", ""])
  }
};

const winsRanks = rows => {
  const order = [...TEAMS].sort(
    (a, b) =>
      rows[b].wins - rows[a].wins ||
      rows[b].avgDiff * rows[b].played - rows[a].avgDiff * rows[a].played
  );
  return Object.fromEntries(order.map((team, i) => [team, i + 1]));
};

const Playground = () => {
  const [preset, setPreset] = createSignal("schedule");
  const [scores, setScores] = createStore(
    PRESETS.schedule.scores.map(pair => [...pair])
  );
  const [edited, setEdited] = createSignal(false);
  const choose = id => {
    setPreset(id);
    setEdited(false);
    setScores(PRESETS[id].scores.map(pair => [...pair]));
  };
  const setScore = (i, side, value) => {
    setEdited(true);
    setScores(i, side, value);
  };

  const table = createMemo(() => {
    const games = FIXTURES.flatMap(([a, b], i) => {
      const [x, y] = scores[i];
      return x === "" || y === "" ? [] : [[a, b, Number(x), Number(y)]];
    });
    const rows = powerRatings(games, TEAMS);
    const byWins = winsRanks(rows);
    // As on the standings: no ratings until results link every team.
    const linked =
      games.length > 0 &&
      linkedGroups(
        TEAMS,
        games.map(([a, b]) => [a, b])
      ).length === 1;
    return {
      played: games.length,
      linked,
      rows: linked
        ? rankPowerPool(games, TEAMS).map(({ team, rank }) => ({
            team,
            rank,
            byWins: byWins[team],
            ...rows[team]
          }))
        : TEAMS.map(team => ({
            team,
            rank: "",
            wins: rows[team].wins,
            losses: rows[team].losses
          }))
    };
  });

  const summary = () => {
    const { played, linked, rows } = table();
    const climber = rows.find(row => row.byWins > row.rank);
    return (
      <Show
        when={linked}
        fallback={`Ratings appear once results link every team, directly or through common opponents. ${played} of ${FIXTURES.length} games completed.`}
      >
        <>
          {rows[0].team} lead with a Power Rating of{" "}
          <strong class={RATING}>{signed(rows[0].rating)}</strong> after{" "}
          {played} of {FIXTURES.length} games.
          {climber && (
            <>
              {" "}
              <strong class={KEY}>
                {climber.team} rank {climber.rank}
              </strong>
              , though their W–L Rank is {climber.byWins}.
            </>
          )}
        </>
      </Show>
    );
  };

  return (
    <Section
      id="try-it"
      eyebrow="Try it yourself"
      title="Edit a score and every Power Rating recalculates"
      sub={
        <>
          Six teams, three games each against predetermined opponents. Ratings
          are calculated simultaneously from all completed games, so{" "}
          <strong class={KEY}>one score can move every team</strong>.
        </>
      }
    >
      <PillTabs
        align="start"
        tabs={Object.entries(PRESETS).map(([id, p]) => ({
          id,
          label: p.label
        }))}
        activeTab={preset}
        onTabChange={choose}
      />
      <p class="-mt-2 mb-5 max-w-2xl text-sm text-gray-700 [text-wrap:pretty]">
        {edited()
          ? "These are your scores now. The table shows where they leave each team."
          : PRESETS[preset()].note()}
      </p>
      <div class="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card class="order-last lg:order-none">
          <h3 class="font-display text-lg font-bold text-gray-900">Games</h3>
          <ul class="mt-3 divide-y divide-gray-100">
            <Index each={FIXTURES}>
              {(fixture, i) => (
                <li class="grid grid-cols-[1fr_auto_auto_auto_1fr] items-center gap-2 py-2">
                  <label
                    for={`score-${i}-0`}
                    class="truncate text-right text-sm font-semibold text-gray-900"
                  >
                    {fixture()[0]}
                  </label>
                  <ScoreInput
                    id={`score-${i}-0`}
                    value={scores[i][0]}
                    onInput={v => setScore(i, 0, v)}
                    label={`${fixture()[0]} score against ${fixture()[1]}`}
                  />
                  <span aria-hidden="true" class="text-gray-400">
                    –
                  </span>
                  <ScoreInput
                    id={`score-${i}-1`}
                    value={scores[i][1]}
                    onInput={v => setScore(i, 1, v)}
                    label={`${fixture()[1]} score against ${fixture()[0]}`}
                  />
                  <label
                    for={`score-${i}-1`}
                    class="truncate text-sm font-semibold text-gray-900"
                  >
                    {fixture()[1]}
                  </label>
                </li>
              )}
            </Index>
          </ul>
        </Card>
        <div class="min-w-0">
          <div class="relative overflow-x-auto rounded-2xl border border-gray-200 bg-white">
            <table class="w-full text-left text-sm">
              <caption class="sr-only">Power Ranking</caption>
              <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600 [&_th]:align-bottom [&_th]:[text-wrap-style:balance]">
                <tr>
                  <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
                    Rank
                  </th>
                  <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
                    Team
                  </th>
                  <th
                    scope="col"
                    class="whitespace-nowrap px-2 py-3 font-semibold sm:px-3"
                  >
                    W–L
                  </th>
                  <FormulaColumns head />
                  <th
                    scope="col"
                    class="px-2 py-3 text-right font-semibold sm:px-3"
                  >
                    W–L Rank
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                <For each={table().rows}>
                  {row => (
                    <tr class="bg-white">
                      <td class="px-2 py-3 font-semibold tabular-nums text-gray-900 sm:px-3">
                        {row.rank}
                      </td>
                      <th
                        scope="row"
                        class="px-2 py-3 font-semibold text-gray-900 sm:px-3"
                      >
                        {row.team}
                      </th>
                      <td class="whitespace-nowrap px-2 py-3 tabular-nums text-gray-700 sm:px-3">
                        {row.wins}–{row.losses}
                      </td>
                      <FormulaColumns
                        opp={row.oppRating}
                        diff={row.avgDiff}
                        rating={row.rating}
                      />
                      <td class="px-2 py-3 text-right sm:px-3">
                        <Show when={row.rating !== undefined}>
                          <Movement rank={row.rank} byWins={row.byWins} />
                        </Show>
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
          <MovementKey />
          <p
            role="status"
            aria-atomic="true"
            class="mt-3 text-sm text-gray-700"
          >
            {summary()}
          </p>
        </div>
      </div>
    </Section>
  );
};

// What the arrow beside a rank means: W–L Rank in the playground, the official
// Swiss Rank for each Nationals.
const MovementKey = props => (
  <p class="mt-2 flex flex-wrap items-center gap-x-1 text-xs text-gray-600">
    <span class="inline-flex items-center font-bold text-field-green-700">
      <Icon path={arrowUp} class="h-3.5 w-3.5" aria-hidden="true" />2
    </span>
    beside a {props.swiss ? "Swiss Rank" : "W–L Rank"}: two places higher than{" "}
    {props.swiss ? "in the Swiss standings" : "on wins alone"}.
  </p>
);

const ScoreInput = props => (
  <input
    id={props.id}
    type="number"
    inputmode="numeric"
    min="0"
    max="30"
    value={props.value}
    aria-label={props.label}
    placeholder="–"
    onInput={e => {
      const v = e.target.value;
      const clamped =
        v === ""
          ? ""
          : String(Math.max(0, Math.min(30, Math.floor(Number(v)))));
      // The store skips an unchanged value, so correct the box itself too.
      e.target.value = clamped;
      props.onInput(clamped);
    }}
    class="h-11 w-14 rounded-xl border border-gray-300 bg-gray-50 text-center font-display text-lg font-bold tabular-nums text-gray-900 [appearance:textfield] focus:border-field-indigo-500 focus:outline-none focus:ring-2 focus:ring-field-indigo-500 [&::-webkit-inner-spin-button]:appearance-none"
  />
);

const Movement = props => {
  const change = () => props.byWins - props.rank;
  return (
    <span class="inline-flex items-center justify-end gap-1 tabular-nums text-gray-600">
      {props.byWins}
      <Show when={change() !== 0}>
        <span
          class={clsx(
            "inline-flex items-center text-xs font-bold",
            change() > 0 ? "text-field-green-700" : "text-red-700"
          )}
        >
          <Icon
            path={change() > 0 ? arrowUp : arrowDown}
            class="h-3.5 w-3.5"
            aria-hidden="true"
          />
          {Math.abs(change())}
          <span class="sr-only">
            {` ${Math.abs(change()) === 1 ? "place" : "places"} ${change() > 0 ? "higher" : "lower"} in the Power Ranking`}
          </span>
        </span>
      </Show>
    </span>
  );
};

// How it works ##############################################################

const Slider = props => (
  <label class="block">
    <span class="flex items-baseline justify-between text-sm">
      <span class="font-medium text-gray-700">{props.label}</span>
      <span
        class={clsx("font-display font-bold tabular-nums", props.tone ?? KEY)}
      >
        {props.format ? props.format(props.value) : props.value}
      </span>
    </span>
    <input
      type="range"
      min={props.min}
      max={props.max}
      step="1"
      value={props.value}
      onInput={e => props.onInput(Number(e.target.value))}
      // Drawn by hand in the bars' -500 colour: a native slider in a light
      // accent turns its empty track dark. The filled part ends at --fill. A
      // light colour gets a darker ring, since a thumb needs 3:1 on white.
      style={{
        "--fill": `${((props.value - props.min) / (props.max - props.min)) * 100}%`,
        "--ring": props.ring ?? "#fff"
      }}
      class={clsx(
        "mt-2 h-11 w-full cursor-pointer appearance-none bg-transparent focus-visible:outline-none",
        "[&::-webkit-slider-runnable-track]:h-1.5 [&::-webkit-slider-runnable-track]:rounded-full [&::-webkit-slider-runnable-track]:bg-[linear-gradient(to_right,currentColor_var(--fill),#E5E7EB_var(--fill))]",
        "[&::-webkit-slider-thumb]:-mt-[7px] [&::-webkit-slider-thumb]:box-border [&::-webkit-slider-thumb]:h-5 [&::-webkit-slider-thumb]:w-5 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-solid [&::-webkit-slider-thumb]:border-[color:var(--ring)] [&::-webkit-slider-thumb]:bg-current [&::-webkit-slider-thumb]:shadow [&:focus-visible::-webkit-slider-thumb]:ring-2 [&:focus-visible::-webkit-slider-thumb]:ring-field-indigo-500",
        "[&::-moz-range-progress]:h-1.5 [&::-moz-range-progress]:rounded-full [&::-moz-range-progress]:bg-current [&::-moz-range-thumb]:box-border [&::-moz-range-thumb]:h-5 [&::-moz-range-thumb]:w-5 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-[color:var(--ring)] [&::-moz-range-thumb]:bg-current [&::-moz-range-thumb]:shadow [&::-moz-range-track]:h-1.5 [&::-moz-range-track]:rounded-full [&::-moz-range-track]:bg-gray-200 [&:focus-visible::-moz-range-thumb]:ring-2 [&:focus-visible::-moz-range-thumb]:ring-field-indigo-500",
        props.color ?? "text-field-indigo-500"
      )}
    />
  </label>
);

const Predictor = () => {
  const [ratings, setRatings] = createStore({ A: 5, B: 2, C: -3 });
  const pairs = [
    ["A", "B"],
    ["B", "C"],
    ["A", "C"]
  ];
  const line = ([x, y]) => {
    const gap = ratings[x] - ratings[y];
    const [win, lose] = gap > 0 ? [x, y] : [y, x];
    const by = Math.abs(gap);
    return (
      <>
        {gap === 0 ? (
          <>
            Team {x} and Team {y} have an expected score differential of&nbsp;
            <strong class={RATING}>0</strong>
          </>
        ) : (
          <>
            {/* "Team B by 3 points" wraps as one, never "3 points" alone. */}
            Team {win} would be expected to beat{" "}
            <span class="whitespace-nowrap">
              Team {lose} by{" "}
              <strong class={RATING}>
                {by} {by === 1 ? "point" : "points"}
              </strong>
            </span>
          </>
        )}
      </>
    );
  };
  return (
    <Card>
      <p class="text-xs font-bold uppercase tracking-wider text-gray-500">
        The rule
      </p>
      <h3 class="mt-1 font-display text-lg font-bold text-gray-900">
        The difference between two ratings is the expected score differential
      </h3>
      <p class="mt-1 text-sm text-gray-600">
        Ratings are centred around zero.{" "}
        <strong class={KEY}>
          A negative rating does not indicate a penalty.
        </strong>
      </p>
      <div class="mt-4 space-y-3">
        <For each={["A", "B", "C"]}>
          {team => (
            <Slider
              label={`Team ${team}`}
              min={-10}
              max={10}
              value={ratings[team]}
              tone={RATING}
              format={v => signed(v, 0)}
              onInput={v => setRatings(team, v)}
            />
          )}
        </For>
      </div>
      <ul
        role="status"
        aria-atomic="true"
        class="mt-4 space-y-1 text-sm text-gray-700 [text-wrap:pretty]"
      >
        <For each={pairs}>{pair => <li>{line(pair)}</li>}</For>
      </ul>
    </Card>
  );
};

const Opposition = () => {
  const [a, setA] = createStore({ margin: 8, opp: -4 });
  const [b, setB] = createStore({ margin: 3, opp: 3 });
  const implied = side => side.opp + side.margin;
  const verdict = () => {
    const gap = implied(b) - implied(a);
    return (
      <>
        {gap === 0 ? (
          "Both teams performed equally well relative to their opposition."
        ) : (
          <>
            <strong class={KEY}>Team {gap > 0 ? "Y" : "X"}</strong> has
            delivered a stronger performance relative to its opposition.
          </>
        )}
      </>
    );
  };
  const Side = props => (
    <div
      class={clsx(
        "relative rounded-lg border p-4 transition-colors",
        props.best
          ? "border-field-indigo-500 bg-field-indigo-50"
          : "border-gray-200"
      )}
    >
      {/* On the border, so it never squeezes the team name. */}
      <Show when={props.best}>
        <span class="absolute -top-2.5 right-3 rounded-full bg-field-indigo-500 px-2 py-0.5 text-xs font-bold text-white">
          Stronger
        </span>
      </Show>
      <p class="font-display font-bold text-gray-900">Team {props.name}</p>
      <div class="mt-3 space-y-3">
        <Slider
          label="Wins by"
          min={1}
          max={13}
          value={props.side.margin}
          tone={DIFF}
          color="text-field-saffron-500"
          ring="#A45A06"
          onInput={v => props.set("margin", v)}
        />
        <Slider
          label="Against an opponent rated"
          min={-8}
          max={8}
          value={props.side.opp}
          tone={OPP}
          color="text-field-peacock-500"
          format={v => signed(v, 0)}
          onInput={v => props.set("opp", v)}
        />
      </div>
      <p class="mt-3 text-sm text-gray-700">Implied Rating</p>
      <p class="font-display text-lg font-extrabold tabular-nums text-gray-900">
        <span class={OPP}>{signed(props.side.opp, 0)}</span>
        {" + "}
        <span class={DIFF}>{props.side.margin}</span>
        {" = "}
        <span class={RATING}>{signed(implied(props.side), 0)}</span>
      </p>
    </div>
  );
  return (
    <Card>
      <p class="text-xs font-bold uppercase tracking-wider text-gray-500">
        Example · two separate games
      </p>
      <h3 class="mt-1 font-display text-lg font-bold text-gray-900">
        Accounting for opponent strength
      </h3>
      <div class="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Side name="X" side={a} set={setA} best={implied(a) > implied(b)} />
        <Side name="Y" side={b} set={setB} best={implied(b) > implied(a)} />
      </div>
      <p role="status" aria-atomic="true" class="mt-4 text-sm text-gray-700">
        {verdict()}
      </p>
    </Card>
  );
};

const NeverMet = () => {
  const [ab, setAb] = createSignal(4);
  const [bc, setBc] = createSignal(3);
  const gap = () => {
    const rows = powerRatings(
      [
        ["A", "B", 13, 13 - ab()],
        ["B", "C", 13, 13 - bc()]
      ],
      ["A", "B", "C"]
    );
    return Math.round(rows.A.rating - rows.C.rating);
  };
  const Node = props => (
    <span class="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-field-indigo-500 font-display text-lg font-bold text-white">
      {props.children}
    </span>
  );
  return (
    <Card>
      <p class="text-xs font-bold uppercase tracking-wider text-gray-500">
        Example · three new teams
      </p>
      <h3 class="mt-1 font-display text-lg font-bold text-gray-900">
        Comparing teams that haven't played each other
      </h3>
      <div
        class="mt-5 flex items-center justify-between gap-1"
        aria-hidden="true"
      >
        <Node>A</Node>
        <span class="flex-1 border-t-2 border-gray-300 text-center text-xs font-bold text-gray-700">
          <span class={clsx("relative -top-3 bg-white px-1", DIFF)}>
            by {ab()}
          </span>
        </span>
        <Node>B</Node>
        <span class="flex-1 border-t-2 border-gray-300 text-center text-xs font-bold text-gray-700">
          <span class={clsx("relative -top-3 bg-white px-1", DIFF)}>
            by {bc()}
          </span>
        </span>
        <Node>C</Node>
      </div>
      {/* The tour's gap bracket. The label sits under it, not on it, so it
      needs no pill and can wrap on a narrow phone. */}
      <div class="mt-1" aria-hidden="true">
        <div class="mx-6 h-3 border-x-[1.5px] border-b-[1.5px] border-gray-400" />
        <p class="mt-1.5 text-center text-xs font-bold text-gray-900 [text-wrap:balance]">
          Team A and Team C have not played
        </p>
      </div>
      <div class="mt-4 space-y-3">
        <Slider
          label="Team A beats Team B by"
          min={0}
          max={12}
          value={ab()}
          tone={DIFF}
          color="text-field-saffron-500"
          ring="#A45A06"
          onInput={setAb}
        />
        <Slider
          label="Team B beats Team C by"
          min={0}
          max={12}
          value={bc()}
          tone={DIFF}
          color="text-field-saffron-500"
          ring="#A45A06"
          onInput={setBc}
        />
      </div>
      <p role="status" aria-atomic="true" class="mt-4 text-sm text-gray-700">
        These results suggest a{" "}
        <strong class={RATING}>{gap()}-point difference in strength</strong>{" "}
        between Team A and Team C.
      </p>
    </Card>
  );
};

const HowItWorks = () => (
  <Section
    id="how-it-works"
    eyebrow="How does Power Ranking work?"
    title="Understanding the mathematics"
    sub={
      <>
        Every team is assigned a <em class="pr-0.5">numerical rating</em>{" "}
        representing its relative strength. The algorithm uses least-squares
        regression to find the set of team ratings that{" "}
        <strong class={KEY}>best explains the collective results</strong> of the
        tournament. It is very similar to the Power Ranking system used at
        Windmill. The tables below split each rating into Average Opponent
        Rating + Average Score Differential: the same rating in two parts, not a
        second calculation.
      </>
    }
  >
    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <Predictor />
      <Opposition />
      <NeverMet />
    </div>
  </Section>
);

// Real data #################################################################

const RealData = () => {
  const [shown, setShown] = createSignal("open");
  const nationals = () => NATIONALS.find(n => n.id === shown());
  const rows = createMemo(() => standings(nationals()));
  return (
    <Section
      id="open-nationals"
      eyebrow="Power Ranking in practice"
      title="Open and Women's Nationals"
      sub={
        <>
          We applied the Power Ranking algorithm retrospectively to the Swiss
          match results of {nationals().name}, covering{" "}
          <strong class={KEY}>
            {rows().length} teams and {nationals().games.length} games
          </strong>
          .
        </>
      }
    >
      <PillTabs
        align="start"
        tabs={NATIONALS.map(({ id, label }) => ({ id, label }))}
        activeTab={shown}
        onTabChange={setShown}
      />
      <Card class="mb-4">
        <RatingBars
          rows={rows().map(([rank, team, record, diff, opp]) => ({
            key: team,
            label: `${rank}. ${team}`,
            // "4W 1L", since "4–1" reads as a score.
            sub: `${record.replace("–", "W ")}L`,
            opp,
            diff
          }))}
          legend={[
            "Avg Opponent Rating",
            "Avg Score Differential",
            "Power Rating"
          ]}
          labelsLeft
          caption={`${nationals().name}: Power Rating = Average Opponent Rating + Average Score Differential`}
        />
      </Card>
      <div class="relative overflow-x-auto rounded-2xl border border-gray-200 bg-white">
        <table class="w-full text-left text-sm">
          <caption class="sr-only">
            Power Ranking applied retrospectively to {nationals().name}
          </caption>
          <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600 [&_th]:align-bottom [&_th]:[text-wrap-style:balance]">
            <tr>
              <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
                Rank
              </th>
              <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
                Team
              </th>
              <th
                scope="col"
                class="whitespace-nowrap px-2 py-3 font-semibold sm:px-3"
              >
                W–L
              </th>
              <FormulaColumns head />
              <th
                scope="col"
                class="px-2 py-3 text-right font-semibold sm:px-3"
              >
                Swiss Rank
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <For each={rows()}>
              {([rank, team, record, diff, opp, rating, byWins]) => (
                <tr>
                  <td class="px-2 py-3 font-semibold tabular-nums text-gray-900 sm:px-3">
                    {rank}
                  </td>
                  <th
                    scope="row"
                    class="px-2 py-3 font-semibold text-gray-900 sm:px-3"
                  >
                    {team}
                  </th>
                  <td class="whitespace-nowrap px-2 py-3 tabular-nums text-gray-700 sm:px-3">
                    {record}
                  </td>
                  <FormulaColumns opp={opp} diff={diff} rating={rating} />
                  <td class="px-2 py-3 text-right sm:px-3">
                    <Movement rank={rank} byWins={byWins} />
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <MovementKey swiss />
      <Show when={shown() === "open"}>
        <ul class="mt-4 grid grid-cols-1 gap-3 text-sm text-gray-700 md:grid-cols-3">
          <li>
            <strong class="text-gray-900">Airborne and Learning to Fly:</strong>{" "}
            Both had an identical average score differential of{" "}
            <strong class={DIFF}>+4.20</strong>. However, Airborne ranked higher
            because of the{" "}
            <strong class={OPP}>strength of its opposition</strong>.
          </li>
          <li>
            <strong class="text-gray-900">
              Airbenders One and Flight Club:
            </strong>{" "}
            Despite winning fewer games, Airbenders One ranked higher because
            they faced{" "}
            <strong class={OPP}>considerably stronger opposition</strong>.
          </li>
          <li>
            <strong class="text-gray-900">Jumbish Burn and Flywild:</strong>{" "}
            Despite having different win-loss records, their{" "}
            <strong class={RATING}>Power Ratings were nearly identical</strong>,
            reflecting comparable overall performance after accounting for
            opposition strength.
          </li>
        </ul>
      </Show>
      <p class="mt-3 text-xs text-gray-500">
        These rankings are purely a retrospective illustration of the
        methodology and do not represent revised standings for{" "}
        {nationals().name}.
      </p>
    </Section>
  );
};

// Why #######################################################################

const REASONS = [
  {
    title: "Reducing dependency on initial seeding",
    // Before, in bold, after.
    body: [
      "Teams are evaluated against the ",
      "entire competitive field",
      " rather than within isolated pools. Initial team classification helps structure the fixtures, but does not directly contribute to a team's Power Ranking."
    ]
  },
  {
    title: "Predetermined fixtures and operational predictability",
    body: [
      "The complete preliminary schedule is ",
      "published in advance",
      ", giving teams greater certainty when planning their games, preparation and recovery."
    ]
  },
  {
    title: "Meaningful games for everyone",
    body: [
      "Teams across all competitive levels have the opportunity to compete against ",
      "similarly ranked opposition",
      " and earn their final placements."
    ]
  }
];

const Why = () => (
  <Section
    id="why"
    eyebrow="Why this format?"
    title="Performances at Nationals, rather than pre-tournament assumptions"
  >
    <ul class="grid grid-cols-1 gap-4 md:grid-cols-3">
      <For each={REASONS}>
        {reason => (
          <li>
            <Card class="h-full">
              <h3 class="font-display text-lg font-bold text-gray-900">
                {reason.title}
              </h3>
              <p class="mt-1 text-sm text-gray-700">
                {reason.body[0]}
                <strong class={KEY}>{reason.body[1]}</strong>
                {reason.body[2]}
              </p>
            </Card>
          </li>
        )}
      </For>
    </ul>
  </Section>
);

// Questions #################################################################

// Each answer: its short answer, in bold, then the rest.
const QUESTIONS = [
  {
    q: "Does winning still matter?",
    a: [
      "Yes. Every point matters.",
      " Both winning and losing margins contribute to a team's rating. Wins alone do not determine rankings. The quality of opposition and overall performance are also considered."
    ]
  },
  {
    q: "We beat them. Why are they above us?",
    a: [
      "Head-to-head results are not overriding criteria.",
      " A team may rank above an opponent it has lost to, based on its collective performances."
    ]
  },
  {
    q: "When can we see the ranking?",
    a: [
      "Throughout the Power Ranking Phase, from the game that links every team, directly or through common opponents.",
      " Before that, teams that haven't met can't be compared."
    ]
  },
  {
    q: "Can our ranking change after our last game?",
    a: [
      "Yes, until every Power Ranking Phase game is completed.",
      " Results from other games can influence your ranking as the estimated strength of your opponents changes."
    ]
  },
  {
    q: "Is the opponent-rating-plus-score-differential sum a second calculation?",
    a: [
      "No.",
      " There's one calculation: least squares over every game. A team's least-squares rating always equals that sum, so the tables show it to explain the number."
    ]
  },
  {
    q: "Is a negative rating a penalty?",
    a: [
      "No.",
      " Ratings are centred around zero. A negative rating does not indicate a penalty, it simply represents an estimated strength below the tournament average."
    ]
  },
  {
    q: "Do last year's results or our seed count?",
    a: [
      "No.",
      " Pre-tournament seeds, reputation and previous tournament finishes do not contribute to the ratings. Initial team classification helps structure the fixtures, but does not directly contribute to a team's Power Ranking."
    ]
  },
  {
    q: "Does Power Ranking decide the champion?",
    a: [
      "No.",
      " The Power Ranking Phase determines bracket qualification. Progression and final tournament placements are determined by the outcomes of the placement games, not by Power Ranking."
    ]
  },
  {
    q: "What if two teams have exactly the same Power Rating?",
    a: [
      "It hardly ever happens in practice.",
      " Ratings are compared unrounded: two teams that both show −0.88 are usually a few thousandths apart, and the standings then show the extra digits. An exact tie goes to head-to-head (if all the tied teams have met), win percentage, strength of schedule (average opponent rating), average points scored, then a lot drawn when the pool was made. Whenever a step separates some of the tied teams, the rest start again from head-to-head."
    ]
  }
];

const Questions = () => (
  <Section
    id="questions"
    eyebrow="Questions"
    title="A few things to keep in mind"
  >
    <div class="max-w-3xl">
      <For each={QUESTIONS}>
        {(item, i) => (
          <Accordion id={`power-faq-${i()}`} group="power-faq" title={item.q}>
            <p class="text-gray-700">
              <strong class={KEY}>{item.a[0]}</strong>
              {item.a[1]}
            </p>
          </Accordion>
        )}
      </For>
    </div>
  </Section>
);

const Closing = () => (
  <section class="my-10 rounded-2xl bg-field-indigo-500 px-6 py-10 text-center text-white md:px-10">
    <h2 class="font-display text-2xl font-extrabold [text-wrap:balance] md:text-3xl">
      Final placements earned through direct competition
    </h2>
    <p class="mx-auto mt-2 max-w-xl text-field-indigo-50">
      Once every Power Ranking Phase game is done, the Power Ranking sets the
      brackets. Then teams play for their final placements.
    </p>
    <div class="mt-6 flex justify-center">
      <Button href="/tournaments" variant="secondary">
        See tournaments
        <Icon path={arrowRight} class="h-4 w-4" aria-hidden="true" />
      </Button>
    </div>
    <p class="mt-4 text-sm text-field-indigo-50">
      Want to check the numbers?{" "}
      <A href="/simulations/power-ranking" class="font-semibold underline">
        Run a test tournament
      </A>
    </p>
  </section>
);

const PowerRanking = () => (
  <div class="mx-auto max-w-6xl">
    <Hero />
    <div id="go-deeper" class="scroll-mt-24">
      <Playground />
    </div>
    <HowItWorks />
    <RealData />
    <Why />
    <Questions />
    <Closing />
  </div>
);

export default PowerRanking;
