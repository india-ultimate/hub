import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  arrowDown,
  arrowRight,
  arrowUp,
  calendarDays,
  chartBar,
  scale,
  trophy,
  userGroup
} from "solid-heroicons/solid";
import { createMemo, createSignal, For, Index, Show } from "solid-js";
import { createStore } from "solid-js/store";

import { powerRatings } from "../../powerRating";
import Accordion from "../Accordion";
import PillTabs from "../tabs/PillTabs";
import Button from "../ui/Button";
import Card from "../ui/Card";

const signed = (value, digits = 2) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(digits)}`;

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
  <section class="grid grid-cols-1 items-center gap-8 pb-6 pt-4 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] md:pt-8">
    <div>
      <span class="inline-flex items-center gap-2 rounded-full bg-field-peacock-50 px-3 py-1 text-xs font-bold text-field-peacock-700 md:text-sm">
        New tournament format · debuts at Beach Nationals 2027
      </span>
      <h1 class="mt-4 font-display text-[2.35rem] font-extrabold leading-none text-gray-900 [text-wrap:balance] md:text-[3.4rem] md:leading-[.98]">
        Every point counts.
      </h1>
      <p class="mt-4 max-w-xl text-lg text-gray-700 [text-wrap:pretty]">
        Power Ranking rates every team on who they played and by how much, not
        just whether they won. Then placement brackets decide every final
        position on the field.
      </p>
      <div class="mt-6 flex flex-wrap gap-3">
        <Button as="a" href="#try-it">
          Try it yourself
          <Icon path={arrowDown} class="h-4 w-4" aria-hidden="true" />
        </Button>
        <Button as="a" href="#how-it-works" variant="ghost">
          How it works
        </Button>
      </div>
    </div>
    <Card class="bg-gradient-to-br from-field-indigo-50 to-white p-5 md:p-7">
      <p class="text-sm font-semibold text-gray-600">
        A team's power rating is
      </p>
      <div class="mt-3 grid grid-cols-[1fr_auto_1fr_auto_1fr] items-center gap-2 text-center">
        <Term value="+4.79" label="average opponent rating" tone="peacock" />
        <span class="font-display text-2xl font-bold text-gray-400">+</span>
        <Term value="+1.80" label="average score differential" tone="saffron" />
        <span class="font-display text-2xl font-bold text-gray-400">=</span>
        <Term value="6.59" label="power rating" tone="indigo" />
      </div>
      <p class="mt-4 text-xs text-gray-600">
        Airbenders One at Open Nationals 2026: 3 wins and 2 losses against
        strong opponents. 6th on wins, 4th on power.
      </p>
    </Card>
  </section>
);

const TERM_TONE = {
  peacock: "text-field-peacock-700",
  saffron: "text-field-saffron-700",
  indigo: "text-field-indigo-500"
};

const Term = props => (
  <div class="min-w-0">
    <p
      class={`font-display text-2xl font-extrabold tabular-nums md:text-3xl ${TERM_TONE[props.tone]}`}
    >
      {props.value}
    </p>
    <p class="mt-1 text-[11px] font-medium leading-tight text-gray-600 md:text-xs">
      {props.label}
    </p>
  </div>
);

// Two phases ################################################################

const BRACKETS = [
  {
    seeds: "1–8",
    name: "Championship",
    tone: "bg-field-marigold-50 text-field-marigold-700"
  },
  {
    seeds: "9–16",
    name: "Placement",
    tone: "bg-field-peacock-50 text-field-peacock-700"
  },
  {
    seeds: "17–24",
    name: "Placement",
    tone: "bg-field-green-50 text-field-green-700"
  },
  {
    seeds: "25–31",
    name: "Placement",
    tone: "bg-field-saffron-50 text-field-saffron-700"
  }
];

const Phases = () => (
  <Section
    id="format"
    eyebrow="The format"
    title="Two phases, one clear path"
    sub="The first phase decides which bracket you play in. The second decides where you finish."
  >
    <ol class="grid grid-cols-1 gap-4 md:grid-cols-[1fr_auto_1fr] md:items-stretch">
      <li>
        <Card class="h-full">
          <PhaseHead step="1" icon={chartBar} title="Power Ranking phase" />
          <ul class="mt-4 space-y-2 text-gray-700">
            <Bullet>
              A handful of games each against set opponents (five at Beach
              Nationals)
            </Bullet>
            <Bullet>
              Fixtures published before the tournament, with opponents from
              across the field
            </Bullet>
            <Bullet>Every result feeds one ranking of every team</Bullet>
          </ul>
        </Card>
      </li>
      <li aria-hidden="true" class="hidden items-center md:flex">
        <Icon path={arrowRight} class="h-6 w-6 text-gray-300" />
      </li>
      <li>
        <Card class="h-full">
          <PhaseHead step="2" icon={trophy} title="Placement brackets" />
          <p class="mt-4 text-gray-700">
            Your power rank puts you in a bracket. Up to three games there
            decide your final place, so the champion and every placing are won
            on the field, not on a spreadsheet.
          </p>
          <p class="mt-4 text-xs font-bold uppercase tracking-wider text-gray-500">
            At Beach Nationals 2027, 31 teams
          </p>
          <ul class="mt-2 grid grid-cols-2 gap-2">
            <For each={BRACKETS}>
              {bracket => (
                <li class={`rounded-xl px-3 py-2 ${bracket.tone}`}>
                  <p class="font-display text-lg font-extrabold tabular-nums">
                    {bracket.seeds}
                  </p>
                  <p class="text-xs font-semibold">{bracket.name}</p>
                </li>
              )}
            </For>
          </ul>
        </Card>
      </li>
    </ol>
  </Section>
);

const PhaseHead = props => (
  <div class="flex items-center gap-3">
    <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-field-indigo-500 text-white">
      <Icon path={props.icon} class="h-5 w-5" aria-hidden="true" />
    </span>
    <div>
      <p class="text-xs font-bold uppercase tracking-wider text-gray-500">
        Phase {props.step}
      </p>
      <h3 class="font-display text-lg font-bold text-gray-900">
        {props.title}
      </h3>
    </div>
  </div>
);

const Bullet = props => (
  <li class="flex gap-2">
    <span
      aria-hidden="true"
      class="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-field-saffron-500"
    />
    <span>{props.children}</span>
  </li>
);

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
    label: "Schedule matters",
    note: "Tides won once, Comets twice, yet Tides rank higher: their games came against the two best teams.",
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
    label: "Every point counts",
    note: "Sharks beat Owls and are unbeaten, but scraped every win. Owls' big margins put them first: head-to-head is not a tiebreaker.",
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
    note: "Fill in scores one by one and watch every rating move with each result.",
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
    if (!played) return "No games played yet: every team sits at zero.";
    const leader = rows[0];
    const climber = rows.find(row => row.byWins > row.rank);
    return `${leader.team} lead with a rating of ${signed(leader.rating)} after ${played} of ${FIXTURES.length} games.${
      climber
        ? ` ${climber.team} rank ${climber.rank}, though wins alone would put them ${climber.byWins}.`
        : ""
    }`;
  };

  return (
    <Section
      id="try-it"
      eyebrow="Try it"
      title="Change a score, watch the ranking move"
      sub="Six teams, three games each, fixtures set in advance. Edit any score: every rating is recalculated from all the games together."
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
          ? "Your own scores now: the table and the line under it show what they add up to."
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
        <div>
          <div class="overflow-x-auto rounded-2xl border border-gray-200 bg-white">
            <table class="w-full text-left text-sm">
              <caption class="sr-only">Live power ranking</caption>
              <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
                <tr>
                  <th scope="col" class="px-3 py-3 font-semibold">
                    #
                  </th>
                  <th scope="col" class="px-3 py-3 font-semibold">
                    Team
                  </th>
                  <th scope="col" class="px-3 py-3 font-semibold">
                    W–L
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    <abbr title="Average score differential">Avg ±</abbr>
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    <abbr title="Average opponent rating">Opp</abbr>
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    Rating
                  </th>
                  <th scope="col" class="px-3 py-3 text-right font-semibold">
                    By wins
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                <For each={table().rows}>
                  {row => (
                    <tr class="bg-white">
                      <td class="px-3 py-3 font-display font-bold text-gray-900">
                        {row.rank}
                      </td>
                      <th
                        scope="row"
                        class="px-3 py-3 font-semibold text-gray-900"
                      >
                        {row.team}
                      </th>
                      <td class="px-3 py-3 tabular-nums text-gray-700">
                        {row.wins}–{row.losses}
                      </td>
                      <td class="px-3 py-3 text-right tabular-nums text-field-saffron-700">
                        {signed(row.avgDiff)}
                      </td>
                      <td class="px-3 py-3 text-right tabular-nums text-field-peacock-700">
                        {signed(row.oppRating)}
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
    class="h-11 w-14 rounded-lg border border-gray-300 bg-gray-50 text-center font-display text-lg font-bold tabular-nums text-gray-900 [appearance:textfield] focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20 [&::-webkit-inner-spin-button]:appearance-none"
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
    if (gap === 0) return `Team ${x} and Team ${y}: too close to call`;
    const [win, lose] = gap > 0 ? [x, y] : [y, x];
    const by = Math.abs(gap);
    return `Team ${win} should beat Team ${lose} by ${by} ${by === 1 ? "point" : "points"}`;
  };
  return (
    <Card>
      <h3 class="font-display text-lg font-bold text-gray-900">
        A rating gap is a predicted margin
      </h3>
      <p class="mt-1 text-sm text-gray-600">
        Ratings are centred on zero. Below zero just means below this field's
        average, not a penalty.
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
        class="mt-4 space-y-1 text-sm font-semibold text-gray-900"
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
    if (gap === 0) return "Equal performances once the opponents are counted.";
    return `Team ${gap > 0 ? "B" : "A"} played better, by ${Math.abs(gap)} ${
      Math.abs(gap) === 1 ? "point" : "points"
    } of rating.`;
  };
  const Side = props => (
    <div
      class={clsx(
        "rounded-xl border p-4 transition-colors",
        props.best
          ? "border-field-green-500 bg-field-green-50"
          : "border-gray-200"
      )}
    >
      <p class="font-display font-bold text-gray-900">Team {props.name}</p>
      <div class="mt-3 space-y-3">
        <Slider
          label="Won by"
          min={1}
          max={13}
          value={props.side.margin}
          onInput={v => props.set("margin", v)}
        />
        <Slider
          label="Against a team rated"
          min={-8}
          max={8}
          value={props.side.opp}
          format={v => signed(v, 0)}
          onInput={v => props.set("opp", v)}
        />
      </div>
      <p class="mt-3 text-sm text-gray-700">Implied rating</p>
      <p class="font-display text-lg font-extrabold tabular-nums text-gray-900">
        {signed(props.side.opp, 0)} + {props.side.margin} ={" "}
        {signed(implied(props.side), 0)}
      </p>
    </div>
  );
  return (
    <Card>
      <h3 class="font-display text-lg font-bold text-gray-900">
        Who you beat matters as much as the margin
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
    <span class="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-field-indigo-500 font-display text-lg font-bold text-white">
      {props.children}
    </span>
  );
  return (
    <Card>
      <h3 class="font-display text-lg font-bold text-gray-900">
        Teams that never met still compare
      </h3>
      <div
        class="mt-5 flex items-center justify-between gap-1"
        aria-hidden="true"
      >
        <Node>A</Node>
        <span class="flex-1 border-t-2 border-gray-300 text-center text-xs font-bold text-gray-700">
          <span class="relative -top-3 bg-white px-1">by {ab()}</span>
        </span>
        <Node>B</Node>
        <span class="flex-1 border-t-2 border-gray-300 text-center text-xs font-bold text-gray-700">
          <span class="relative -top-3 bg-white px-1">by {bc()}</span>
        </span>
        <Node>C</Node>
      </div>
      <div
        class="mx-6 mt-1 border-x-2 border-b-2 border-dashed border-field-saffron-500 pb-1 pt-3 text-center text-xs font-bold text-field-saffron-700"
        aria-hidden="true"
      >
        A vs C, never played: about {gap()}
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
        A is rated {gap()} {gap() === 1 ? "point" : "points"} above C, without
        them ever meeting.
      </p>
    </Card>
  );
};

const HowItWorks = () => (
  <Section
    id="how-it-works"
    eyebrow="How it works"
    title="One number that explains every result"
    sub="Each team gets a rating so that, across all games, the gap between two ratings matches the score difference as closely as possible: a least-squares fit, very similar to the system Windmill uses. It works out to your opponents' average rating plus your average margin, fitted across all games at once."
  >
    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <Predictor />
      <Opposition />
      <NeverMet />
    </div>
  </Section>
);

// Real data #################################################################

// Open Nationals 2026 results, re-ranked by power rating, as published in
// the Beach Nationals format note. A retrospective illustration only.
const OPEN_NATIONALS = [
  [1, "Jumbish Burn", "4-1", 6.4, 2.42, 8.82, 3],
  [2, "Flywild", "5-0", 5.8, 2.95, 8.75, 1],
  [3, "Airborne", "4-1", 4.2, 3.53, 7.73, 2],
  [4, "Airbenders One", "3-2", 1.8, 4.79, 6.59, 6],
  [5, "Air Traffic Control", "3-2", 0.8, 3.17, 3.97, 8],
  [6, "Blitzkrieg", "4-1", 1.2, 2.62, 3.82, 4],
  [7, "Stray Dogs in Sweaters", "2-2", 1.5, 2.21, 3.71, 14],
  [8, "Learning to Fly", "3-2", 4.2, -0.9, 3.3, 12],
  [12, "Flight Club", "4-1", 3.6, -1.91, 1.69, 5]
];

const RealData = () => (
  <Section
    id="open-nationals"
    eyebrow="In practice"
    title="Open Nationals, re-ranked"
    sub="We ran Power Ranking over the 65 games of Open Nationals 2026 (27 teams). Teams that faced tougher opponents rise, and big wins over weaker teams count for less."
  >
    <div class="overflow-x-auto rounded-2xl border border-gray-200 bg-white">
      <table class="w-full text-left text-sm">
        <caption class="sr-only">
          Open Nationals 2026 re-ranked by power rating
        </caption>
        <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
          <tr>
            <th scope="col" class="px-3 py-3 font-semibold">
              #
            </th>
            <th scope="col" class="px-3 py-3 font-semibold">
              Team
            </th>
            <th scope="col" class="px-3 py-3 font-semibold">
              W–L
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              Avg ±
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              Opp
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              Rating
            </th>
            <th scope="col" class="px-3 py-3 text-right font-semibold">
              Rank on wins
            </th>
          </tr>
        </thead>
        <tbody class="divide-y divide-gray-100">
          <For each={OPEN_NATIONALS}>
            {([rank, team, record, diff, opp, rating, byWins]) => (
              <tr classList={{ "border-t-4 border-gray-100": rank === 12 }}>
                <td class="px-3 py-3 font-display font-bold text-gray-900">
                  {rank}
                </td>
                <th scope="row" class="px-3 py-3 font-semibold text-gray-900">
                  {team}
                </th>
                <td class="px-3 py-3 tabular-nums text-gray-700">
                  {record.replace("-", "–")}
                </td>
                <td class="px-3 py-3 text-right tabular-nums text-field-saffron-700">
                  {signed(diff)}
                </td>
                <td class="px-3 py-3 text-right tabular-nums text-field-peacock-700">
                  {signed(opp)}
                </td>
                <td class="px-3 py-3 text-right font-bold tabular-nums text-gray-900">
                  {rating.toFixed(2)}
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
        <strong class="text-gray-900">Same margin, different rank.</strong>{" "}
        Airborne and Learning to Fly both averaged +4.20; Airborne's opponents
        were far stronger.
      </li>
      <li>
        <strong class="text-gray-900">Fewer wins, higher rank.</strong>{" "}
        Airbenders One (3–2) sit eight places above Flight Club (4–1) after
        facing a much harder schedule.
      </li>
      <li>
        <strong class="text-gray-900">Records can mislead.</strong> Jumbish Burn
        (4–1) and Flywild (5–0) are separated by 0.07 once opposition is
        counted.
      </li>
    </ul>
    <p class="mt-3 text-xs text-gray-500">
      A retrospective illustration of the method, not revised standings for Open
      Nationals.
    </p>
  </Section>
);

// Why #######################################################################

const REASONS = [
  {
    icon: scale,
    title: "Less riding on seeding",
    body: "Pools live or die by how accurately teams were seeded. Here everyone is measured against the whole field, and seeds only shape the fixtures."
  },
  {
    icon: calendarDays,
    title: "A schedule you can plan around",
    body: "No fixture depends on an earlier result. The whole first phase is published in advance: games, fields and rest."
  },
  {
    icon: userGroup,
    title: "Meaningful games for everyone",
    body: "Every point moves your rating, and every bracket pits you against similarly ranked teams with a placing to play for."
  }
];

const Why = () => (
  <Section
    id="why"
    eyebrow="Why this format"
    title="Built for how our tournaments really run"
  >
    <ul class="grid grid-cols-1 gap-4 md:grid-cols-3">
      <For each={REASONS}>
        {reason => (
          <li>
            <Card class="h-full">
              <span class="flex h-10 w-10 items-center justify-center rounded-xl bg-field-saffron-50 text-field-saffron-700">
                <Icon path={reason.icon} class="h-5 w-5" aria-hidden="true" />
              </span>
              <h3 class="mt-3 font-display text-lg font-bold text-gray-900">
                {reason.title}
              </h3>
              <p class="mt-1 text-gray-700">{reason.body}</p>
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
    a: "Yes. A win is usually a positive margin, and margins drive the rating. But a narrow win over a weak team can be worth less than a close loss to a strong one."
  },
  {
    q: "We beat them. Why are they above us?",
    a: "Head-to-head is not an overriding criterion. The rating looks at all of each team's games together, so a team can rank above an opponent it lost to if its other results were stronger."
  },
  {
    q: "Why isn't the ranking shown during the first phase?",
    a: "Your rating depends on your opponents' ratings, and every game moves them, even games you're not in. A table part way through would mislead, so the power ranking is published once the last Power Ranking game is in."
  },
  {
    q: "Is a negative rating a penalty?",
    a: "No. Ratings are centred on zero, so negative only means below this field's average."
  },
  {
    q: "Do last year's results or our seed count?",
    a: "No. Seeds only help spread opponents across the field when fixtures are made, and break an exact tie as the very last resort. Ratings come from the scores at this tournament alone."
  },
  {
    q: "Does Power Ranking decide the champion?",
    a: "No. It decides which bracket you play in. The bracket games decide every final placing, including the title."
  },
  {
    q: "What if two teams have exactly the same rating?",
    a: "It is rare with real scores. If it happens, more wins goes first, then goal difference, then goals scored, then seed."
  }
];

const Questions = () => (
  <Section id="questions" eyebrow="Good to know" title="Questions teams ask">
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
  <section class="my-10 rounded-3xl bg-field-indigo-500 px-6 py-10 text-center text-white md:px-10">
    <h2 class="font-display text-2xl font-extrabold [text-wrap:balance] md:text-3xl">
      Let the games decide.
    </h2>
    <p class="mx-auto mt-2 max-w-xl text-field-indigo-50">
      The power ranking appears on each tournament's standings page once the
      last Power Ranking game is in.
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
    <Phases />
    <Playground />
    <HowItWorks />
    <RealData />
    <Why />
    <Questions />
    <Closing />
  </div>
);

export default PowerRanking;
