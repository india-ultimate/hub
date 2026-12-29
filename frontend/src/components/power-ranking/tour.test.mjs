import assert from "node:assert/strict";
import { test } from "node:test";

import { powerRatings } from "../../powerRating.js";
import {
  BEST,
  BYE,
  discLayout,
  EXAMPLE_GAMES,
  EXPECTED,
  GUESS,
  rankedSpot,
  ratingDomain,
  residuals,
  settle,
  STAGE,
  stepFromParam,
  stepOf,
  sumOfSquares,
  ticks,
  TOUR_STEPS,
  TRIANGLE
} from "./tour.mjs";

test("a step in the link is read safely", () => {
  assert.equal(TOUR_STEPS.length, 20);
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
    for (const settled of [false, true]) {
      const discs = discLayout(step, settled);
      assert.equal(discs.length, 31);
      for (const d of discs) {
        assert.ok(d.x - d.r >= 0 && d.x + d.r <= STAGE.width, `x ${step}`);
        assert.ok(d.y - d.r >= 0 && d.y + d.r <= STAGE.height, `y ${step}`);
      }
    }
  }
});

test("brackets and final placements keep every rank once", () => {
  const [brackets, placements] = [stepOf("brackets"), stepOf("placements")];
  const ranked = discLayout(brackets, true).map(d => d.label);
  assert.deepEqual(
    [...ranked].sort((a, b) => a - b),
    Array.from({ length: 31 }, (_, i) => i + 1)
  );
  const placed = discLayout(placements, true).map(d => d.label);
  assert.deepEqual(
    [...placed].sort((a, b) => a - b),
    Array.from({ length: 31 }, (_, i) => i + 1)
  );
  // The slot beside the 25th-ranked team stays free for its bye.
  const spots = discLayout(brackets, true);
  const bye = rankedSpot(BYE + 1);
  assert.ok(!spots.some(d => d.x === bye.x && d.y === bye.y));
  assert.equal(spots[BYE - 1].y, bye.y);
  // A team's final placement stays inside its bracket.
  discLayout(placements, true).forEach((d, i) => {
    assert.equal(Math.floor((d.label - 1) / 8), Math.floor(i / 8));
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
  // Step 15: a bar runs to −4, so the axis reaches the −5 tick.
  const [l3, h3] = ratingDomain([-4, 4, 3, 6], [false, true]);
  assert.deepEqual(ticks(l3, h3), [-5, 0, 5]);
  assert.ok(Math.abs(h3 - 8.2) < 1e-9);
  assert.deepEqual(ticks(-12, 12), [-10, -5, 0, 5, 10]);
});

test("the tour's three teams settle on the Power Ratings the solver finds", () => {
  const teams = ["Team A", "Team B", "Team C"];
  const rounds = settle(TRIANGLE, teams, 12);
  assert.ok(teams.every(t => Math.abs(rounds.at(-1)[t] - BEST[t]) < 0.01));
  // Round one has no opponent ratings yet: just each Avg Score Differential.
  assert.deepEqual(rounds[1], { "Team A": 4.5, "Team B": -0.5, "Team C": -4 });
  for (const round of rounds) {
    const sum = teams.reduce((total, t) => total + round[t], 0);
    assert.ok(Math.abs(sum) < 1e-9, "centred around zero");
  }
  const solved = powerRatings(
    TRIANGLE.map(([a, b, by]) => [a, b, 13, 13 - by]),
    teams
  );
  for (const team of teams) {
    assert.ok(Math.abs(rounds.at(-1)[team] - solved[team].rating) < 0.01, team);
  }
  assert.deepEqual(
    teams.map(t => solved[t].rating.toFixed(2)),
    ["3.00", "-0.33", "-2.67"]
  );
});

test("the maths chapter's numbers: a guess, the least-squares fit, a bigger win", () => {
  const near = (a, b) => Math.abs(a - b) < 0.005;
  // The guess misses game 2 by 1 and game 3 by 3: 0 + 1 + 9.
  assert.equal(sumOfSquares(residuals(EXAMPLE_GAMES, GUESS)), 10);
  const best = residuals(EXAMPLE_GAMES, BEST);
  assert.ok(best.every(r => near(Math.abs(r.difference), 2 / 3)));
  assert.ok(near(sumOfSquares(best), 4 / 3));
  // No nearby ratings do better.
  const teams = Object.keys(BEST);
  for (const [up, down] of [
    [0, 1],
    [1, 2],
    [0, 2],
    [2, 0]
  ]) {
    const moved = { ...BEST };
    moved[teams[up]] += 0.1;
    moved[teams[down]] -= 0.1;
    assert.ok(sumOfSquares(residuals(EXAMPLE_GAMES, moved)) > 4 / 3);
  }
  assert.ok(near(EXPECTED["Team A"], 11 / 3));
  assert.ok(near(EXPECTED["Team B"], -1));
  assert.ok(near(EXPECTED["Team C"], -8 / 3));
});
