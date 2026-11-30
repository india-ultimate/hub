import { dateRange } from "./homeTones";
import { parseLocalDate } from "./utils";

export const ordinal = n => {
  const suffixes = { 1: "st", 2: "nd", 3: "rd" };
  const teen = n % 100 >= 11 && n % 100 <= 13;
  return `${n}${teen ? "th" : (suffixes[n % 10] ?? "th")}`;
};

// A "YYYY-MM-DD" day shown as that same day, wherever the viewer is: read
// as local midnight, so never format it with timeZone "UTC".
export const formatDay = (day, locale, options) =>
  parseLocalDate(day).toLocaleDateString(locale, options);

export const formatDates = (start, end) => dateRange(start, end);
