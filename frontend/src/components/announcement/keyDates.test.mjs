import assert from "node:assert/strict";
import { test } from "node:test";

import {
  dayLine,
  indiaToday,
  nextIndex,
  nextLine,
  relativeDay
} from "./keyDates.js";

const TODAY = "2026-12-06";

test("relativeDay counts from today in days, weeks and months", () => {
  const cases = {
    "2026-11-30": "Passed",
    "2026-12-06": "Today",
    "2026-12-07": "Tomorrow",
    "2026-12-08": "In 2 days",
    "2026-12-18": "In 12 days",
    "2026-12-19": "In 13 days",
    "2026-12-20": "In 2 weeks",
    "2027-01-26": "In 7 weeks",
    "2027-03-12": "In 3 months",
    "2027-07-09": "In 7 months"
  };
  for (const [day, text] of Object.entries(cases))
    assert.equal(relativeDay(day, TODAY), text, day);
});

test("a gap just past eight weeks reads as two months at least", () => {
  assert.equal(relativeDay("2027-02-07", TODAY), "In 2 months");
});

test("indiaToday is the India date, ahead of UTC in the evening", () => {
  assert.equal(indiaToday(Date.parse("2026-12-06T20:00:00Z")), "2026-12-07");
  assert.equal(indiaToday(Date.parse("2026-12-06T10:00:00Z")), "2026-12-06");
});

test("nextIndex finds the first row that is not past", () => {
  const rows = [
    { date: "2026-12-05" },
    { date: "2026-12-06" },
    { date: "2026-12-09" }
  ];
  assert.equal(nextIndex(rows, TODAY), 1);
  assert.equal(nextIndex(rows, "2026-12-07"), 2);
  assert.equal(nextIndex(rows, "2026-12-10"), -1);
  assert.equal(nextIndex([], TODAY), -1);
});

test("dayLine names the weekday and adds the year when it differs", () => {
  assert.equal(dayLine("2026-12-18", TODAY), "Friday");
  assert.equal(dayLine("2027-01-26", TODAY), "Tuesday, 2027");
});

test("nextLine joins the label and the short date", () => {
  assert.equal(
    nextLine({ date: "2026-12-18", label: "Bid allocations announced" }, TODAY),
    "Next: Bid allocations announced · Fri 18 Dec"
  );
  assert.equal(
    nextLine({ date: "2027-02-01", label: "Fee due" }, TODAY),
    "Next: Fee due · Mon 1 Feb 2027"
  );
});
