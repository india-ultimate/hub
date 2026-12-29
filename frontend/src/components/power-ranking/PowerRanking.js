import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowDown, arrowRight, arrowUp } from "solid-heroicons/solid";
import { createMemo, createSignal, For, Index, Show } from "solid-js";
import { createStore } from "solid-js/store";

import { powerRatings, signed } from "../../powerRating";
import Accordion from "../Accordion";
import PillTabs from "../tabs/PillTabs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import FormatTour from "./FormatTour";
import RatingBars from "./RatingBars";
import { TOUR_STEPS } from "./tour.mjs";
import { useTourStep } from "./tourStep.mjs";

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
  <section class="grid grid-cols-1 items-center gap-8 pb-6 pt-4 md:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] md:items-start md:gap-12 md:pt-8">
    <div>
      <span class="inline-flex items-center gap-2 whitespace-nowrap rounded-full bg-field-peacock-50 px-3 py-1 text-xs font-bold text-field-peacock-700 md:text-sm">
        Power Ranking and Brackets format
        <span class="hidden sm:inline" aria-hidden="true">
          ·
        </span>
        <span class="hidden sm:inline">Beach Nationals 2027</span>
      </span>
      <h1 class="mt-4 font-display text-[2.35rem] font-extrabold leading-none text-gray-900 [text-wrap:balance] md:text-[3.4rem] md:leading-[.98]">
        Every point matters.
      </h1>
      <p class="mt-4 max-w-xl text-lg text-gray-700 [text-wrap:pretty]">
        The format is designed to reduce dependency on initial seeding, account
        for the strength of opposition, and consider actual match scores rather
        than just win-loss records.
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
    note: "Tides won once and Comets twice, yet Tides rank higher: they faced considerably stronger opposition.",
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
    note: "Sharks are unbeaten and beat Owls, but only by a point or two each time. Owls still rank first, because head-to-head results are not overriding criteria.",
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
    note: "Fill in scores one at a time. Each time, the algorithm recalculates the ratings using all completed games.",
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
    return {
      played: games.length,
      rows: [...TEAMS]
        .sort(
          (a, b) => rows[b].rating - rows[a].rating || byWins[a] - byWins[b]
        )
        .map((team, i) => ({
          team,
          rank: i + 1,
          byWins: byWins[team],
          ...rows[team]
        }))
    };
  });

  const summary = () => {
    const { played, rows } = table();
    if (!played) return "No games played yet, so every Power Rating is zero.";
    const leader = rows[0];
    const climber = rows.find(row => row.byWins > row.rank);
    return `${leader.team} lead with a Power Rating of ${signed(leader.rating)} after ${played} of ${FIXTURES.length} games.${
      climber
        ? ` ${climber.team} rank ${climber.rank}, though their W–L Rank is ${climber.byWins}.`
        : ""
    }`;
  };

  return (
    <Section
      id="try-it"
      eyebrow="Try it yourself"
      title="Edit a score and every Power Rating recalculates"
      sub="Six teams, three games each against predetermined opponents. Ratings are calculated simultaneously from all completed games, so one score can move every team."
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
      <p class="-mt-2 mb-5 max-w-2xl text-sm text-gray-700">
        {edited()
          ? "These are your scores now. The table shows where they leave each team."
          : PRESETS[preset()].note}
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
              <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600 [&_th]:align-bottom [&_th]:[text-wrap:balance]">
                <tr>
                  <th scope="col" class="px-3 py-3 font-semibold">
                    Rank
                  </th>
                  <th scope="col" class="px-3 py-3 font-semibold">
                    Team
                  </th>
                  <th
                    scope="col"
                    class="whitespace-nowrap px-3 py-3 font-semibold"
                  >
                    W–L
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    <span class="mr-1.5 inline-block h-2 w-3 rounded-sm bg-field-peacock-500 align-middle" />
                    Avg Opponent Rating
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    <span class="mr-1.5 inline-block h-2 w-3 rounded-sm bg-field-saffron-500 align-middle" />
                    Avg Score Differential
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    Power Rating
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    W–L Rank
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                <For each={table().rows}>
                  {row => (
                    <tr class="bg-white">
                      <td class="px-3 py-3 font-semibold tabular-nums text-gray-900">
                        {row.rank}
                      </td>
                      <th
                        scope="row"
                        class="px-3 py-3 font-semibold text-gray-900"
                      >
                        {row.team}
                      </th>
                      <td class="whitespace-nowrap px-3 py-3 tabular-nums text-gray-700">
                        {row.wins}–{row.losses}
                      </td>
                      <td class="px-3 py-3 text-right tabular-nums text-gray-700">
                        {signed(row.oppRating)}
                      </td>
                      <td class="px-3 py-3 text-right tabular-nums text-gray-700">
                        {signed(row.avgDiff)}
                      </td>
                      <td class="px-3 py-3 text-right font-bold tabular-nums text-gray-900">
                        {signed(row.rating)}
                      </td>
                      <td class="px-3 py-3 text-right">
                        <Movement rank={row.rank} byWins={row.byWins} />
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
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
    class="h-11 w-14 rounded-xl border border-gray-300 bg-gray-50 text-center font-display text-lg font-bold tabular-nums text-gray-900 [appearance:textfield] focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20 [&::-webkit-inner-spin-button]:appearance-none"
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
          <span class="sr-only">{change() > 0 ? "up" : "down"}</span>
          {Math.abs(change())}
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
      <span class="font-display font-bold tabular-nums text-gray-900">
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
      class="mt-2 h-11 w-full cursor-pointer accent-field-indigo-500"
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
    if (gap === 0)
      return `Team ${x} and Team ${y}: expected score differential 0`;
    const [win, lose] = gap > 0 ? [x, y] : [y, x];
    const by = Math.abs(gap);
    return `Team ${win} would be expected to beat Team ${lose} by ${by} ${by === 1 ? "point" : "points"}`;
  };
  return (
    <Card>
      <h3 class="font-display text-lg font-bold text-gray-900">
        The difference between two ratings is the expected score differential
      </h3>
      <p class="mt-1 text-sm text-gray-600">
        Ratings are centred around zero. A negative rating does not indicate a
        penalty.
      </p>
      <div class="mt-4 space-y-3">
        <For each={["A", "B", "C"]}>
          {team => (
            <Slider
              label={`Team ${team}`}
              min={-10}
              max={10}
              value={ratings[team]}
              format={v => signed(v, 0)}
              onInput={v => setRatings(team, v)}
            />
          )}
        </For>
      </div>
      <ul
        role="status"
        aria-atomic="true"
        class="mt-4 space-y-1 text-sm font-semibold text-gray-900 [text-wrap:pretty]"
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
    if (gap === 0)
      return "Both teams performed equally well relative to their opposition.";
    return `Team ${gap > 0 ? "B" : "A"} has delivered a stronger performance relative to its opposition.`;
  };
  const Side = props => (
    <div
      class={clsx(
        "rounded-lg border p-4 transition-colors",
        props.best
          ? "border-field-green-500 bg-field-green-50"
          : "border-gray-200"
      )}
    >
      <p class="font-display font-bold text-gray-900">Team {props.name}</p>
      <div class="mt-3 space-y-3">
        <Slider
          label="Wins by"
          min={1}
          max={13}
          value={props.side.margin}
          onInput={v => props.set("margin", v)}
        />
        <Slider
          label="Against an opponent rated"
          min={-8}
          max={8}
          value={props.side.opp}
          format={v => signed(v, 0)}
          onInput={v => props.set("opp", v)}
        />
      </div>
      <p class="mt-3 text-sm text-gray-700">Implied Rating</p>
      <p class="font-display text-lg font-extrabold tabular-nums text-gray-900">
        {signed(props.side.opp, 0)} + {props.side.margin} ={" "}
        {signed(implied(props.side), 0)}
      </p>
    </div>
  );
  return (
    <Card>
      <h3 class="font-display text-lg font-bold text-gray-900">
        Example 1: Accounting for opponent strength
      </h3>
      <div class="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Side name="A" side={a} set={setA} best={implied(a) > implied(b)} />
        <Side name="B" side={b} set={setB} best={implied(b) > implied(a)} />
      </div>
      <p
        role="status"
        aria-atomic="true"
        class="mt-4 text-sm font-semibold text-gray-900"
      >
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
    <span
      class={clsx(
        "flex h-12 w-12 shrink-0 items-center justify-center rounded-full font-display text-lg font-bold",
        // Team A is the yellow disc, as in the tour.
        props.a
          ? "bg-field-marigold-500 text-gray-900"
          : "bg-field-indigo-500 text-white"
      )}
    >
      {props.children}
    </span>
  );
  return (
    <Card>
      <h3 class="font-display text-lg font-bold text-gray-900">
        Example 3: Comparing teams that haven't played each other
      </h3>
      <div
        class="mt-5 flex items-center justify-between gap-1"
        aria-hidden="true"
      >
        <Node a>A</Node>
        <span class="flex-1 border-t-2 border-gray-300 text-center text-xs font-bold text-gray-700">
          <span class="relative -top-3 bg-white px-1">by {ab()}</span>
        </span>
        <Node>B</Node>
        <span class="flex-1 border-t-2 border-gray-300 text-center text-xs font-bold text-gray-700">
          <span class="relative -top-3 bg-white px-1">by {bc()}</span>
        </span>
        <Node>C</Node>
      </div>
      {/* The tour's gap bracket. The label sits under it, not on it, so it
      needs no pill and can wrap on a narrow phone. */}
      <div class="mt-1" aria-hidden="true">
        <div class="mx-6 h-3 border-x-[1.5px] border-b-[1.5px] border-gray-400" />
        <p class="mt-1.5 text-center text-xs font-bold text-gray-900 [text-wrap:balance]">
          A and C have not played
        </p>
      </div>
      <div class="mt-4 space-y-3">
        <Slider
          label="A beats B by"
          min={0}
          max={12}
          value={ab()}
          onInput={setAb}
        />
        <Slider
          label="B beats C by"
          min={0}
          max={12}
          value={bc()}
          onInput={setBc}
        />
      </div>
      <p
        role="status"
        aria-atomic="true"
        class="mt-4 text-sm font-semibold text-gray-900"
      >
        These results suggest a {gap()}-point difference in strength between
        Team A and Team C.
      </p>
    </Card>
  );
};

const HowItWorks = () => (
  <Section
    id="how-it-works"
    eyebrow="How does Power Ranking work?"
    title="Understanding the mathematics"
    sub="Every team is assigned a numerical rating representing its relative strength. The algorithm uses least-squares regression to find the set of team ratings that best explains the collective results of the tournament. It is very similar to the Power Ranking system used at Windmill."
  >
    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <Predictor />
      <Opposition />
      <NeverMet />
    </div>
  </Section>
);

// Real data #################################################################

// Open Nationals 2026 results with Power Ranking applied retrospectively, as
// published in the Beach Nationals format doc. An illustration only.
const OPEN_NATIONALS = [
  [1, "Jumbish Burn", "4–1", 6.4, 2.42, 8.82, 3],
  [2, "Flywild", "5–0", 5.8, 2.95, 8.75, 1],
  [3, "Airborne", "4–1", 4.2, 3.53, 7.73, 2],
  [4, "Airbenders One", "3–2", 1.8, 4.79, 6.59, 6],
  [5, "Air Traffic Control", "3–2", 0.8, 3.17, 3.97, 8],
  [6, "Blitzkrieg", "4–1", 1.2, 2.62, 3.82, 4],
  [7, "Stray Dogs in Sweaters", "2–2", 1.5, 2.21, 3.71, 14],
  [8, "Learning to Fly", "3–2", 4.2, -0.9, 3.3, 12],
  [12, "Flight Club", "4–1", 3.6, -1.91, 1.69, 5]
];

const RealData = () => (
  <Section
    id="open-nationals"
    eyebrow="Power Ranking in practice"
    title="Open Nationals"
    sub="We applied the Power Ranking algorithm retrospectively to the match results of Open Nationals, covering 27 teams and 65 games."
  >
    <Card class="mb-4">
      <RatingBars
        rows={OPEN_NATIONALS.map(([rank, team, record, diff, opp]) => ({
          key: team,
          label: `${rank}. ${team} · ${record}`,
          opp,
          diff
        }))}
        legend={[
          "Avg Opponent Rating",
          "Avg Score Differential",
          "Power Rating"
        ]}
        labelsLeft
        caption="Power Rating = Average Opponent Rating + Average Score Differential, Open Nationals"
      />
    </Card>
    <div class="relative overflow-x-auto rounded-2xl border border-gray-200 bg-white">
      <table class="w-full text-left text-sm">
        <caption class="sr-only">
          Power Ranking applied retrospectively to Open Nationals
        </caption>
        <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600 [&_th]:align-bottom [&_th]:[text-wrap:balance]">
          <tr>
            <th scope="col" class="px-3 py-3 font-semibold">
              Rank
            </th>
            <th scope="col" class="px-3 py-3 font-semibold">
              Team
            </th>
            <th scope="col" class="whitespace-nowrap px-3 py-3 font-semibold">
              W–L
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              <span class="mr-1.5 inline-block h-2 w-3 rounded-sm bg-field-peacock-500 align-middle" />
              Avg Opponent Rating
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              <span class="mr-1.5 inline-block h-2 w-3 rounded-sm bg-field-saffron-500 align-middle" />
              Avg Score Differential
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              Power Rating
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              W–L Rank
            </th>
          </tr>
        </thead>
        <tbody class="divide-y divide-gray-100">
          <For each={OPEN_NATIONALS}>
            {([rank, team, record, diff, opp, rating, byWins]) => (
              <tr classList={{ "border-t-4 border-gray-100": rank === 12 }}>
                <td class="px-3 py-3 font-semibold tabular-nums text-gray-900">
                  {rank}
                </td>
                <th scope="row" class="px-3 py-3 font-semibold text-gray-900">
                  {team}
                </th>
                <td class="whitespace-nowrap px-3 py-3 tabular-nums text-gray-700">
                  {record}
                </td>
                <td class="px-3 py-3 text-right tabular-nums text-gray-700">
                  {signed(opp)}
                </td>
                <td class="px-3 py-3 text-right tabular-nums text-gray-700">
                  {signed(diff)}
                </td>
                <td class="px-3 py-3 text-right font-bold tabular-nums text-gray-900">
                  {signed(rating)}
                </td>
                <td class="px-3 py-3 text-right">
                  <Movement rank={rank} byWins={byWins} />
                </td>
              </tr>
            )}
          </For>
        </tbody>
      </table>
    </div>
    <ul class="mt-4 grid grid-cols-1 gap-3 text-sm text-gray-700 md:grid-cols-3">
      <li>
        <strong class="text-gray-900">Airborne and Learning to Fly</strong> both
        had an identical average score differential of +4.20. However, Airborne
        ranked higher because of the strength of its opposition.
      </li>
      <li>
        <strong class="text-gray-900">Airbenders One and Flight Club:</strong>{" "}
        Despite winning fewer games, Airbenders One ranked higher because they
        faced considerably stronger opposition.
      </li>
      <li>
        <strong class="text-gray-900">Jumbish Burn and Flywild:</strong> Despite
        having different win-loss records, their Power Ratings were nearly
        identical, reflecting comparable overall performance after accounting
        for opposition strength.
      </li>
    </ul>
    <p class="mt-3 text-xs text-gray-500">
      These rankings are purely a retrospective illustration of the methodology
      and do not represent revised standings for Open Nationals.
    </p>
  </Section>
);

// Why #######################################################################

const REASONS = [
  {
    title: "Reducing dependency on initial seeding",
    body: "Teams are evaluated against the entire competitive field rather than within isolated pools. Initial team classification helps structure the fixtures, but does not directly contribute to a team's Power Ranking."
  },
  {
    title: "Predetermined fixtures and operational predictability",
    body: "The complete preliminary schedule is published in advance, giving teams greater certainty when planning their games, preparation and recovery."
  },
  {
    title: "Meaningful games for everyone",
    body: "Teams across all competitive levels have the opportunity to compete against similarly ranked opposition and earn their final placements."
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
              <p class="mt-1 text-sm text-gray-700">{reason.body}</p>
            </Card>
          </li>
        )}
      </For>
    </ul>
  </Section>
);

// Questions #################################################################

const QUESTIONS = [
  {
    q: "Does winning still matter?",
    a: "Yes. Every point matters: both winning and losing margins contribute to a team's rating. But wins alone do not determine rankings: the quality of opposition and overall performance are also considered."
  },
  {
    q: "We beat them. Why are they above us?",
    a: "Head-to-head results are not overriding criteria. A team may rank above an opponent it has lost to, based on its collective performances."
  },
  {
    q: "Why isn't the ranking shown during the Power Ranking Phase?",
    a: "Results from other games can influence your ranking as the estimated strength of your opponents changes, so rankings are provisional until all preliminary games are completed. The Power Ranking is published once all Power Ranking Phase games are completed."
  },
  {
    q: "Is a negative rating a penalty?",
    a: "No. Ratings are centred around zero. A negative rating does not indicate a penalty, it simply represents an estimated strength below the tournament average."
  },
  {
    q: "Do last year's results or our seed count?",
    a: "No. Pre-tournament seeds, reputation and previous tournament finishes do not contribute to the ratings. Initial team classification helps structure the fixtures, but does not directly contribute to a team's Power Ranking."
  },
  {
    q: "Does Power Ranking decide the champion?",
    a: "No. The Power Ranking Phase determines bracket qualification. Progression and final tournament placements are determined by the outcomes of the placement games, not by Power Ranking."
  },
  {
    q: "What if two teams have exactly the same Power Rating?",
    a: "It hardly ever happens with real scores. Exact ties on Power Rating go to wins, then total score differential, then points scored, then seed. Seeding is random."
  }
];

const Questions = () => (
  <Section
    id="questions"
    eyebrow="Good to know"
    title="A few things to keep in mind"
  >
    <div class="max-w-3xl">
      <For each={QUESTIONS}>
        {(item, i) => (
          <Accordion id={`power-faq-${i()}`} group="power-faq" title={item.q}>
            <p class="text-gray-700">{item.a}</p>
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
      The Power Ranking appears on each tournament's standings page once all
      Power Ranking Phase games are completed.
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
