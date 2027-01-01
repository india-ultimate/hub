import assert from "node:assert/strict";
import test from "node:test";

import { sortByName } from "./seedOrder.mjs";

test("sorts team ids by name, ignoring case, like the public list", () => {
  const names = { 1: "alpha", 2: "Bravo", 3: "Charlie" };
  assert.deepEqual(sortByName([3, 1, 2], names), [1, 2, 3]);
});

test("leaves the given array alone", () => {
  const ids = [2, 1];
  sortByName(ids, { 1: "A", 2: "B" });
  assert.deepEqual(ids, [2, 1]);
});
