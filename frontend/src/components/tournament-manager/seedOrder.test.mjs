import assert from "node:assert/strict";
import test from "node:test";

import { moveTeam, sortByName } from "./seedOrder.mjs";

test("sorts team ids by name, ignoring case, like the public list", () => {
  const names = { 1: "alpha", 2: "Bravo", 3: "Charlie" };
  assert.deepEqual(sortByName([3, 1, 2], names), [1, 2, 3]);
});

test("leaves the given array alone", () => {
  const ids = [2, 1];
  sortByName(ids, { 1: "A", 2: "B" });
  assert.deepEqual(ids, [2, 1]);
});

test("moves one team to a new place and shifts the rest", () => {
  assert.deepEqual(moveTeam([1, 2, 3, 4], 0, 2), [2, 3, 1, 4]);
  assert.deepEqual(moveTeam([1, 2, 3, 4], 3, 2), [1, 2, 4, 3]);
});

test("leaves the order alone for a move past either end", () => {
  const ids = [1, 2, 3];
  assert.equal(moveTeam(ids, 0, -1), ids);
  assert.equal(moveTeam(ids, 2, 3), ids);
});

test("breaks a case-only tie the way the public list does", () => {
  const names = { 1: "alpha", 2: "Alpha" };
  const shown = ["Alpha", "alpha"].sort((a, b) => a.localeCompare(b));
  assert.deepEqual(
    sortByName([2, 1], names).map(id => names[id]),
    shown
  );
});
