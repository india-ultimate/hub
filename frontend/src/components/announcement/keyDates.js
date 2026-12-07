import { istDay } from "../../homeTones.js";

const DAY_MS = 864e5;

const utc = day => new Date(`${day}T00:00:00Z`);

const fmt = (day, options) =>
  utc(day).toLocaleDateString("en-US", { timeZone: "UTC", ...options });

export const indiaToday = (now = Date.now()) => istDay(new Date(now));

export const relativeDay = (day, today) => {
  const days = Math.round((utc(day) - utc(today)) / DAY_MS);
  if (days < 0) return "Passed";
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  if (days < 14) return `In ${days} days`;
  if (days < 63) return `In ${Math.floor(days / 7)} weeks`;
  return `In ${Math.max(2, Math.round(days / 30.4))} months`;
};

export const nextIndex = (rows, today) =>
  rows.findIndex(row => row.date >= today);

export const dayLine = (day, today) => {
  const weekday = fmt(day, { weekday: "long" });
  return day.slice(0, 4) === today.slice(0, 4)
    ? weekday
    : `${weekday}, ${day.slice(0, 4)}`;
};

export const nextLine = (row, today = indiaToday()) => {
  const year =
    row.date.slice(0, 4) === today.slice(0, 4)
      ? ""
      : ` ${row.date.slice(0, 4)}`;
  return `Next: ${row.label} · ${fmt(row.date, { weekday: "short" })} ${fmt(row.date, { day: "numeric" })} ${fmt(row.date, { month: "short" })}${year}`;
};
