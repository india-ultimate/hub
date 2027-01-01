import assert from "node:assert/strict";
import test from "node:test";

import { addend, oppPart, ratingDecimals, shown } from "./formulaColumns.mjs";

test("a value shows signed, or as an en dash before there is one", () => {
  assert.equal(shown(4.79), "+4.79");
  assert.equal(shown(-1.91), "−1.91");
  assert.equal(shown(undefined), "–");
});

test("the second term keeps the operator a plus", () => {
  assert.equal(addend(1.8), "1.80");
  assert.equal(addend(-0.9), "(−0.90)");
  assert.equal(addend(0), "0.00");
  // Rounds to zero: no sign, so no brackets.
  assert.equal(addend(-0.001), "0.00");
  assert.equal(addend(undefined), "–");
});

test("the opponent part is what the rounded sum leaves, so the columns add up", () => {
  // 0.2467 + 1.6667 = 1.9133: rounded apart they'd read 0.25 + 1.67 = 1.91.
  assert.equal(shown(oppPart(0.2467, 5 / 3, 1.9133)), "+0.24");
  assert.equal(shown(oppPart(-1.875, -2, -3.875)), "−1.88");
  assert.equal(oppPart(undefined, undefined, undefined), undefined);
});

test("ratings show 2 decimals, more only where a neighbour rounds the same", () => {
  assert.deepEqual(
    ratingDecimals([7.12, -0.8812, -0.8847, -1.87, undefined]),
    [2, 3, 3, 2, 2]
  );
  // A row tied with the row above at 3 and the row below at 4 shows 4.
  assert.deepEqual(ratingDecimals([0.1231, 0.1234, 0.12341]), [4, 5, 5]);
  // Equal to 6 places: the server calls that a tie, so 6 is the most shown.
  assert.deepEqual(ratingDecimals([0.5, 0.5]), [6, 6]);
  assert.deepEqual(ratingDecimals([]), []);
  // Both read "0.00" at 2 places, signs and all.
  assert.deepEqual(ratingDecimals([0.001, -0.001]), [3, 3]);
});

test("a rating with extra digits keeps its sign and drops a negative zero", () => {
  assert.equal(shown(-0.8812, 4), "−0.8812");
  assert.equal(shown(-0.0000001, 6), "0.000000");
});
