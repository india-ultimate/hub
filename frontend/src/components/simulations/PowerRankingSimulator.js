import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { createMemo, createSignal, For, Index, Show } from "solid-js";

import { ordinal } from "../../dates";
import {
  formatFixtures,
  linkedGroups,
  parseFixtures,
  powerRankingPending,
  roundHalfUp,
  suggestFixtures
} from "../../powerRating";
import {
  fetchMatchesBySlug,
  fetchPoolsBySlug,
  fetchTournaments
} from "../../queries";
import FormulaColumns from "../power-ranking/FormulaColumns";
import { oppPart, ratingDecimals } from "../power-ranking/formulaColumns.mjs";
import PillTabs from "../tabs/PillTabs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import {
  BEACH_2027_FIXTURES,
  fixturesProblem,
  parseGames,
  rankPowerPool,
  simulateTournament,
  toCsv
} from "./powerFormat.mjs";

const numbered = count =>
  Array.from({ length: count }, (_, i) => `Team ${i + 1}`).join("\n");

const download = (name, rows) => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([toCsv(rows)], { type: "text/csv" })
  );
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
};

const tableRows = (rows, nameOf) => [
  [
    "Rank",
    "Team",
    "W",
    "L",
    "Avg Opponent Rating",
    "Avg Score Differential",
    "Power Rating"
  ],
  ...rows.map(r => [
    r.rank,
    nameOf(r.team),
    r.wins,
    r.losses,
    fixed(oppPart(r.oppRating, r.avgDiff, r.rating)),
    fixed(r.avgDiff),
    fixed(r.rating)
  ])
];

// Two decimals, with no "-0.00" for a value that rounds to zero.
const fixed = value => (roundHalfUp(value) + 0).toFixed(2);

// A labelled box whose help text is read out with it.
const Field = props => (
  <div>
    <label for={props.for} class="text-sm font-semibold text-gray-900">
      {props.label}
    </label>
    {props.children}
    <Show when={props.help}>
      <span
        id={`${props.for}-help`}
        class="mt-1 block text-xs text-gray-600 [text-wrap:pretty]"
      >
        {props.help}
      </span>
    </Show>
  </div>
);

const textArea =
  "mt-1 block w-full rounded-xl border border-gray-300 bg-white px-3 py-2 font-mono text-sm text-gray-900 focus:border-field-indigo-500 focus:outline-none focus:ring-2 focus:ring-field-indigo-500/30";

const RankingTable = props => (
  <div class="relative overflow-x-auto rounded-2xl border border-gray-200 bg-white">
    <table class="w-full text-left text-sm">
      <caption class="sr-only">{props.caption}</caption>
      <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600 [&_th]:align-bottom [&_th]:[text-wrap-style:balance]">
        <tr>
          <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
            Rank
          </th>
          <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
            Team
          </th>
          <Show when={props.strength}>
            <th scope="col" class="px-2 py-3 text-right font-semibold sm:px-3">
              <abbr title="The order you listed them, 1 = strongest">
                Strength
              </abbr>
            </th>
          </Show>
          <th
            scope="col"
            class="whitespace-nowrap px-2 py-3 font-semibold sm:px-3"
          >
            <abbr title="Wins–losses, then draws if any">W–L</abbr>
          </th>
          <FormulaColumns head />
        </tr>
      </thead>
      <tbody class="divide-y divide-gray-100">
        <For each={props.rows}>
          {(row, i) => (
            <tr>
              <td class="px-2 py-3 font-semibold tabular-nums sm:px-3">
                {row.rank}
              </td>
              <td class="px-2 py-3 font-semibold text-gray-900 sm:px-3">
                {props.nameOf(row.team)}
              </td>
              <Show when={props.strength}>
                <td class="px-2 py-3 text-right tabular-nums text-gray-600 sm:px-3">
                  {row.team + 1}
                </td>
              </Show>
              <td class="px-2 py-3 tabular-nums sm:px-3">
                {row.wins}–{row.losses}
                {row.played > row.wins + row.losses
                  ? `–${row.played - row.wins - row.losses}`
                  : ""}
              </td>
              <FormulaColumns
                opp={row.oppRating}
                diff={row.avgDiff}
                rating={row.rating}
                exact={row.rating}
                digits={
                  ratingDecimals(
                    props.rows.map(r => (r.played ? r.rating : undefined))
                  )[i()]
                }
              />
            </tr>
          )}
        </For>
      </tbody>
    </table>
  </div>
);

const Stat = props => (
  <div class="rounded-2xl border border-gray-200 bg-white px-4 py-3">
    <p class="text-xs font-semibold uppercase tracking-wider text-gray-600">
      {props.label}
    </p>
    <p class="mt-1 font-display text-2xl font-extrabold tabular-nums text-gray-900">
      {props.value}
    </p>
  </div>
);

// Test run ##################################################################

const TestRun = () => {
  const [teamsText, setTeamsText] = createSignal(numbered(31));
  const [fixturesText, setFixturesText] = createSignal(
    formatFixtures(BEACH_2027_FIXTURES)
  );
  const [gamesPerTeam, setGamesPerTeam] = createSignal(5);
  const [seed, setSeed] = createSignal(1);
  const [overrides, setOverrides] = createSignal({});

  const teams = createMemo(() =>
    teamsText()
      .split("\n")
      .map(name => name.trim())
      .filter(Boolean)
  );
  const parsed = createMemo(() => parseFixtures(fixturesText()));
  const problem = createMemo(() => {
    if (teams().length < 2) return "List at least two teams.";
    if (new Set(teams()).size !== teams().length) {
      return "Each team can be listed only once.";
    }
    return parsed().error || fixturesProblem(parsed().fixtures, teams().length);
  });
  const run = createMemo(() =>
    problem()
      ? null
      : simulateTournament({
          teams: teams(),
          fixtures: parsed().fixtures,
          seed: seed(),
          overrides: overrides()
        })
  );
  const nameOf = team => teams()[team];
  const playedRange = () => {
    const counts = Object.values(run().played);
    const [low, high] = [Math.min(...counts), Math.max(...counts)];
    return low === high ? `${low}` : `${low}–${high}`;
  };

  const editFixtures = text => {
    setFixturesText(text);
    setOverrides({});
  };
  const reroll = () => {
    setOverrides({});
    setSeed(s => s + 1);
  };
  const setScore = (index, side, value) => {
    const score = [...run().games[index].score];
    score[side] = Math.max(0, Math.min(30, parseInt(value) || 0));
    setOverrides(prev => ({ ...prev, [index]: score }));
  };

  return (
    <div class="space-y-8">
      <Card>
        <div class="grid grid-cols-1 gap-5 md:grid-cols-2">
          <Field
            for="sim-teams"
            label="Teams, strongest first"
            help={`${teams().length} teams. The first is about 12 points better than the last. Teams are drawn into fixture numbers at random.`}
          >
            <textarea
              id="sim-teams"
              aria-describedby="sim-teams-help"
              rows="8"
              class={textArea}
              value={teamsText()}
              onInput={e => {
                setTeamsText(e.target.value);
                setOverrides({});
              }}
            />
          </Field>
          <div>
            <Field
              for="sim-fixtures"
              label="Fixtures by number"
              help={`${parsed().fixtures.length} games, one per line like "4 v 20". Starts as the Beach Nationals 2027 preliminary schedule.`}
            >
              <textarea
                id="sim-fixtures"
                aria-describedby="sim-fixtures-help"
                rows="8"
                class={textArea}
                value={fixturesText()}
                onInput={e => editFixtures(e.target.value)}
              />
            </Field>
            <div class="mt-3 flex flex-wrap items-end gap-2">
              <label class="text-sm text-gray-900">
                <span class="block font-semibold">Games per team</span>
                <input
                  id="sim-games-per-team"
                  type="number"
                  min="2"
                  max="30"
                  class="mt-1 w-24 rounded-xl border border-gray-300 px-3 py-1.5"
                  value={gamesPerTeam()}
                  onInput={e => setGamesPerTeam(parseInt(e.target.value))}
                />
              </label>
              <Button
                variant="ghost"
                size="sm"
                disabled={!(gamesPerTeam() >= 2) || teams().length < 2}
                onClick={() =>
                  editFixtures(
                    formatFixtures(
                      suggestFixtures(
                        teams().map((_, i) => i + 1),
                        gamesPerTeam()
                      )
                    )
                  )
                }
              >
                Suggest fixtures
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setTeamsText(numbered(31));
                  editFixtures(formatFixtures(BEACH_2027_FIXTURES));
                }}
              >
                Beach Nationals 2027
              </Button>
            </div>
          </div>
        </div>
        <Show when={problem()}>
          <p role="alert" class="mt-4 text-sm font-semibold text-red-700">
            {problem()}
          </p>
        </Show>
        <div class="mt-5 flex flex-wrap items-center gap-3 border-t border-gray-100 pt-4">
          <Button onClick={reroll} disabled={!!problem()}>
            New draw and scores
          </Button>
          <p class="text-sm text-gray-600" role="status">
            Run {seed()}
            <Show when={Object.keys(overrides()).length}>
              {`, ${Object.keys(overrides()).length} score${
                Object.keys(overrides()).length === 1 ? "" : "s"
              } edited`}
            </Show>
          </p>
        </div>
      </Card>

      <Show when={run()}>
        <div class="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Teams" value={teams().length} />
          <Stat label="Power Ranking Phase games" value={run().games.length} />
          <Stat label="Games per team" value={playedRange()} />
          <Stat
            label="Strongest team finished"
            value={ordinal(run().final.indexOf(0) + 1)}
          />
        </div>

        <section>
          <div class="mb-3 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 class="font-display text-xl font-extrabold text-gray-900">
                Power Ranking
              </h2>
              <p class="text-sm text-gray-600">
                From all the Power Ranking Phase games below. An exact tie on
                Power Rating goes to head-to-head (if all the tied teams have
                met), win percentage, strength of schedule, average points
                scored, then the lot, which here is the fixture number each team
                was drawn into at random.
              </p>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={() =>
                download(
                  `power-ranking-run-${seed()}.csv`,
                  tableRows(run().table, nameOf)
                )
              }
            >
              Download CSV
            </Button>
          </div>
          <RankingTable
            caption="Power Ranking of the test run"
            rows={run().table}
            nameOf={nameOf}
            strength
          />
        </section>

        <details class="rounded-2xl border border-gray-200 bg-white p-4">
          <summary class="cursor-pointer font-semibold text-gray-900">
            Edit any of the {run().games.length} Power Ranking Phase scores
          </summary>
          <ol class="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
            <Index each={run().games}>
              {(game, i) => (
                <li class="flex items-center gap-2 text-sm">
                  <span class="w-8 shrink-0 text-right text-xs text-gray-500">
                    {i + 1}.
                  </span>
                  <span class="min-w-0 flex-1 truncate text-right">
                    {nameOf(game().teams[0])}
                  </span>
                  <input
                    id={`sim-score-${i}-0`}
                    type="number"
                    min="0"
                    max="30"
                    class="w-14 rounded-xl border border-gray-300 px-2 py-1 text-center tabular-nums"
                    aria-label={`${nameOf(game().teams[0])} score in game ${i + 1}`}
                    value={game().score[0]}
                    onInput={e => setScore(i, 0, e.target.value)}
                  />
                  <input
                    id={`sim-score-${i}-1`}
                    type="number"
                    min="0"
                    max="30"
                    class="w-14 rounded-xl border border-gray-300 px-2 py-1 text-center tabular-nums"
                    aria-label={`${nameOf(game().teams[1])} score in game ${i + 1}`}
                    value={game().score[1]}
                    onInput={e => setScore(i, 1, e.target.value)}
                  />
                  <span class="min-w-0 flex-1 truncate">
                    {nameOf(game().teams[1])}
                  </span>
                </li>
              )}
            </Index>
          </ol>
        </details>

        <section>
          <h2 class="font-display text-xl font-extrabold text-gray-900">
            Placement brackets
          </h2>
          <p class="mb-3 text-sm text-gray-600">
            Brackets of 8 by Power Ranking: 1–8 is the Championship Bracket, the
            rest are Placement Brackets. In a bracket of 7, as at 25–31, the top
            team waits while the other six play off: winners join a bracket of
            4, losers a round robin of 3. Teams play up to three placement games
            within their brackets, with scores simulated from where each team
            was listed.
          </p>
          <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
            <For each={run().blocks}>
              {block => (
                <Card>
                  <h3 class="font-display text-lg font-bold text-gray-900">
                    {block.start}-{block.end}{" "}
                    {block.start === 1 ? "Championship" : "Placement"} Bracket
                  </h3>
                  <ol class="mt-2 space-y-1 text-sm">
                    <For each={block.games}>
                      {game => (
                        <li class="flex items-end justify-between gap-3">
                          <span class="min-w-0">
                            <span class="block text-xs text-gray-500">
                              {game.stage}
                            </span>
                            {nameOf(game.teams[0])} v {nameOf(game.teams[1])}
                          </span>
                          <span class="shrink-0 font-semibold tabular-nums">
                            {game.score[0]}–{game.score[1]}
                          </span>
                        </li>
                      )}
                    </For>
                  </ol>
                </Card>
              )}
            </For>
          </div>
        </section>

        <section>
          <div class="mb-3 flex flex-wrap items-end justify-between gap-3">
            <h2 class="font-display text-xl font-extrabold text-gray-900">
              Final placements
            </h2>
            <Button
              variant="ghost"
              size="sm"
              onClick={() =>
                download(`final-places-run-${seed()}.csv`, [
                  ["Placement", "Team", "Strength", "Games played"],
                  ...run().final.map((team, i) => [
                    i + 1,
                    nameOf(team),
                    team + 1,
                    run().played[team]
                  ])
                ])
              }
            >
              Download CSV
            </Button>
          </div>
          <div class="relative overflow-x-auto rounded-2xl border border-gray-200 bg-white">
            <table class="w-full text-left text-sm">
              <caption class="sr-only">
                Final placements of the test run
              </caption>
              <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
                <tr>
                  <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
                    Placement
                  </th>
                  <th scope="col" class="px-2 py-3 font-semibold sm:px-3">
                    Team
                  </th>
                  <th
                    scope="col"
                    class="px-2 py-3 text-right font-semibold sm:px-3"
                  >
                    <abbr title="The order you listed them, 1 = strongest">
                      Strength
                    </abbr>
                  </th>
                  <th
                    scope="col"
                    class="px-2 py-3 text-right font-semibold sm:px-3"
                  >
                    Games
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                <For each={run().final}>
                  {(team, i) => (
                    <tr>
                      <td class="px-2 py-3 font-semibold tabular-nums sm:px-3">
                        {i() + 1}
                      </td>
                      <td class="px-2 py-3 font-semibold text-gray-900 sm:px-3">
                        {nameOf(team)}
                      </td>
                      <td class="px-2 py-3 text-right tabular-nums text-gray-600 sm:px-3">
                        {team + 1}
                      </td>
                      <td class="px-2 py-3 text-right tabular-nums sm:px-3">
                        {run().played[team]}
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </section>
      </Show>
    </div>
  );
};

// Real games ################################################################

const FIRST_PHASE = m => m.pool || m.swiss_round;

const RealGames = () => {
  const [text, setText] = createSignal("");
  const [slug, setSlug] = createSignal("");
  const [firstPhaseOnly, setFirstPhaseOnly] = createSignal(true);
  const [loadNote, setLoadNote] = createSignal("");
  const [loading, setLoading] = createSignal(false);

  const tournaments = createQuery(() => ["tournaments"], fetchTournaments);
  const parsed = createMemo(() => parseGames(text()));
  const rows = createMemo(() =>
    parsed().error || parsed().games.length === 0
      ? []
      : rankPowerPool(parsed().games, parsed().teams)
  );
  const groups = createMemo(
    () =>
      linkedGroups(
        parsed().teams,
        parsed().games.map(([a, b]) => [a, b])
      ).length
  );

  const load = async () => {
    setLoading(true);
    setLoadNote("");
    try {
      const [matches, pools] = await Promise.all([
        fetchMatchesBySlug(slug()),
        fetchPoolsBySlug(slug())
      ]);
      if (!Array.isArray(matches)) throw new Error(matches?.message);
      // A power pool's ranking stays hidden until its results link every team.
      const held = new Set(
        (Array.isArray(pools) ? pools : [])
          .filter(powerRankingPending)
          .map(pool => pool.id)
      );
      const completed = matches.filter(
        m =>
          m.status === "COM" &&
          m.team_1 &&
          m.team_2 &&
          (!firstPhaseOnly() || FIRST_PHASE(m))
      );
      const games = completed.filter(m => !held.has(m.pool?.id));
      // Tabs, since team names can hold commas, digits and dashes.
      setText(
        games
          .map(m =>
            [m.team_1.name, m.score_team_1, m.score_team_2, m.team_2.name].join(
              "\t"
            )
          )
          .join("\n")
      );
      const heldCount = completed.length - games.length;
      setLoadNote(
        [
          games.length
            ? `Loaded ${games.length} completed ${games.length === 1 ? "game" : "games"}.`
            : "No completed games to load.",
          heldCount
            ? `Left out ${heldCount} ${heldCount === 1 ? "game" : "games"}, because their Power Ranking Phase results don't link every team yet.`
            : ""
        ]
          .filter(Boolean)
          .join(" ")
      );
    } catch (error) {
      setLoadNote(error.message || "Couldn't load that tournament's games.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div class="space-y-6">
      <Card>
        <div class="flex flex-wrap items-end gap-3">
          <label class="min-w-0 flex-1 text-sm">
            <span class="block font-semibold text-gray-900">
              Load games from a Hub tournament
            </span>
            <select
              id="real-tournament"
              class="mt-1 block w-full rounded-xl border border-gray-300 bg-white px-3 py-2"
              value={slug()}
              onChange={e => setSlug(e.target.value)}
            >
              <option value="">
                {tournaments.isLoading
                  ? "Loading tournaments…"
                  : tournaments.isError
                    ? "Couldn't load tournaments"
                    : "Choose a tournament"}
              </option>
              <For
                each={Array.isArray(tournaments.data) ? tournaments.data : []}
              >
                {t => <option value={t.event.slug}>{t.event.title}</option>}
              </For>
            </select>
          </label>
          <label class="flex min-h-[44px] items-center gap-2 text-sm text-gray-900">
            <input
              id="real-first-phase"
              type="checkbox"
              checked={firstPhaseOnly()}
              onChange={e => setFirstPhaseOnly(e.target.checked)}
            />
            Leave out Placement Bracket Phase games
          </label>
          <Button
            variant="ghost"
            size="sm"
            disabled={!slug() || loading()}
            onClick={load}
          >
            {loading() ? "Loading…" : "Load games"}
          </Button>
        </div>
        <p class="mt-2 min-h-[1.25rem] text-sm text-gray-700" role="status">
          {loadNote()}
        </p>
        <div class="mt-2">
          <Field
            for="real-games"
            label="Games"
            help='One per line: "Sharks 13-9 Comets", or "Sharks,13,9,Comets" from a spreadsheet.'
          >
            <textarea
              id="real-games"
              aria-describedby="real-games-help"
              rows="8"
              class={textArea}
              value={text()}
              onInput={e => setText(e.target.value)}
            />
          </Field>
        </div>
        <Show when={parsed().error}>
          <p role="alert" class="mt-2 text-sm font-semibold text-red-700">
            {parsed().error}
          </p>
        </Show>
      </Card>

      <Show when={rows().length}>
        <Show when={groups() > 1}>
          <p
            role="alert"
            class="rounded-2xl bg-field-marigold-50 px-4 py-3 text-sm font-semibold text-gray-900"
          >
            These games split the teams into {groups()} groups that never meet,
            so their Power Ratings can't be compared.
          </p>
        </Show>
        <div class="flex flex-wrap items-end justify-between gap-3">
          <p class="text-sm text-gray-600">
            {parsed().games.length} games, {parsed().teams.length} teams. An
            exact tie on Power Rating goes to head-to-head (if all the tied
            teams have met), win percentage, strength of schedule, average
            points scored, then the order teams first appear.
          </p>
          <Button
            variant="ghost"
            size="sm"
            onClick={() =>
              download(
                "power-ranking.csv",
                tableRows(rows(), team => team)
              )
            }
          >
            Download CSV
          </Button>
        </div>
        <RankingTable
          caption="Power Ranking of the games above"
          rows={rows()}
          nameOf={team => team}
        />
      </Show>
    </div>
  );
};

// Page ######################################################################

const MODES = [
  { id: "test", label: "Test run" },
  { id: "real", label: "Check real games" }
];

const PowerRankingSimulator = () => {
  const [mode, setMode] = createSignal("test");
  return (
    <div class="mx-auto max-w-5xl px-1 pb-16">
      <p class="mt-4 text-xs font-bold uppercase tracking-wider text-field-saffron-700">
        Simulator
      </p>
      <h1 class="mt-1 font-display text-3xl font-extrabold text-gray-900 md:text-4xl">
        Power Ranking simulator
      </h1>
      <p class="mt-2 max-w-2xl text-gray-600">
        Play a whole Power Ranking and Brackets tournament in your browser, or
        rank real games to check the numbers by hand.{" "}
        <strong class="text-gray-900">Nothing here is saved.</strong>{" "}
        <A
          href="/power-ranking"
          class="font-semibold text-field-indigo-500 underline"
        >
          How does Power Ranking work?
        </A>
      </p>
      <div class="mt-6">
        <PillTabs
          align="start"
          tabs={MODES}
          activeTab={mode}
          onTabChange={setMode}
        />
      </div>
      <Show when={mode() === "test"} fallback={<RealGames />}>
        <TestRun />
      </Show>
    </div>
  );
};

export default PowerRankingSimulator;
