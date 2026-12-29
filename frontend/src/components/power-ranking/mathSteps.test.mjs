import assert from "node:assert/strict";
import test from "node:test";

import { rowBaselines } from "./mathSteps.mjs";

test("rows are as tall as their squares, never under the minimum", () => {
  assert.deepEqual(rowBaselines([0, 16, 48], 76), [88, 122, 188]);
});

test("equal squares give an even pitch", () => {
  const ys = rowBaselines([10, 10, 10], 0);
  assert.deepEqual([ys[1] - ys[0], ys[2] - ys[1]], [30, 30]);
});
