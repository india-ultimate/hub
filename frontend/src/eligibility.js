// Shared by the ready-to-play components, which may each export only one
// component (solid-hot-loader keeps just the default export in dev).

export const eligibilityKey = (eventSlug, teamSlug) =>
  teamSlug ? ["eligibility", eventSlug, teamSlug] : ["eligibility", eventSlug];

// What a person still has to do; "needs membership first" is covered by
// the membership item itself.
export const missingLabels = person =>
  person.missing.filter(i => i.state === "missing").map(i => i.label);

export const readySummary = team =>
  `${team.ready} of ${team.total} ready` +
  (team.unpaid ? ` · +${team.unpaid} not paid yet` : "");

export const missingTone =
  "bg-field-saffron-50 text-field-saffron-700 dark:bg-field-saffron-700/30 dark:text-orange-200";
