import assert from "node:assert/strict";
import { test } from "node:test";

import {
  chipText,
  closedLine,
  closingWhen,
  closingLine,
  closingState,
  fromInstant,
  nextWake,
  showsClosedCard,
  toInstant
} from "./closing.js";

const CLOSES = "2026-12-09T18:29:00Z";
const EARLY = Date.parse("2026-12-06T04:00:00Z");
const SAME_DAY = Date.parse("2026-12-09T05:00:00Z");

test("no closing time means no state", () => {
  assert.equal(closingState(null), null);
});

test("three days out is soon", () => {
  assert.deepEqual(closingState(CLOSES, EARLY), { state: "soon", daysLeft: 3 });
  assert.equal(closingLine(CLOSES, EARLY), "Closes Wed 9 Dec, 11:59 PM");
  assert.equal(closingWhen(CLOSES), "Wed 9 Dec, 11:59 PM");
  assert.equal(chipText(CLOSES, EARLY), "Closes Wed 9 Dec");
});

test("four or more days out is later", () => {
  const now = Date.parse("2026-12-05T04:00:00Z");
  assert.deepEqual(closingState(CLOSES, now), { state: "later", daysLeft: 4 });
  assert.equal(closingLine(CLOSES, now), "Closes Wed 9 Dec, 11:59 PM");
});

test("same India day is today", () => {
  assert.deepEqual(closingState(CLOSES, SAME_DAY), {
    state: "today",
    daysLeft: 0
  });
  assert.equal(closingLine(CLOSES, SAME_DAY), "Closes tonight at 11:59 PM");
  assert.equal(chipText(CLOSES, SAME_DAY), "Closes tonight");
});

test("an afternoon closing says today", () => {
  const closes = "2026-12-09T11:30:00Z";
  assert.equal(closingLine(closes, SAME_DAY), "Closes today at 5:00 PM");
  assert.equal(chipText(closes, SAME_DAY), "Closes today");
});

test("India day edge: 00:10 IST on the 10th is today though UTC says the 9th", () => {
  const closes = "2026-12-09T19:00:00Z";
  assert.equal(
    closingState(closes, Date.parse("2026-12-09T18:40:00Z")).state,
    "today"
  );
  assert.equal(
    closingState(closes, Date.parse("2026-12-09T05:00:00Z")).state,
    "soon"
  );
});

test("closed from the closing instant on", () => {
  const at = Date.parse(CLOSES);
  assert.equal(closingState(CLOSES, at).state, "closed");
  assert.equal(closingState(CLOSES, at - 1).state, "today");
  assert.equal(chipText(CLOSES, at), "Closed");
});

test("closedLine", () => {
  assert.equal(
    closedLine("2026-12-03T18:29:00Z"),
    "It stopped taking responses on Thu 3 Dec at 11:59 PM."
  );
});

test("toInstant and fromInstant use India time", () => {
  assert.equal(toInstant("2026-12-09", "23:59"), "2026-12-09T23:59:00+05:30");
  assert.deepEqual(fromInstant(CLOSES), { date: "2026-12-09", time: "23:59" });
  assert.deepEqual(fromInstant(null), { date: "", time: "" });
});

test("nextWake is the closing instant or the next India midnight", () => {
  const closes = "2026-12-09T18:29:00Z";
  const morning = Date.parse("2026-12-06T04:30:00Z");
  assert.equal(
    nextWake(closes, morning),
    Date.parse("2026-12-06T18:30:00Z") - morning + 100
  );
  const day = Date.parse("2026-12-09T05:00:00Z");
  assert.equal(nextWake(closes, day), Date.parse(closes) - day + 100);
  assert.equal(nextWake(closes, Date.parse(closes)), null);
  assert.equal(nextWake(closes, Date.parse(closes) + 1), null);
});

test("the closed card never hides a success or a payment in progress", () => {
  const base = { done: false, hasClosed: true, rejected: false, busy: false };
  assert.equal(showsClosedCard(base), true);
  assert.equal(showsClosedCard({ ...base, busy: true }), false);
  assert.equal(showsClosedCard({ ...base, done: true }), false);
  assert.equal(showsClosedCard({ ...base, hasClosed: false }), false);
  assert.equal(
    showsClosedCard({ ...base, hasClosed: false, rejected: true }),
    true
  );
  assert.equal(showsClosedCard({ ...base, rejected: true, busy: true }), true);
  assert.equal(showsClosedCard({ ...base, rejected: true, done: true }), false);
});
