// One bar per limit the event has. A max of null is no limit, 0 is a real
// one. The number is a cap, never a goal: nothing here reads as "reached
// it, good". Every state is also written in words; colour is a backup.
const row = (label, n, max, min, gender) => {
  if (max == null) return null;
  // A gender allowed none of is left out unless someone is on it.
  if (max === 0 && gender && n === 0) return null;
  const over = n > max;
  const full = n === max && max > 0;
  const short = min != null && n < min;
  const text = over
    ? `${n} on the roster · ${n - max} over`
    : `${n} on the roster${full ? " · limit reached" : ""}`;
  return {
    label: max === 0 ? `No ${label} allowed` : `Up to ${max} ${label}`,
    over,
    full,
    short,
    text: short ? `${text} · at least ${min} needed` : text,
    pct: max === 0 ? (n > 0 ? 100 : 0) : Math.min(n / max, 1) * 100,
    tick: short && max > 0 && min <= max ? (min / max) * 100 : null
  };
};

// A team allowed no players at all gets RosterMeter's "Not eligible" line.
export const rowsOf = m =>
  m.max_total === 0
    ? []
    : [
        row(
          m.max_total === 1 ? "player" : "players",
          m.total,
          m.max_total,
          m.min_total
        ),
        row("male-matching", m.male_matching, m.max_male, m.min_male, true),
        row(
          "female-matching",
          m.female_matching,
          m.max_female,
          m.min_female,
          true
        )
      ].filter(Boolean);

// Whether the bars have anything to show (the text meter covers the rest).
export const hasBars = meter => Boolean(meter) && rowsOf(meter).length > 0;
