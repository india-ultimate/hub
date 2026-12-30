import assert from "node:assert/strict";
import test from "node:test";

import { addend, oppPart, shown } from "./formulaColumns.mjs";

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
