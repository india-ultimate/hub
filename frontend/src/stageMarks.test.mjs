import assert from "node:assert/strict";
import { test } from "node:test";

import { pickStage, stageStatus } from "./stageMarks.js";

const MIN = 60000;
const at = Date.parse("2026-08-01T10:00:00Z");
const game = (startMin, status = "SCH") => ({
  status,
  time: new Date(at + startMin * MIN).toISOString(),
  duration_mins: 75,
  team_1: { id: 1 },
  team_2: { id: 2 }
});

test("a stage with no games has no mark", () => {
  assert.equal(stageStatus([], at), null);
});

test("a game in its slot makes the stage live, and not before or long after", () => {
  const games = [game(-10)];
  assert.equal(stageStatus(games, at), "live");
  assert.equal(stageStatus(games, at - 20 * MIN), null);
  assert.equal(stageStatus(games, at + 200 * MIN), null);
});

test("the mark moves with the clock it is given", () => {
  const games = [game(0), { ...game(80, "COM") }];
  assert.equal(stageStatus(games, at + 10 * MIN), "live");
  assert.equal(stageStatus([{ ...games[0], status: "COM" }, games[1]], at), "done");
});

test("every game final is done", () => {
  assert.equal(stageStatus([game(-300, "COM"), game(-200, "COM")], at), "done");
});

test("the chosen stage stays while it still has a tab", () => {
  assert.equal(pickStage("pools", ["pools", "final"], "final"), "pools");
});

test("a first pick takes the inferred stage, else the first tab", () => {
  assert.equal(pickStage(null, ["pools", "final"], "final"), "final");
  assert.equal(pickStage(null, ["pools", "final"], "brackets"), "pools");
});

test("a stage whose tab went away falls back to a remaining one", () => {
  assert.equal(pickStage("cross-pool", ["pools"], "cross-pool"), "pools");
  assert.equal(pickStage("cross-pool", [], null), null);
});
