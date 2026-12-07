import assert from "node:assert/strict";
import { test } from "node:test";

import {
  barSegments,
  closingCountdown,
  feedLinks,
  fetchWindow,
  googleEventLink,
  groupByDay,
  hasPassed,
  itemDays,
  itemIcs,
  monthWeeks,
  occurrences,
  parseState,
  toSearch,
  weekLanes
} from "./calendarDates.js";

const item = over => ({
  uid: "x",
  kind: "tournament",
  title: "T",
  start: "2026-12-01",
  end: null,
  all_day: true,
  link: "/t",
  mine: false,
  location: "",
  extra: {},
  ...over
});

test("monthWeeks starts on Monday and pads with neighbours", () => {
  const dec = monthWeeks("2026-12");
  assert.equal(dec[0][0], "2026-11-30");
  assert.equal(dec.at(-1)[6], "2027-01-03");
  const nov = monthWeeks("2026-11");
  assert.equal(nov[0][0], "2026-10-26");
  assert.equal(nov.length, 6);
  const feb = monthWeeks("2027-02");
  assert.equal(feb.length, 4);
  assert.equal(feb[0][0], "2027-02-01");
  assert.equal(feb[3][6], "2027-02-28");
  assert.equal(monthWeeks("2026-06")[0][0], "2026-06-01");
  assert.ok(monthWeeks("2026-02").every(w => w.length === 7));
});

test("fetchWindow adds a week each side", () => {
  assert.deepEqual(fetchWindow("2026-12"), {
    from: "2026-11-24",
    to: "2027-01-07"
  });
});

test("itemDays", () => {
  assert.deepEqual(itemDays(item({ start: "2026-11-29", end: "2026-12-01" })), [
    "2026-11-29",
    "2026-11-30",
    "2026-12-01"
  ]);
  assert.deepEqual(
    itemDays(
      item({
        kind: "match",
        all_day: false,
        start: "2026-12-05T23:30:00Z",
        end: "2026-12-06T00:15:00Z"
      })
    ),
    ["2026-12-05"]
  );
  assert.deepEqual(
    itemDays(
      item({ kind: "election", all_day: false, start: "2026-12-04T20:00:00Z" })
    ),
    ["2026-12-05"]
  );
  assert.deepEqual(itemDays(item({ start: "2026-12-04" })), ["2026-12-04"]);
});

test("groupByDay puts all-day first, then by time", () => {
  const m = (title, start) =>
    item({ kind: "match", all_day: false, title, start, end: start });
  const grouped = groupByDay([
    m("late", "2026-12-05T15:00:00Z"),
    item({ title: "deadline", start: "2026-12-05" }),
    m("early", "2026-12-05T09:00:00Z"),
    item({ title: "before", start: "2026-12-04" })
  ]);
  assert.deepEqual([...grouped.keys()], ["2026-12-04", "2026-12-05"]);
  assert.deepEqual(
    grouped.get("2026-12-05").map(i => i.title),
    ["deadline", "early", "late"]
  );
});

test("barSegments clips at both week edges", () => {
  const week = monthWeeks("2026-12")[1];
  assert.deepEqual(
    barSegments(item({ start: "2026-12-02", end: "2026-12-09" }), week),
    { startCol: 1, span: 3, startsHere: false, endsHere: true }
  );
  assert.deepEqual(
    barSegments(item({ start: "2026-11-01", end: "2026-12-30" }), week),
    { startCol: 1, span: 7, startsHere: false, endsHere: false }
  );
  assert.deepEqual(
    barSegments(item({ start: "2026-12-09", end: "2026-12-20" }), week),
    { startCol: 3, span: 5, startsHere: true, endsHere: false }
  );
  assert.equal(barSegments(item({ start: "2026-12-20" }), week), null);
  assert.deepEqual(
    barSegments(
      item({ kind: "match", all_day: false, start: "2026-12-13T10:00:00Z" }),
      week
    ),
    { startCol: 7, span: 1, startsHere: true, endsHere: true }
  );
});

test("parseState falls back to defaults on garbage", () => {
  const bad = parseState(
    { month: "abc", view: "x", show: "bogus", mine: "?", day: "2026-02-31" },
    false
  );
  assert.match(bad.month, /^\d{4}-\d{2}$/);
  assert.equal(bad.view, "list");
  assert.deepEqual(
    [...bad.show],
    ["tournaments", "deadlines", "matches", "elections", "announcements"]
  );
  assert.equal(bad.mine, null);
  assert.equal(bad.day, null);
  assert.equal(parseState({}, true).view, "month");
});

test("parseState and toSearch round-trip", () => {
  const params = {
    month: "2031-03",
    view: "list",
    show: "deadlines,matches",
    mine: "0",
    day: "2031-03-04"
  };
  const state = parseState(params, true);
  assert.equal(state.mine, false);
  assert.deepEqual(toSearch(state, true), params);
  assert.deepEqual(toSearch(parseState({}, true), true), {
    month: undefined,
    view: undefined,
    show: undefined,
    mine: undefined,
    day: undefined
  });
});

test("feedLinks", () => {
  const url = "https://hub.example/api/calendar/feeds/me/abc.ics";
  const webcal = "webcal://hub.example/api/calendar/feeds/me/abc.ics";
  assert.deepEqual(feedLinks(url), {
    google:
      "https://calendar.google.com/calendar/r?cid=" +
      encodeURIComponent(webcal),
    apple: webcal,
    outlook:
      "https://outlook.live.com/calendar/0/addfromweb?url=" +
      encodeURIComponent(url),
    copy: url
  });
});

test("googleEventLink", () => {
  const allDay = new URL(
    googleEventLink(item({ start: "2026-11-29", end: "2026-12-01" }))
  ).searchParams;
  assert.equal(allDay.get("dates"), "20261129/20261202");
  const match = new URL(
    googleEventLink(
      item({
        kind: "match",
        all_day: false,
        start: "2026-12-05T09:00:00Z",
        end: "2026-12-05T10:00:00Z"
      })
    )
  ).searchParams;
  assert.equal(match.get("dates"), "20261205T090000/20261205T100000");
  assert.equal(match.get("ctz"), "Asia/Kolkata");
});

const closing = {
  kind: "form_closes",
  title: "Trials form",
  all_day: false,
  start: "2026-12-09T18:29:00Z",
  end: "2026-12-09T18:29:00Z"
};

test("a form closing is a 30 minute block ending at the closing time", () => {
  const google = new URL(googleEventLink(item(closing))).searchParams;
  assert.equal(google.get("text"), "Trials form closes");
  assert.equal(google.get("dates"), "20261209T175900Z/20261209T182900Z");
  const text = ics(closing);
  assert.match(text, /DTSTART:20261209T175900Z\r\n/);
  assert.match(text, /DTEND:20261209T182900Z\r\n/);
  assert.match(text, /SUMMARY:Trials form closes\r\n/);
});

test("occurrences: tournaments daily, long items at their edges", () => {
  const tour = occurrences(
    item({ kind: "tournament", start: "2026-12-04", end: "2026-12-06" })
  );
  assert.deepEqual(
    tour.map(o => [o.day, o.note]),
    [
      ["2026-12-04", "Day 1 of 3"],
      ["2026-12-05", "Day 2 of 3"],
      ["2026-12-06", "Day 3 of 3"]
    ]
  );
  const series = occurrences(
    item({ kind: "series", start: "2026-12-26", end: "2027-01-31" })
  );
  assert.deepEqual(
    series.map(o => [o.day, o.note, o.edge]),
    [
      ["2026-12-26", "Starts", "s"],
      ["2027-01-31", "Ends", "e"]
    ]
  );
  assert.deepEqual(occurrences(item({ start: "2026-12-04" })), [
    { day: "2026-12-04", note: "", edge: null }
  ]);
});

test("occurrences: an election opens and closes on India days", () => {
  const election = occurrences(
    item({
      kind: "election",
      all_day: false,
      start: "2026-12-04T20:00:00Z",
      end: "2026-12-08T12:00:00Z"
    })
  );
  assert.deepEqual(
    election.map(o => [o.day, o.note, o.edge]),
    [
      ["2026-12-05", "Voting opens", "s"],
      ["2026-12-08", "Voting closes", "e"]
    ]
  );
});

test("weekLanes stacks overlapping bars and reuses freed lanes", () => {
  const week = monthWeeks("2026-12")[0];
  const a = item({ title: "A", start: "2026-11-30", end: "2026-12-02" });
  const b = item({ title: "B", start: "2026-12-01", end: "2026-12-03" });
  const c = item({ title: "C", start: "2026-12-04", end: "2026-12-05" });
  const lanes = weekLanes([c, b, a], week);
  const by = t => lanes.find(l => l.item.title === t);
  assert.deepEqual([by("A").lane, by("B").lane, by("C").lane], [0, 1, 0]);
  assert.equal(by("C").startCol, 5);
});

test("weekLanes clips a bar that began in an earlier week", () => {
  const week = monthWeeks("2026-12")[0];
  const t = item({ start: "2026-11-29", end: "2026-12-01" });
  const [bar] = weekLanes([t], week);
  assert.equal(bar.startCol, 1);
  assert.equal(bar.span, 2);
  assert.equal(bar.startsHere, false);
  assert.equal(bar.endsHere, true);
});

test("weekLanes skips matches, single days and other weeks", () => {
  const week = monthWeeks("2026-12")[0];
  const later = item({ start: "2026-12-10", end: "2026-12-12" });
  const one = item({ start: "2026-12-01", end: "2026-12-01" });
  const match = item({
    kind: "match",
    all_day: false,
    start: "2026-12-01T09:00:00Z",
    end: "2026-12-01T10:00:00Z"
  });
  assert.deepEqual(weekLanes([later, one, match], week), []);
});

test("weekLanes puts a bar that starts where another ends in the next lane", () => {
  const week = monthWeeks("2026-12")[0];
  const a = item({ title: "A", start: "2026-12-01", end: "2026-12-03" });
  const b = item({ title: "B", start: "2026-12-03", end: "2026-12-05" });
  const lanes = weekLanes([b, a], week);
  assert.deepEqual(
    lanes.map(l => [l.item.title, l.lane]),
    [
      ["A", 0],
      ["B", 1]
    ]
  );
});

const ics = (over, stamp = "20261204T000000Z") =>
  itemIcs(item({ uid: "u-1", ...over }), { origin: "https://h.test", stamp });

test("itemIcs: all-day multi-day item has an exclusive end", () => {
  const text = ics({ start: "2026-12-03", end: "2026-12-05", title: "Open" });
  assert.match(text, /DTSTART;VALUE=DATE:20261203\r\n/);
  assert.match(text, /DTEND;VALUE=DATE:20261206\r\n/);
  assert.match(text, /UID:u-1@indiaultimate\.org\r\n/);
  assert.match(text, /URL:https:\/\/h\.test\/t\r\n/);
  assert.match(text, /PRODID:-\/\/India Ultimate\/\/Hub\/\/EN/);
});

test("itemIcs: a 23:30 match keeps its digits in Asia/Kolkata", () => {
  const text = ics({
    kind: "match",
    all_day: false,
    start: "2026-12-04T23:30:00Z",
    end: "2026-12-05T00:45:00Z"
  });
  assert.match(text, /DTSTART;TZID=Asia\/Kolkata:20261204T233000\r\n/);
  assert.match(text, /DTEND;TZID=Asia\/Kolkata:20261205T004500\r\n/);
  assert.match(text, /BEGIN:VTIMEZONE/);
});

test("itemIcs: an election is in UTC", () => {
  const text = ics({
    kind: "election",
    all_day: false,
    start: "2026-12-07T04:00:00Z",
    end: "2026-12-12T04:00:00Z"
  });
  assert.match(text, /DTSTART:20261207T040000Z\r\n/);
  assert.match(text, /DTEND:20261212T040000Z\r\n/);
});

test("itemIcs escapes text and folds long lines, all CRLF", () => {
  const text = ics({ title: "A,B;C\\D\nE", location: "x" });
  assert.ok(text.includes("SUMMARY:A\\,B\\;C\\\\D\\nE\r\n"));
  const long = ics({ title: "é".repeat(80) });
  const lines = long.split("\r\n");
  assert.ok(lines.every(l => new TextEncoder().encode(l).length <= 75));
  assert.ok(lines.some(l => l.startsWith(" ")));
  assert.ok(!/[^\r]\n/.test(long));
  assert.ok(long.endsWith("END:VCALENDAR\r\n"));
});

test("itemIcs: a description is escaped and folded", () => {
  const text = ics({ description: `League, ${"x".repeat(80)}` });
  assert.ok(text.includes("DESCRIPTION:League\\, xxx"));
  assert.ok(
    text.split("\r\n").every(l => new TextEncoder().encode(l).length <= 75)
  );
  assert.ok(!ics({ description: null }).includes("DESCRIPTION"));
});

test("parseState and toSearch round-trip the announcements group", () => {
  for (const show of ["announcements", "deadlines,announcements"]) {
    const state = parseState({ show }, true);
    assert.deepEqual([...state.show], show.split(","));
    assert.equal(toSearch(state, true).show, show);
  }
});

test("occurrences: a form closing at 00:30 IST is on the India day", () => {
  const [o] = occurrences(
    item({
      kind: "form_closes",
      all_day: false,
      start: "2026-12-09T19:00:00Z",
      end: "2026-12-09T19:00:00Z"
    })
  );
  assert.equal(o.day, "2026-12-10");
});

test("closingCountdown counts whole India days to the closing day", () => {
  const now = Date.parse("2026-12-06T04:30:00Z");
  const at = iso => closingCountdown(iso, now);
  assert.equal(at("2026-12-09T18:29:00Z"), " · 3 days left");
  assert.equal(at("2026-12-07T10:00:00Z"), " · 1 day left");
  assert.equal(at("2026-12-06T18:29:00Z"), " · closes today");
});

test("a closing that has passed has no countdown, even earlier today", () => {
  const now = Date.parse("2026-12-06T12:00:00Z");
  assert.equal(closingCountdown("2026-12-06T10:00:00Z", now), "");
  assert.equal(closingCountdown("2026-12-06T12:00:00Z", now), "");
  assert.equal(closingCountdown("2026-12-05T10:00:00Z", now), "");
  assert.equal(hasPassed("2026-12-06T10:00:00Z", now), true);
  assert.equal(hasPassed("2026-12-06T12:00:01Z", now), false);
});
