// One bar per limit the event has. A max of null is no limit, 0 is a real
// one. The number is a cap, never a goal: nothing here reads as "reached
// it, good". Every state is also written in words; colour is a backup.
const row = (label, n, max, gender) => {
  if (max == null) return null;
  // A gender allowed none of is left out unless someone is on it.
  if (max === 0 && gender && n === 0) return null;
  const over = n > max;
  const full = n === max && max > 0;
  const note = over ? `${n - max} over` : full ? "limit reached" : null;
  return {
    label: max === 0 ? `No ${label} allowed` : `Up to ${max} ${label}`,
    over,
    full,
    // Pieces of the right-hand text; RosterBars joins them with a pause.
    parts: [`${n} on the roster`, ...(note ? [note] : [])],
    pct: max === 0 ? (n > 0 ? 100 : 0) : Math.min(n / max, 1) * 100,
    // The dialog only needs the rows that are at or over their limit.
    tight: over || full,
    gender
  };
};

// A team allowed no players at all gets RosterMeter's "Not eligible" line.
// compact: only the total, plus any matching row at or over its limit.
export const rowsOf = (m, compact) =>
  m.max_total === 0
    ? []
    : [
        row(m.max_total === 1 ? "player" : "players", m.total, m.max_total),
        row("male-matching", m.male_matching, m.max_male, true),
        row("female-matching", m.female_matching, m.max_female, true)
      ]
        .filter(Boolean)
        .filter(r => !compact || !r.gender || r.tight);

// Series minimums are not bars (they would read as a target), so each short
// one is its own line.
export const minimumsOf = m =>
  [
    ["players", m.total, m.min_total],
    ["male-matching", m.male_matching, m.min_male],
    ["female-matching", m.female_matching, m.min_female]
  ]
    .filter(([, n, min]) => min > 0 && n < min)
    .map(([what, , min]) => `This series needs at least ${min} ${what}`);

// Whether the bars have anything to show (the text meter covers the rest).
export const hasBars = meter => Boolean(meter) && rowsOf(meter).length > 0;
