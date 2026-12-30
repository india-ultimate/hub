import assert from "node:assert/strict";
import { test } from "node:test";

import {
  gameBreakdown,
  powerRatings,
  signed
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

test("each game's implied rating averages to the Power Rating", async () => {
  const { OPEN_NATIONALS_GAMES } =
    await import("./components/power-ranking/openNationals2026.mjs");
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
