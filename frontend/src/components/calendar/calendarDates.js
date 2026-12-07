import {
  indiaDaysUntil,
  istDay,
  istWallNow,
  liveScore,
  matchDay,
  matchState
} from "../../homeTones.js";

export const GROUPS = [
  "tournaments",
  "deadlines",
  "matches",
  "elections",
  "announcements"
];

const DAY_MS = 864e5;
const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
const MONTH_RE = /^\d{4}-(0[1-9]|1[0-2])$/;

const addDays = (day, n) =>
  new Date(Date.parse(`${day}T00:00:00Z`) + n * DAY_MS)
    .toISOString()
    .slice(0, 10);

const validDay = day =>
  DAY_RE.test(day) &&
  !Number.isNaN(Date.parse(`${day}T00:00:00Z`)) &&
  addDays(day, 0) === day;

const lastOfMonth = month => {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
};

// Weeks start on Monday and include the neighbouring months' days.
export const monthWeeks = month => {
  const first = `${month}-01`;
  const last = lastOfMonth(month);
  const lead = (new Date(`${first}T00:00:00Z`).getUTCDay() + 6) % 7;
  const weeks = [];
  for (let start = addDays(first, -lead); start <= last;) {
    weeks.push(Array.from({ length: 7 }, (_, i) => addDays(start, i)));
    start = addDays(start, 7);
  }
  return weeks;
};

export const fetchWindow = month => ({
  from: addDays(`${month}-01`, -7),
  to: addDays(lastOfMonth(month), 7)
});

const lastDay = item => (item.end ? item.end : item.start);

export const itemDays = item => {
  if (!item.all_day)
    return [item.kind === "match" ? matchDay(item.start) : istDay(item.start)];
  const days = [];
  for (let d = item.start; d <= lastDay(item); d = addDays(d, 1)) days.push(d);
  return days;
};

// India wall-clock "HH:MM:SS" of a timed item.
const wallTime = item =>
  item.kind === "match"
    ? item.start.slice(11, 19)
    : new Date(istWallNow(Date.parse(item.start))).toISOString().slice(11, 19);

const sortKey = item => (item.all_day ? "" : wallTime(item));

const byTime = (a, b) =>
  sortKey(a).localeCompare(sortKey(b)) || a.title.localeCompare(b.title);

const EDGE_NOTES = {
  series_transfer: ["Window opens", "Window closes"],
  election: ["Voting opens", "Voting closes"]
};

// Where an item shows up in a list: every day of a tournament, the first
// and last day of any other long item, one day for the rest.
export const occurrences = item => {
  const days = itemDays(item);
  if (item.kind === "tournament" && days.length > 1)
    return days.map((day, i) => ({
      day,
      note: `Day ${i + 1} of ${days.length}`,
      edge: null
    }));
  const first =
    item.all_day || item.kind === "match" ? days[0] : istDay(item.start);
  const last = item.all_day
    ? days[days.length - 1]
    : item.kind === "match" || !item.end
      ? first
      : istDay(item.end);
  if (first === last) return [{ day: first, note: "", edge: null }];
  const [opens, closes] = EDGE_NOTES[item.kind] ?? ["Starts", "Ends"];
  return [
    { day: first, note: opens, edge: "s" },
    { day: last, note: closes, edge: "e" }
  ];
};

// The time an occurrence falls at: the closing edge of an election is its end.
export const occurrenceTime = (item, edge) =>
  sortKey(edge === "e" && item.end ? { ...item, start: item.end } : item);

export const groupByDay = items => {
  const days = new Map();
  for (const item of items)
    for (const day of itemDays(item)) {
      if (!days.has(day)) days.set(day, []);
      days.get(day).push(item);
    }
  return new Map(
    [...days.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([day, list]) => [day, list.sort(byTime)])
  );
};

// startCol is a 1-based grid column; null when the item misses the week.
export const barSegments = (item, week) => {
  const days = itemDays(item);
  const first = days[0];
  const last = days[days.length - 1];
  if (last < week[0] || first > week[6]) return null;
  const from = Math.max(
    0,
    week.findIndex(d => d >= first)
  );
  const to = last >= week[6] ? 6 : week.findIndex(d => d >= last);
  return {
    startCol: from + 1,
    span: to - from + 1,
    startsHere: first >= week[0],
    endsHere: last <= week[6]
  };
};

// The whole run of days a bar covers: an election's window is timed, so
// widen it to its India days.
const spanOf = item =>
  !item.all_day && item.kind !== "match" && item.end
    ? {
        ...item,
        all_day: true,
        start: istDay(item.start),
        end: istDay(item.end)
      }
    : item;

export const isBar = item =>
  item.kind !== "match" && itemDays(spanOf(item)).length > 1;

// Bars for one week, each in the first lane whose last bar has ended.
export const weekLanes = (items, week) => {
  const bars = items
    .filter(isBar)
    .map(item => ({ item, ...barSegments(spanOf(item), week) }))
    .filter(b => b.startCol)
    .sort(
      (a, b) =>
        a.startCol - b.startCol ||
        b.span - a.span ||
        a.item.title.localeCompare(b.item.title)
    );
  const laneEnds = [];
  return bars.map(bar => {
    let lane = laneEnds.findIndex(end => end < bar.startCol);
    if (lane < 0) lane = laneEnds.length;
    laneEnds[lane] = bar.startCol + bar.span - 1;
    return { ...bar, lane };
  });
};

export const feedLinks = url => {
  const webcal = url.replace(/^https?:/, "webcal:");
  return {
    google:
      "https://calendar.google.com/calendar/r?cid=" +
      encodeURIComponent(webcal),
    apple: webcal,
    outlook:
      "https://outlook.live.com/calendar/0/addfromweb?url=" +
      encodeURIComponent(url),
    copy: url
  };
};

const digits = iso => iso.replace(/[-:]/g, "").replace(/Z$/, "");

const closingBlock = item => {
  if (item.kind !== "form_closes" || item.all_day) return item;
  const end = item.end ?? item.start;
  const start = new Date(Date.parse(end) - 30 * 60000).toISOString();
  return {
    ...item,
    title: `${item.title} closes`,
    start: start.replace(/\.\d+Z$/, "Z"),
    end
  };
};

export const googleEventLink = original => {
  const item = closingBlock(original);
  const params = new URLSearchParams({ action: "TEMPLATE", text: item.title });
  if (item.all_day) {
    params.set(
      "dates",
      `${digits(item.start)}/${digits(addDays(lastDay(item), 1))}`
    );
  } else {
    const wall = item.kind === "match";
    const end = digits(item.end ?? item.start);
    const suffix = wall ? "" : "Z";
    params.set("dates", `${digits(item.start)}${suffix}/${end}${suffix}`);
    if (wall) params.set("ctz", "Asia/Kolkata");
  }
  if (item.location) params.set("location", item.location);
  const origin = globalThis.location?.origin;
  if (origin && item.link) params.set("details", `${origin}${item.link}`);
  return `https://calendar.google.com/calendar/render?${params}`;
};

const one = v => (Array.isArray(v) ? v[0] : v);

export const hasPassed = (iso, now = Date.now()) => Date.parse(iso) <= now;

export const closingCountdown = (iso, now = Date.now()) => {
  if (hasPassed(iso, now)) return "";
  const left = indiaDaysUntil(iso, now);
  if (left === 0) return " · closes today";
  return ` · ${left} ${left === 1 ? "day" : "days"} left`;
};

const currentMonth = () => new Date(istWallNow()).toISOString().slice(0, 7);

const defaultView = isWide => (isWide ? "month" : "list");

export const parseState = (params, isWide) => {
  const month = one(params.month);
  const view = one(params.view);
  const shown = (one(params.show) ?? "")
    .split(",")
    .filter(g => GROUPS.includes(g));
  const mine = one(params.mine);
  const day = one(params.day);
  return {
    month: MONTH_RE.test(month) ? month : currentMonth(),
    view: view === "list" || view === "month" ? view : defaultView(isWide),
    show: new Set(shown.length ? shown : GROUPS),
    mine: mine === "1" ? true : mine === "0" ? false : null,
    day: validDay(day) ? day : null
  };
};

// Pass isWide to drop a view that matches the default.
export const toSearch = (state, isWide) => ({
  month: state.month === currentMonth() ? undefined : state.month,
  view:
    isWide !== undefined && state.view === defaultView(isWide)
      ? undefined
      : state.view,
  show:
    state.show.size === GROUPS.length
      ? undefined
      : GROUPS.filter(g => state.show.has(g)).join(","),
  mine: state.mine === null ? undefined : state.mine ? "1" : "0",
  day: state.day ?? undefined
});

const TIMEZONE = [
  "BEGIN:VTIMEZONE",
  "TZID:Asia/Kolkata",
  "BEGIN:STANDARD",
  "DTSTART:19700101T000000",
  "TZOFFSETFROM:+0530",
  "TZOFFSETTO:+0530",
  "TZNAME:IST",
  "END:STANDARD",
  "END:VTIMEZONE"
];

const icsEscape = text =>
  text
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\r\n|\r|\n/g, "\\n");

const encoder = new TextEncoder();

const icsFold = line => {
  const parts = [];
  let current = "";
  let size = 0;
  for (const char of line) {
    const bytes = encoder.encode(char).length;
    if (size + bytes > (parts.length ? 74 : 75)) {
      parts.push(current);
      current = "";
      size = 0;
    }
    current += char;
    size += bytes;
  }
  parts.push(current);
  return parts.join("\r\n ");
};

const icsMoment = (name, iso, item) => {
  if (item.all_day) return `${name};VALUE=DATE:${digits(iso)}`;
  if (item.kind === "match")
    return `${name};TZID=Asia/Kolkata:${digits(iso).slice(0, 15)}`;
  return `${name}:${digits(iso).slice(0, 15)}Z`;
};

// One event as a calendar file, following server/calendars/ics.py.
export const itemIcs = (original, { origin, stamp }) => {
  const item = closingBlock(original);
  const end = item.all_day
    ? addDays(lastDay(item), 1)
    : (item.end ?? item.start);
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//India Ultimate//Hub//EN",
    "CALSCALE:GREGORIAN",
    "X-WR-TIMEZONE:Asia/Kolkata",
    ...TIMEZONE,
    "BEGIN:VEVENT",
    `UID:${item.uid}@indiaultimate.org`,
    `DTSTAMP:${stamp}`,
    icsMoment("DTSTART", item.start, item),
    icsMoment("DTEND", end, item),
    `SUMMARY:${icsEscape(item.title)}`
  ];
  if (item.location) lines.push(`LOCATION:${icsEscape(item.location)}`);
  if (item.description)
    lines.push(`DESCRIPTION:${icsEscape(item.description)}`);
  lines.push(`URL:${origin}${item.link}`, "END:VEVENT", "END:VCALENDAR");
  return lines.map(line => `${icsFold(line)}\r\n`).join("");
};

export const asMatch = item => ({
  ...item.extra.match,
  time: item.start,
  duration_mins: (Date.parse(item.end) - Date.parse(item.start)) / 60000,
  ...(item.extra.match?.score && {
    score_team_1: item.extra.match.score[0],
    score_team_2: item.extra.match.score[1]
  })
});

export const matchScore = item => {
  const match = asMatch(item);
  const state = matchState(match);
  return state === "final" || (state === "live" && match.stats)
    ? liveScore(match).join("–")
    : undefined;
};
