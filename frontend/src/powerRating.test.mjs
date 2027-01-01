import assert from "node:assert/strict";
import { test } from "node:test";

import {
  formatFixtures,
  gameBreakdown,
  linkedGroups,
  parseFixtures,
  powerRankingPending,
  powerRatings,
  roundHalfUp,
  seedsError,
  signed,
  suggestFixtures
} from "./powerRating.js";

const near = (actual, expected) =>
  assert.ok(Math.abs(actual - expected) < 1e-9, `${actual} is not ${expected}`);

test("rating is opponents' average plus the average margin", () => {
  const rows = powerRatings(
    [
      ["A", "B", 13, 9],
      ["B", "C", 13, 10],
      ["A", "C", 13, 5]
    ],
    ["A", "B", "C"]
  );
  for (const row of Object.values(rows)) {
    near(row.rating, row.oppRating + row.avgDiff);
  }
  near(rows.A.rating + rows.B.rating + rows.C.rating, 0);
  assert.equal(rows.A.wins, 2);
  assert.equal(rows.C.losses, 2);
});

test("teams that never met are compared through common opponents", () => {
  const rows = powerRatings(
    [
      ["A", "B", 13, 9],
      ["B", "C", 13, 10]
    ],
    ["A", "B", "C"]
  );
  near(rows.A.rating - rows.C.rating, 7);
});

test("unlinked groups are each centred on zero and idle teams sit at zero", () => {
  const rows = powerRatings(
    [
      [1, 2, 13, 9],
      [3, 4, 13, 7]
    ],
    [1, 2, 3, 4, 5]
  );
  assert.deepEqual(
    [1, 2, 3, 4, 5].map(t => Math.round(rows[t].rating * 1e9) / 1e9),
    [2, -2, 3, -3, 0]
  );
  assert.equal(rows[5].played, 0);
});

test("fixtures parse from the schedule's own labels", () => {
  assert.deepEqual(parseFixtures("T4 v T20\n10 vs 13, 6-22\n\n 1 V 21 "), {
    fixtures: [
      [4, 20],
      [10, 13],
      [6, 22],
      [1, 21]
    ]
  });
  // Pasted from a doc or sheet: dashes and "vs." come in many forms.
  assert.deepEqual(parseFixtures("4 – 20\nT4 vs. T20\n5 — 9"), {
    fixtures: [
      [4, 20],
      [4, 20],
      [5, 9]
    ]
  });
  assert.deepEqual(parseFixtures("   "), { fixtures: [] });
  assert.deepEqual(parseFixtures("4 v 20\nfour v five"), {
    error: 'Line 2: "four v five" is not a game like "4 v 20".'
  });
  assert.equal(formatFixtures([[4, 20]]), "4 v 20");
});

const gamesPerTeam = fixtures => {
  const count = {};
  for (const pair of fixtures)
    for (const s of pair) count[s] = (count[s] ?? 0) + 1;
  return count;
};

test("suggested fixtures give every team its games against distinct opponents", () => {
  const seeds = Array.from({ length: 31 }, (_, i) => i + 1);
  const fixtures = suggestFixtures(seeds, 5);
  const keys = fixtures.map(([a, b]) => `${Math.min(a, b)}-${Math.max(a, b)}`);
  assert.equal(new Set(keys).size, keys.length);
  assert.ok(fixtures.every(([a, b]) => a !== b));
  const count = gamesPerTeam(fixtures);
  assert.equal(Object.keys(count).length, 31);
  // 31 x 5 is odd, so exactly one team plays four.
  assert.deepEqual(Object.values(count).sort(), [4, ...Array(30).fill(5)]);
  // Opponents span the field rather than clustering near a team's own seed.
  const spread = seeds.map(seed => {
    const opps = fixtures
      .filter(p => p.includes(seed))
      .map(([a, b]) => (a === seed ? b : a));
    return Math.max(...opps) - Math.min(...opps);
  });
  assert.ok(Math.min(...spread) >= 10, `spread ${Math.min(...spread)}`);
});

test("suggested fixtures cap games at one fewer than the teams", () => {
  const fixtures = suggestFixtures([1, 2, 3, 4], 9);
  assert.equal(fixtures.length, 6);
  assert.deepEqual(suggestFixtures([7], 3), []);
});

test("suggested fixtures always link every team, so ratings compare", () => {
  for (let teams = 3; teams <= 40; teams++) {
    const seeds = Array.from({ length: teams }, (_, i) => i + 1);
    for (let games = 1; games < teams; games++) {
      const fixtures = suggestFixtures(seeds, games);
      const groups = linkedGroups(seeds, fixtures).length;
      // One game each would only pair teams off, so suggestions start at two.
      assert.equal(groups, 1, `${teams} teams, ${games} games`);
      const count = gamesPerTeam(fixtures);
      assert.equal(
        Object.keys(count).length,
        teams,
        `${teams} teams: someone idle`
      );
      assert.ok(
        Object.values(count).every(c => c <= Math.max(games, 2)),
        `${teams} teams, ${games} games: someone plays too many`
      );
    }
  }
});

test("seeds typed as strings are suggested like numbers", () => {
  assert.deepEqual(
    suggestFixtures(["1", "2", "3", "4"], 2),
    suggestFixtures([1, 2, 3, 4], 2)
  );
});

test("suggestions only start from whole, positive, distinct seeds", () => {
  assert.equal(seedsError([1, 2, 3]), "");
  assert.equal(seedsError(["1", "2"]), "");
  for (const bad of [null, 5, [], [1]])
    assert.match(seedsError(bad), /two seeds/);
  for (const bad of [
    [null, 1],
    ["", 2],
    [true, 2],
    [[3], 2],
    [1.5, 2],
    [-1, 2],
    [0, 2],
    ["a", 2]
  ])
    assert.match(seedsError(bad), /whole numbers/, JSON.stringify(bad));
  assert.match(seedsError(["1", 1]), /only once/);
});

test("a power pool's ranking is pending until its results carry ratings", () => {
  const start = { 7: { rank: 1, wins: 0 }, 9: { rank: 2, wins: 0 } };
  const ranked = { 7: { rank: 1, rating: 2 }, 9: { rank: 2, rating: -2 } };
  assert.equal(powerRankingPending({ ranking: "PWR", results: start }), true);
  assert.equal(powerRankingPending({ ranking: "PWR", results: ranked }), false);
  assert.equal(powerRankingPending({ ranking: "WIN", results: start }), false);
  assert.equal(powerRankingPending(undefined), false);
});

test("each game's implied rating averages to the Power Rating", async () => {
  const { OPEN_NATIONALS_GAMES } =
    await import("./components/power-ranking/nationals2026.mjs");
  const teams = [...new Set(OPEN_NATIONALS_GAMES.flatMap(([a, b]) => [a, b]))];
  const rows = powerRatings(OPEN_NATIONALS_GAMES, teams);
  const ratings = Object.fromEntries(teams.map(t => [t, rows[t].rating]));
  const games = gameBreakdown("Airbenders One", OPEN_NATIONALS_GAMES, ratings);
  assert.deepEqual(
    games.map(g => [g.opponent, g.scored, g.conceded, g.diff]),
    [
      ["Blitzkrieg", 10, 6, 4],
      ["Air Traffic Control", 12, 8, 4],
      ["Airborne", 9, 10, -1],
      ["Jumbish Burn", 9, 12, -3],
      ["Hills challengers", 12, 7, 5]
    ]
  );
  assert.deepEqual(
    games.map(g => g.implied.toFixed(2)),
    ["7.82", "7.97", "6.73", "5.82", "4.63"]
  );
  const mean = games.reduce((sum, g) => sum + g.implied, 0) / games.length;
  assert.equal(mean.toFixed(2), "6.59");
  assert.equal(Math.abs(mean - rows["Airbenders One"].rating) < 1e-9, true);
  assert.deepEqual(gameBreakdown("Nobody", OPEN_NATIONALS_GAMES, ratings), []);
});

test("signed drops the sign of a value that rounds to zero", () => {
  assert.equal(signed(-0.001), "0.00");
  assert.equal(signed(0.004), "0.00");
  assert.equal(signed(-0.4, 0), "0");
  assert.equal(signed(-0.33), "\u22120.33");
  assert.equal(signed(3), "+3.00");
  assert.equal(signed(NaN), "NaN");
});

test("values round half away from zero, as the server rounds them", () => {
  assert.deepEqual(
    [7.125, 0.125, 0.375, -7.125, -0.005, 0.285].map(v => roundHalfUp(v)),
    [7.13, 0.13, 0.38, -7.13, -0.01, 0.29]
  );
  assert.equal(roundHalfUp(7.1249999999), 7.13);
  assert.equal(roundHalfUp(7.124), 7.12);
  assert.equal(roundHalfUp(0.25781249999999994, 6), 0.257813);
  assert.equal(roundHalfUp(0.25781250000000006, 6), 0.257813);
  assert.equal(roundHalfUp(-0.8750000000001, 6), -0.875);
  assert.equal(signed(7.125), "+7.13");
  assert.equal(signed(0.285), "+0.29");
});
