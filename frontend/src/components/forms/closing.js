import {
  clock,
  indiaDaysUntil,
  ink,
  istDay,
  shortDate,
  tint
} from "../../homeTones.js";

const DAY_MS = 864e5;

const weekday = iso =>
  new Date(iso).toLocaleDateString("en-US", {
    timeZone: "Asia/Kolkata",
    weekday: "short"
  });

const time = iso => clock(iso).toUpperCase();

const dayLabel = iso => `${weekday(iso)} ${shortDate(istDay(iso))}`;

export const closingState = (closesAt, now = Date.now()) => {
  if (!closesAt) return null;
  if (now >= Date.parse(closesAt)) {
    return { state: "closed", daysLeft: 0 };
  }
  const daysLeft = indiaDaysUntil(closesAt, now);
  const state = daysLeft === 0 ? "today" : daysLeft <= 3 ? "soon" : "later";
  return { state, daysLeft };
};

export const nextWake = (closesAt, now = Date.now()) => {
  const closing = Date.parse(closesAt);
  if (now >= closing) return null;
  const today = istDay(new Date(now).toISOString());
  const midnight = Date.parse(`${today}T00:00:00+05:30`) + DAY_MS;
  return Math.min(closing, midnight) - now + 100;
};

export const showsClosedCard = ({ done, hasClosed, rejected, busy }) =>
  !done && (rejected || (hasClosed && !busy));

export const closingWhen = closesAt =>
  `${dayLabel(closesAt)}, ${time(closesAt)}`;

export const closingLine = (closesAt, now) => {
  const { state } = closingState(closesAt, now);
  if (state !== "today") return `Closes ${closingWhen(closesAt)}`;
  return time(closesAt) === "11:59 PM"
    ? "Closes tonight at 11:59 PM"
    : `Closes today at ${time(closesAt)}`;
};

export const closedLine = closesAt =>
  `It stopped taking responses on ${dayLabel(closesAt)} at ${time(closesAt)}.`;

export const chipText = (closesAt, now) => {
  const { state } = closingState(closesAt, now);
  if (state === "closed") return "Closed";
  if (state === "today") {
    return time(closesAt) === "11:59 PM" ? "Closes tonight" : "Closes today";
  }
  return `Closes ${dayLabel(closesAt)}`;
};

export const toInstant = (date, clockTime) => `${date}T${clockTime}:00+05:30`;

export const fromInstant = iso => {
  if (!iso) return { date: "", time: "" };
  const t = new Date(iso).toLocaleTimeString("en-GB", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit"
  });
  return { date: istDay(iso), time: t };
};

export const closingTone = {
  later: "bg-gray-100 text-gray-700",
  soon: `${tint.marigold} ${ink.marigold}`,
  today: `${tint.saffron} ${ink.saffron}`
};
