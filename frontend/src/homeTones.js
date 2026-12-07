export const tint = {
  peacock: "bg-field-peacock-50",
  green: "bg-field-green-50",
  saffron: "bg-field-saffron-50",
  marigold: "bg-field-marigold-50",
  indigo: "bg-field-indigo-50",
  red: "bg-red-50",
  gray: "bg-gray-50"
};

export const ink = {
  peacock: "text-field-peacock-700",
  green: "text-field-green-700",
  saffron: "text-field-saffron-700",
  marigold: "text-field-marigold-700",
  indigo: "text-field-indigo-700",
  red: "text-red-700",
  gray: "text-gray-600"
};

export const plural = (n, one, many) => (n === 1 ? one : many);

const IST = { timeZone: "Asia/Kolkata" };

const asDate = d =>
  typeof d === "string" && d.length === 10
    ? new Date(`${d}T00:00:00+05:30`)
    : new Date(d);

const part = (day, opts) =>
  asDate(day).toLocaleDateString("en-US", {
    ...(day instanceof Date ? {} : IST),
    ...opts
  });

export const shortDate = day =>
  `${part(day, { day: "numeric" })} ${part(day, { month: "short" })}`;

export const dayYear = day =>
  `${shortDate(day)} ${part(day, { year: "numeric" })}`;

export const monthYear = day =>
  `${part(day, { month: "short" })} ${part(day, { year: "numeric" })}`;

// Match times are India wall-clock digits stored as UTC, so "now" is shifted
// the same way and they are formatted with timeZone "UTC".
const IST_OFFSET_MS = 5.5 * 3600e3;

export const istWallNow = (now = Date.now()) => now + IST_OFFSET_MS;

export const matchDay = time => new Date(time).toISOString().slice(0, 10);

export const matchWeekday = time =>
  new Date(time).toLocaleDateString("en-IN", {
    timeZone: "UTC",
    weekday: "short"
  });

export const matchClock = time =>
  new Date(time)
    .toLocaleTimeString("en-IN", {
      timeZone: "UTC",
      hour: "numeric",
      minute: "2-digit",
      hour12: true
    })
    .replace(/\s?(am|pm)/i, (_, p) => ` ${p.toLowerCase()}`);

export const isMatchToday = time => matchDay(time) === matchDay(istWallNow());

export const matchWhen = time =>
  isMatchToday(time)
    ? matchClock(time)
    : `${matchWeekday(time)} ${matchClock(time)}`;

export const matchWhenDay = time => {
  const day = matchDay(time);
  const now = istWallNow();
  const word =
    day === matchDay(now)
      ? "Today"
      : day === matchDay(now + 864e5)
        ? "Tomorrow"
        : matchWeekday(time);
  return `${word} ${matchClock(time)}`;
};

export const liveScore = match =>
  match.stats && match.status !== "COM"
    ? [match.stats.score_team_1, match.stats.score_team_2]
    : [match.score_team_1 ?? 0, match.score_team_2 ?? 0];

const MIN_MS = 60000;

export const matchState = (match, now = istWallNow()) => {
  if (match.status === "COM") return "final";
  if (!match.time || !match.team_1 || !match.team_2 || match.status !== "SCH")
    return "unscheduled";
  const start = new Date(match.time).getTime();
  const slotEnd = start + match.duration_mins * MIN_MS;
  const statsLive = match.stats && match.stats.status !== "COM";
  if (now >= start && now < slotEnd + 30 * MIN_MS) return "live";
  if (statsLive && now >= start - 10 * MIN_MS && now < slotEnd + 90 * MIN_MS)
    return "live";
  return now >= start ? "awaiting" : "scheduled";
};

export const awaitingTooLong = (match, now = istWallNow()) =>
  matchState(match, now) === "awaiting" &&
  now - new Date(match.time) > 180 * MIN_MS;

export const istDay = iso =>
  new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

const dayNumber = iso => Date.parse(`${istDay(iso)}T00:00:00Z`) / 864e5;

export const indiaDaysUntil = (iso, now = Date.now()) =>
  dayNumber(iso) - dayNumber(new Date(now).toISOString());

export const clock = iso =>
  new Date(iso)
    .toLocaleTimeString("en-IN", {
      timeZone: "Asia/Kolkata",
      hour: "numeric",
      minute: "2-digit",
      hour12: true
    })
    .replace(/\s?(am|pm)/i, (_, p) => ` ${p.toLowerCase()}`);

export const dayTime = iso => `${dayYear(iso)}, ${clock(iso)}`;

export const avatarTones = [
  "bg-field-peacock-50 text-field-peacock-700",
  "bg-field-saffron-50 text-field-saffron-700",
  "bg-field-green-50 text-field-green-700",
  "bg-field-marigold-50 text-field-marigold-700",
  "bg-field-indigo-50 text-field-indigo-700"
];

export const initials = name =>
  name
    .split(" ")
    .map(w => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

export const dateRange = (start, end) => {
  const s = shortDate(start);
  const ys = start.slice(0, 4);
  if (!end || end === start) return `${s} ${ys}`;
  const e = shortDate(end);
  const ye = end.slice(0, 4);
  if (ys !== ye) return `${s} ${ys} – ${e} ${ye}`;
  const [sd, sm] = s.split(" ");
  const [, em] = e.split(" ");
  return sm === em ? `${sd}–${e} ${ye}` : `${s} – ${e} ${ye}`;
};
