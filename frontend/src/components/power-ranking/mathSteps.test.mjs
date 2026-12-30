import assert from "node:assert/strict";
import test from "node:test";

import { labelNudges, rowBaselines } from "./mathSteps.mjs";

test("rows are as tall as their squares, never under the minimum", () => {
  assert.deepEqual(rowBaselines([0, 16, 48], 76), [88, 122, 188]);
});

test("equal squares give an even pitch", () => {
  const ys = rowBaselines([10, 10, 10], 0);
  assert.deepEqual([ys[1] - ys[0], ys[2] - ys[1]], [30, 30]);
});

test("labels on close discs are pushed apart, centred on their discs", () => {
  // 24 px apart, 40 needed: each label moves 8 away from the other.
  assert.deepEqual(labelNudges([100, 76, 200], 40), [8, -8, 0]);
  assert.deepEqual(labelNudges([10, 90], 40), [0, 0]);
  // A push that crowds the next label pushes that one on too.
  const [d, c, b] = labelNudges([95, 117, 161], 40).map(
    (n, i) => n + [95, 117, 161][i]
  );
  assert.ok(c - d >= 40 - 1e-6 && b - c >= 40 - 1e-6);
});
