import assert from "node:assert/strict";
import { test } from "node:test";

import { powerRatings } from "../../powerRating.js";
import { NATIONALS, OPEN_NATIONALS, standings } from "./nationals2026.mjs";
import {
  BEST,
  BIGGER_WIN,
  discLayout,
  EXAMPLE_GAMES,
  EXPECTED,
  GUESS,
  LOOP,
  ratingDomain,
  residuals,
  settle,
  STAGE,
  stepFromParam,
  stepOf,
  sumOfSquares,
  ticks,
  TOUR_STEPS
} from "./tour.mjs";

test("a step in the link is read safely", () => {
  assert.equal(TOUR_STEPS.length, 20);
  assert.equal(stepOf("dots"), stepOf("unplayed") + 1);
  assert.equal(stepOf("expectations"), stepOf("dots") + 1);
  assert.equal(stepOf("ratings"), 4);
  assert.ok(TOUR_STEPS.every(s => s.chapter && s.title && s.body));
  assert.equal(stepFromParam("7", 9), 7);
  assert.equal(stepFromParam("99", 9), 9);
  assert.equal(stepFromParam("0", 9), 1);
  assert.equal(stepFromParam("abc", 9), 1);
  assert.equal(stepFromParam(undefined, 9), 1);
  assert.equal(stepFromParam("2.5", 9), 1);
});

test("every step places all 31 discs inside the stage", () => {
  for (let step = 1; step <= TOUR_STEPS.length; step++) {
    for (const [settled, progress] of [
      [false, 0],
      [false, 0.5],
      [true, 1]
    ]) {
      const discs = discLayout(step, settled, progress);
      assert.equal(discs.length, 31);
      for (const d of discs) {
        assert.ok(d.x - d.r >= 0 && d.x + d.r <= STAGE.width, `x ${step}`);
        assert.ok(d.y - d.r >= 0 && d.y + d.r <= STAGE.height, `y ${step}`);
      }
    }
  }
});

test("the ranking shows once results link everyone, moves, then is final", () => {
  const labels = progress =>
    discLayout(stepOf("published"), progress >= 1, progress).map(d => d.label);
  const everyRank = Array.from({ length: 31 }, (_, i) => i + 1);
  assert.ok(labels(0.1).every(label => label === ""));
  const early = labels(0.4);
  const late = labels(0.8);
  for (const provisional of [early, late]) {
    assert.deepEqual(
      [...provisional].sort((a, b) => a - b),
      everyRank
    );
  }
  assert.notDeepEqual(early, late);
  assert.notDeepEqual(late, everyRank);
  assert.deepEqual(labels(1), everyRank);
});

test("final placements keep every rank once, each inside its bracket", () => {
  const placed = discLayout(stepOf("placements"), true).map(d => d.label);
  assert.deepEqual(
    [...placed].sort((a, b) => a - b),
    Array.from({ length: 31 }, (_, i) => i + 1)
  );
  placed.forEach((label, i) => {
    assert.equal(Math.floor((label - 1) / 8), Math.floor(i / 8));
  });
});

test("a chart's axis always shows zero and every value", () => {
  const [lo, hi] = ratingDomain([-10.2, 10, -0.2]);
  assert.ok(lo < -10.2 && hi > 10);
  const [a, b] = ratingDomain([4, 7.97]);
  assert.ok(a <= 0 && b > 7.97);
  assert.deepEqual(ratingDomain([]), [-1, 1]);
  // Labels only to the right: little room on the left.
  const [l2, h2] = ratingDomain([-2, 8], [false, true]);
  assert.ok(Math.abs(l2 + 2.44) < 1e-9 && Math.abs(h2 - 10.2) < 1e-9);
  assert.deepEqual(ticks(-3, 9), [0, 5]);
  // The opposition step: a bar runs to −4, so the axis reaches the −5 tick.
  const [l3, h3] = ratingDomain([-4, 4, 3, 6], [false, true]);
  assert.deepEqual(ticks(l3, h3), [-5, 0, 5]);
  assert.ok(Math.abs(h3 - 8.2) < 1e-9);
  assert.deepEqual(ticks(-12, 12), [-10, -5, 0, 5, 10]);
});

test("the tour's four teams settle on the Power Ratings the solver finds", () => {
  const teams = ["Team A", "Team B", "Team C", "Team D"];
  const rounds = settle(LOOP, teams, 8);
  // Team by team from the latest ratings: settled within four passes.
  assert.ok(teams.every(t => Math.abs(rounds[4][t] - BEST[t]) < 0.02));
  assert.ok(teams.every(t => Math.abs(rounds.at(-1)[t] - BEST[t]) < 1e-3));
  // Every pass lands closer than the one before.
  const off = r => Math.max(...teams.map(t => Math.abs(r[t] - BEST[t])));
  for (let k = 1; k < 5; k++) assert.ok(off(rounds[k]) < off(rounds[k - 1]));
  for (const round of rounds) {
    const sum = teams.reduce((total, t) => total + round[t], 0);
    assert.ok(Math.abs(sum) < 1e-9, "centred around zero");
  }
  const solved = powerRatings(
    LOOP.map(([a, b, by]) => [a, b, 13, 13 - by]),
    teams
  );
  assert.deepEqual(
    teams.map(t => solved[t].rating.toFixed(2)),
    ["3.50", "0.50", "-1.50", "-2.50"]
  );
});

test("the maths chapter's numbers: a guess, the least-squares fit, a bigger win", () => {
  const near = (a, b) => Math.abs(a - b) < 0.005;
  // The guess fits the chain A, B, C, D exactly and misses A v D by 4.
  const guess = residuals(EXAMPLE_GAMES, GUESS);
  assert.deepEqual(
    guess.map(r => r.difference),
    [0, 0, 0, -4]
  );
  assert.equal(sumOfSquares(guess), 16);
  // Least squares shares the 4 out: every game off by 1, a total of 4.
  const best = residuals(EXAMPLE_GAMES, BEST);
  assert.ok(best.every(r => near(Math.abs(r.difference), 1)));
  assert.ok(near(sumOfSquares(best), 4));
  // No nearby ratings do better; half a point on Team A costs 0.5.
  const teams = Object.keys(BEST);
  for (const [up, down] of [
    [0, 1],
    [1, 2],
    [2, 3],
    [3, 0]
  ]) {
    const moved = { ...BEST };
    moved[teams[up]] += 0.1;
    moved[teams[down]] -= 0.1;
    assert.ok(sumOfSquares(residuals(EXAMPLE_GAMES, moved)) > 4);
  }
  for (const a of [3, 4]) {
    const moved = { ...BEST, "Team A": a };
    assert.ok(near(sumOfSquares(residuals(EXAMPLE_GAMES, moved)), 4.5));
  }
  // Team A and Team C never played; their ratings still say A by 5.
  assert.ok(near(BEST["Team A"] - BEST["Team C"], 5));
  // Team A beats Team D 13–6, not 13–8: everyone moves.
  assert.deepEqual(BIGGER_WIN[3], ["Team A", "Team D", 13, 6]);
  assert.ok(near(EXPECTED["Team A"], 4.25));
  assert.ok(near(EXPECTED["Team B"], 0.75));
  assert.ok(near(EXPECTED["Team C"], -1.75));
  assert.ok(near(EXPECTED["Team D"], -3.25));
});

test("the Open Nationals table is what the games give", () => {
  const open = standings(NATIONALS[0]);
  assert.equal(open.length, 27);
  // The format doc's published rows, Swiss Rank included.
  for (const row of OPEN_NATIONALS) {
    const got = open.find(r => r[1] === row[1]);
    assert.equal(got[0], row[0], row[1]);
    assert.equal(got[2], row[2], row[1]);
    for (const i of [3, 4, 5])
      assert.ok(Math.abs(got[i] - row[i]) < 0.005, row[1]);
    assert.equal(got[6], row[6], row[1]);
  }
});

test("each Nationals table ranks every team once, with its Swiss rank", () => {
  for (const nationals of NATIONALS) {
    const rows = standings(nationals);
    const teams = Object.keys(nationals.swiss);
    assert.equal(rows.length, teams.length, nationals.name);
    assert.deepEqual(
      rows.map(r => r[6]).sort((a, b) => a - b),
      teams.map((_, i) => i + 1),
      nationals.name
    );
    // Ratings fall down the table, and every game is in someone's record twice.
    rows.slice(1).forEach((r, i) => assert.ok(r[5] <= rows[i][5]));
    const played = rows.reduce(
      (n, r) => n + r[2].split("–").reduce((a, b) => +a + +b, 0),
      0
    );
    assert.equal(played, nationals.games.length * 2, nationals.name);
  }
  assert.equal(NATIONALS[1].games.length, 25);
  assert.equal(standings(NATIONALS[1])[0][1], "Airbenders One");
});
