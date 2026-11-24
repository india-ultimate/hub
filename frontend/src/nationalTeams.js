const MEDALS = { 1: "Gold", 2: "Silver", 3: "Bronze" };

export const placingLabel = placing => {
  if (!placing) return "—";
  if (MEDALS[placing]) return MEDALS[placing];
  const lastTwo = placing % 100;
  const suffix =
    lastTwo >= 11 && lastTwo <= 13
      ? "th"
      : ({ 1: "st", 2: "nd", 3: "rd" }[placing % 10] ?? "th");
  return `${placing}${suffix}`;
};

export const monthYear = date =>
  new Date(`${date}T00:00:00`).toLocaleDateString("en-IN", {
    month: "short",
    year: "numeric"
  });

export const eventLine = event =>
  [event.location, monthYear(event.start_date)].filter(Boolean).join(" · ");

export const chip =
  "inline-flex items-center rounded-full bg-gray-100 px-2.5 py-1 text-xs font-medium text-gray-800 dark:bg-gray-700 dark:text-gray-200";

export const placingClass = placing =>
  ({
    1: "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200",
    2: "bg-slate-200 text-slate-900 dark:bg-slate-600/50 dark:text-slate-100",
    3: "bg-orange-100 text-orange-900 dark:bg-orange-900/40 dark:text-orange-200"
  })[placing] ??
  "bg-gray-100 text-gray-800 dark:bg-gray-700 dark:text-gray-200";
