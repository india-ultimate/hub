import assert from "node:assert/strict";
import { test } from "node:test";

import {
  BEACH_2027_FIXTURES,
  fixturesProblem,
  parseGames,
  playBlock,
  randomFrom,
  rankPowerPool,
  simulatedScore,
  simulateTournament,
  toCsv
} from "./powerFormat.mjs";

const higherSeedWins = () => [13, 9];

test("a seed replays the same random numbers", () => {
  const a = randomFrom(7);
  const b = randomFrom(7);
  const first = [a(), a(), a()];
  assert.deepEqual([b(), b(), b()], first);
  assert.ok(first.every(x => x >= 0 && x < 1));
  assert.notDeepEqual([randomFrom(8)()], [first[0]]);
});

test("simulated games go to 13, never draw, and favour the stronger team", () => {
  const random = randomFrom(1);
  let strongerWon = 0;
  for (let i = 0; i < 500; i++) {
    const [a, b] = simulatedScore(6, random);
    assert.ok(Math.max(a, b) === 13 && Math.min(a, b) >= 1 && a !== b);
    if (a > b) strongerWon += 1;
  }
  assert.ok(strongerWon > 400, `${strongerWon} of 500`);
});

test("an 8-team bracket plays every place, and an upset swaps seeds", () => {
  const seeding = Object.fromEntries(
    [1, 2, 3, 4, 5, 6, 7, 8].map(s => [s, s * 10])
  );
  const calm = playBlock(seeding, 1, 8, higherSeedWins);
  assert.equal(calm.games.length, 12);
  assert.deepEqual(calm.seeding, seeding);
  assert.deepEqual(calm.games[0].seeds, [1, 8]);

  // 8 beats 1 in round one, then loses every game after.
  const upset = playBlock(seeding, 1, 8, (a, b) =>
    a === 10 && b === 80 ? [9, 13] : [13, 9]
  );
  assert.equal(upset.seeding[1], 80);
  assert.equal(upset.seeding[8], 10); // the 5–8 half's bottom seed, losing on
});

test("a block of 7 gives the top seed a bye, then a cross pool, a bracket and a round robin", () => {
  const seeding = Object.fromEntries(
    [25, 26, 27, 28, 29, 30, 31].map(s => [s, s])
  );
  const { games, seeding: final } = playBlock(seeding, 25, 31, higherSeedWins);
  assert.deepEqual(
    games.slice(0, 3).map(g => g.seeds),
    [
      [26, 31],
      [27, 30],
      [28, 29]
    ]
  );
  assert.equal(games.length, 3 + 4 + 3);
  assert.deepEqual(final, seeding);
  const played = team => games.filter(g => g.teams.includes(team)).length;
  assert.deepEqual([25, 26, 29, 31].map(played), [2, 3, 3, 3]);
  assert.equal(
    games.at(-1).stage,
    "25-31 Placement Bracket, placement games 2-3"
  );
});

test("other block sizes play a round robin", () => {
  const seeding = { 1: "a", 2: "b", 3: "c", 4: "d", 5: "e" };
  const { games, seeding: final } = playBlock(seeding, 1, 5, (a, b) =>
    a === "e" ? [13, 5] : b === "e" ? [5, 13] : [13, 9]
  );
  assert.equal(games.length, 10);
  assert.equal(final[1], "e");
  assert.deepEqual(
    [...new Set(games.map(g => g.stage))],
    ["1-5 Championship Bracket, placement games 1-4"]
  );
  const pair = playBlock({ 9: "a", 10: "b", 11: "c" }, 9, 11, higherSeedWins);
  assert.deepEqual(
    [...new Set(pair.games.map(g => g.stage))],
    ["9-11 Placement Bracket, placement games 1-2"]
  );
});

// The same cases as the server's TestPowerTieBreaks, so both rank alike.
const tieCases = [
  [
    "head-to-head first",
    [["C", "E", 10, 8], ["A", "E", 10, 9], ["B", "C", 14, 11], ["A", "D", 10, 9],
     ["C", "D", 10, 11], ["D", "E", 11, 14], ["B", "D", 11, 8]],
    "BACED",
    { C: "head-to-head" }
  ],
  [
    "win percentage, not wins",
    [["D", "E", 10, 13], ["C", "E", 10, 11], ["A", "E", 10, 8], ["B", "C", 11, 10]],
    "ABECD",
    { B: "win percentage" }
  ],
  [
    "then strength of schedule",
    [["D", "E", 12, 11], ["A", "C", 14, 11], ["B", "C", 8, 10], ["A", "B", 9, 8],
     ["A", "E", 12, 11]],
    "DAECB",
    { D: "strength of schedule" }
  ],
  [
    "a head-to-head loop falls through to points scored",
    [["D", "E", 10, 8], ["C", "D", 10, 9], ["A", "D", 8, 9], ["B", "E", 11, 13],
     ["B", "D", 11, 9]],
    "CBEDA",
    { B: "points scored", E: "points scored" }
  ],
  [
    "the lot last",
    [["C", "E", 8, 9], ["B", "C", 11, 8], ["A", "C", 9, 12], ["C", "D", 12, 9]],
    "BECAD",
    { A: "lot" }
  ],
  [
    "a split restarts at head-to-head",
    [["B", "E", 10, 11], ["B", "C", 10, 9], ["C", "E", 11, 10], ["A", "E", 13, 11],
     ["B", "D", 10, 12]],
    "ADCEB",
    { A: "points scored", C: "win percentage", E: "head-to-head" }
  ],
  [
    "a draw is half a win",
    [["A", "B", 9, 9], ["C", "D", 9, 9]],
    "ABCDE",
    { A: "lot", B: "lot", C: "lot", D: "win percentage" }
  ]
]; // prettier-ignore

for (const [name, games, order, reasons] of tieCases) {
  test(`power pool ties: ${name}`, () => {
    const rows = rankPowerPool(games, ["A", "B", "C", "D", "E"]);
    assert.equal(rows.map(r => r.team).join(""), order);
    assert.deepEqual(
      Object.fromEntries(
        rows.filter(r => r.tieBreak).map(r => [r.team, r.tieBreak])
      ),
      reasons
    );
    assert.deepEqual(
      rows.map(r => r.rank),
      [1, 2, 3, 4, 5]
    );
  });
}

test("float noise does not split an exact tie", () => {
  // The server's TestPowerTieFloatNoise: 15 and 17 are both exactly 33/128.
  const games = [
    [10, 11, 10, 10], [10, 13, 9, 11], [10, 14, 10, 9], [10, 17, 11, 11],
    [11, 12, 11, 10], [13, 11, 10, 10], [14, 11, 10, 9], [16, 11, 9, 10],
    [11, 17, 9, 11], [13, 12, 11, 10], [14, 12, 9, 9], [16, 13, 10, 9],
    [16, 14, 9, 10], [17, 15, 10, 10], [16, 17, 10, 9]
  ]; // prettier-ignore
  const teams = [10, 11, 12, 13, 14, 15, 16, 17];
  const lots = { 10: 6, 11: 7, 12: 1, 13: 2, 14: 5, 15: 8, 16: 4, 17: 3 };
  const rows = rankPowerPool(games, teams, lots);
  const order = rows.map(r => r.team);
  assert.ok(order.indexOf(15) < order.indexOf(17), order.join());
  assert.equal(rows.find(r => r.team === 15).tieBreak, "strength of schedule");
});

test("the lot is the team's place in the list unless lots are given", () => {
  const games = [["C", "E", 8, 9], ["B", "C", 11, 8], ["A", "C", 9, 12], ["C", "D", 12, 9]]; // prettier-ignore
  const teams = ["A", "B", "C", "D", "E"];
  const lots = { A: 5, B: 1, C: 2, D: 3, E: 4 };
  assert.equal(
    rankPowerPool(games, teams, lots)
      .map(r => r.team)
      .join(""),
    "BECDA"
  );
});

test("a Beach Nationals test run ranks 31 teams and places each once", () => {
  const teams = Array.from({ length: 31 }, (_, i) => `Team ${i + 1}`);
  const run = simulateTournament({
    teams,
    fixtures: BEACH_2027_FIXTURES,
    seed: 3
  });
  assert.equal(run.games.length, 78);
  assert.equal(run.table.length, 31);
  assert.deepEqual(
    [...run.final].sort((a, b) => a - b),
    [...Array(31).keys()]
  );
  const counts = Object.values(run.played);
  assert.ok(Math.min(...counts) >= 7, `min ${Math.min(...counts)}`);
  assert.ok(Math.max(...counts) <= 9, `max ${Math.max(...counts)}`);
  assert.deepEqual(
    simulateTournament({ teams, fixtures: BEACH_2027_FIXTURES, seed: 3 }).final,
    run.final
  );
});

test("editing one score changes that game only", () => {
  const teams = Array.from({ length: 31 }, (_, i) => `Team ${i + 1}`);
  const base = simulateTournament({
    teams,
    fixtures: BEACH_2027_FIXTURES,
    seed: 5
  });
  const edited = simulateTournament({
    teams,
    fixtures: BEACH_2027_FIXTURES,
    seed: 5,
    overrides: { 4: [2, 13] }
  });
  assert.deepEqual(edited.games[4].score, [2, 13]);
  edited.games.forEach((game, i) => {
    if (i !== 4) assert.deepEqual(game.score, base.games[i].score);
  });
  assert.deepEqual(edited.draw, base.draw);
});

test("real games are read from lines like 'A 13-9 B' or CSV", () => {
  const { games, teams, error } = parseGames(
    "Sharks 13-9 Comets\nComets,11,13,Owls\n\nOwls\t13\t7\tSharks"
  );
  assert.equal(error, "");
  assert.deepEqual(teams, ["Sharks", "Comets", "Owls"]);
  assert.deepEqual(games[1], ["Comets", "Owls", 11, 13]);
  assert.match(parseGames("Sharks beat Comets").error, /Line 1/);
  assert.match(parseGames("Sharks 13-9 Sharks").error, /plays itself/);
});

test("CSV quotes what needs quoting", () => {
  assert.equal(
    toCsv([
      ["Rank", "Team"],
      [1, 'Air "Traffic", Control']
    ]),
    'Rank,Team\n1,"Air ""Traffic"", Control"'
  );
});

test("a round robin breaks a three-way tie like the server: head-to-head, restarting", () => {
  // All 1-1. Goal difference splits off 31 (+2); 29 and 30 (−1 each) restart
  // at head-to-head, where 29 beat 30.
  const scores = { "29-30": [13, 10], "30-31": [13, 11], "29-31": [9, 13] };
  const { seeding } = playBlock(
    { 29: 29, 30: 30, 31: 31 },
    29,
    31,
    (a, b) => scores[`${a}-${b}`]
  );
  assert.deepEqual([seeding[29], seeding[30], seeding[31]], [31, 29, 30]);
});

test("team names may hold commas or digits", () => {
  const { games, error } = parseGames(
    "Sharks, Inc 13-9 Comets\nAir, Traffic\t13\t9\tOwls 2\nClub 3-2 United,13,9,Comets"
  );
  assert.equal(error, "");
  assert.deepEqual(games, [
    ["Sharks, Inc", "Comets", 13, 9],
    ["Air, Traffic", "Owls 2", 13, 9],
    ["Club 3-2 United", "Comets", 13, 9]
  ]);
});

test("fixtures the server would refuse are refused here too", () => {
  assert.equal(
    fixturesProblem(
      [
        [1, 2],
        [2, 3],
        [3, 1]
      ],
      3
    ),
    ""
  );
  assert.match(fixturesProblem([[1, 4]], 3), /Number 4 has no team/);
  assert.match(
    fixturesProblem(
      [
        [1, 2],
        [2, 3],
        [3, 0]
      ],
      3
    ),
    /Number 0 has no team/
  );
  assert.match(fixturesProblem([[1, 2]], 3), /Number 3 has no games/);
  assert.match(
    fixturesProblem(
      [
        [1, 2],
        [2, 1],
        [3, 1]
      ],
      3
    ),
    /listed twice/
  );
  assert.match(
    fixturesProblem(
      [
        [1, 2],
        [3, 4]
      ],
      4
    ),
    /2 groups that never meet/
  );
});
