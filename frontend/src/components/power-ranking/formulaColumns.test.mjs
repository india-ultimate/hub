import assert from "node:assert/strict";
import test from "node:test";

import { addend, shown } from "./formulaColumns.mjs";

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
