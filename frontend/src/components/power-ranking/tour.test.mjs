import assert from "node:assert/strict";
import { test } from "node:test";

import {
  discLayout,
  ratingDomain,
  STAGE,
  stepFromParam,
  ticks,
  TOUR_STEPS
} from "./tour.mjs";

test("a step in the link is read safely", () => {
  assert.equal(TOUR_STEPS.length, 9);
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
  const ranked = discLayout(8, true).map(d => d.label);
  assert.deepEqual(
    [...ranked].sort((a, b) => a - b),
    Array.from({ length: 31 }, (_, i) => i + 1)
  );
  const placed = discLayout(9, true).map(d => d.label);
  assert.deepEqual(
    [...placed].sort((a, b) => a - b),
    Array.from({ length: 31 }, (_, i) => i + 1)
  );
  // A team's final placement stays inside its bracket.
  discLayout(9, true).forEach((d, i) => {
    assert.equal(Math.floor((d.label - 1) / 8), Math.floor(i / 8));
  });
});

test("a chart's axis always shows zero and every value", () => {
  const [lo, hi] = ratingDomain([-10.2, 10, -0.2]);
  assert.ok(lo < -10.2 && hi > 10);
  const [a, b] = ratingDomain([4, 7.97]);
  assert.ok(a <= 0 && b > 7.97);
  assert.deepEqual(ratingDomain([]), [-1, 1]);
  assert.deepEqual(ticks(-3, 9), [0, 5]);
  assert.deepEqual(ticks(-12, 12), [-10, -5, 0, 5, 10]);
});
