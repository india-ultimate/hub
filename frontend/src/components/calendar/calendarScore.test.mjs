import assert from "node:assert/strict";
import { test } from "node:test";

import { istWallNow } from "../../homeTones.js";
import { matchScore } from "./calendarDates.js";

const at = mins => new Date(istWallNow() + mins * 60000).toISOString();
const team = { id: 1, name: "A" };
const item = (match, start = -10) => ({
  start: at(start),
  end: at(start + 60),
  extra: { match: { team_1: team, team_2: team, ...match } }
});
const stats = { status: "SH", score_team_1: 7, score_team_2: 6 };

test("matchScore: a live match with stats shows its running score", () => {
  assert.equal(matchScore(item({ status: "SCH", stats })), "7–6");
});

test("matchScore: a live match without stats has no score", () => {
  assert.equal(matchScore(item({ status: "SCH" })), undefined);
});

test("matchScore: a final match shows its final score", () => {
  assert.equal(
    matchScore(item({ status: "COM", score: [15, 12] }, -300)),
    "15–12"
  );
});

test("matchScore: a match that has not started has no score", () => {
  assert.equal(matchScore(item({ status: "SCH", stats }, 120)), undefined);
});
