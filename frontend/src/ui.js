import { tournamentTypeChoices } from "./constants";
import { parseLocalDate, todayIST } from "./utils";

export const table = {
  wrap: "relative overflow-x-auto rounded-2xl border border-gray-200 bg-white",
  table: "w-full text-left text-sm text-gray-700",
  body: "divide-y divide-gray-100",
  rank: "w-14 whitespace-nowrap py-3 pl-4 pr-2 font-display font-bold text-gray-900",
  cell: "px-2 py-3",
  last: "py-3 pl-2 pr-4"
};

export const matchWrap =
  "mb-3 block w-full rounded-lg border bg-white px-3 py-3 shadow-sm md:px-4";

export const backLink = "font-semibold text-field-indigo-500 underline";

export const chip =
  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-bold";

export const chipTone = {
  done: "bg-gray-100 text-gray-600",
  live: "bg-field-marigold-50 text-field-marigold-700",
  upcoming: "bg-field-peacock-50 text-field-peacock-700",
  green: "bg-field-green-50 text-field-green-700",
  indigo: "bg-field-indigo-50 text-field-indigo-500",
  red: "bg-red-50 text-red-700"
};

export const typeChip = "bg-field-indigo-50 text-field-indigo-500";

export const divisionChip = {
  MXD: "bg-field-peacock-50 text-field-peacock-700",
  OPN: "bg-field-indigo-50 text-field-indigo-500",
  WMN: "bg-field-saffron-50 text-field-saffron-700"
};

export const divisionName = Object.fromEntries(
  tournamentTypeChoices.map(c => [c.value, c.label])
);

export const rulesClassMap = {
  a: "font-semibold text-field-indigo-500 underline hover:no-underline",
  p: "mb-3 text-gray-700",
  h1: "mb-3 mt-6 font-display text-xl font-extrabold text-gray-900 first:mt-0",
  h2: "mb-3 mt-6 font-display text-xl font-extrabold text-gray-900 first:mt-0",
  h3: "mb-2 mt-4 font-display text-lg font-bold text-gray-900",
  ol: "mb-3 list-outside list-decimal pl-6 text-gray-700",
  ul: "mb-3 list-outside list-disc pl-6 text-gray-700",
  table: "mb-5 w-full text-left text-sm text-gray-700",
  thead: "bg-gray-50 text-xs uppercase tracking-wider text-gray-600",
  th: "px-4 py-3 font-semibold",
  "tbody tr": "border-b border-gray-100",
  "tbody td": "px-4 py-3"
};

export const podium = {
  1: "bg-field-marigold-500 text-field-indigo-700",
  2: "bg-gray-200 text-gray-900",
  3: "bg-field-saffron-50 text-field-saffron-700"
};

export const selectClass =
  "block h-11 w-full rounded-xl border border-gray-300 bg-white px-3 text-sm text-gray-900 transition duration-150 ease-out hover:border-gray-400 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20 aria-[invalid=true]:border-red-600";

export const isLive = (status, startDate) =>
  status === "LIV" && todayIST() >= parseLocalDate(startDate);

export const fieldClass =
  "block w-full rounded-xl border border-gray-300 bg-white p-3 text-base text-gray-900 placeholder-gray-500 transition duration-150 ease-out hover:border-gray-400 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20 aria-[invalid=true]:border-red-600";

export const fieldLabel = "mb-1.5 block text-sm font-semibold text-gray-900";

export const focusRing =
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2";

export const outlined = `inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-field-indigo-500 px-4 text-sm font-semibold aria-disabled:opacity-50 ${focusRing}`;

// What is wrong with a field, read from the browser's own checks.
export const fieldProblem = (el, label) => {
  if (el.validity.valueMissing) return `${label} is needed.`;
  if (el.validity.typeMismatch)
    return "Enter an email address like name@example.com.";
  return el.validity.valid ? "" : `${label} isn't valid.`;
};

export const describedBy = (id, help, error) =>
  [help && `${id}-help`, error && `${id}-error`].filter(Boolean).join(" ") ||
  undefined;
