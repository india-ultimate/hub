// One bullet bar per limit the event has. A max of null is no limit, 0 is
// a real one. Every state is also written in words; colour is a backup.
const row = (label, n, max, min) => {
  if (max == null) return null;
  const over = n > max;
  const full = n === max && max > 0;
  const short = min != null && n < min;
  const text =
    max === 0 && n === 0
      ? "0 allowed"
      : over
        ? `${n} of ${max} · ${n - max} over`
        : `${n} of ${max}${full ? " · full" : ""}`;
  return {
    label,
    over,
    full,
    text: short ? `${text} · need ${min}` : text,
    pct: max === 0 ? (n > 0 ? 100 : 0) : Math.min(n / max, 1) * 100,
    tick: short && max > 0 && min <= max ? (min / max) * 100 : null
  };
};

export const rowsOf = m =>
  [
    row("Players", m.total, m.max_total, m.min_total),
    row("Male-matching", m.male_matching, m.max_male, m.min_male),
    row("Female-matching", m.female_matching, m.max_female, m.min_female)
  ].filter(Boolean);

// Whether the bars have anything to show (the text meter covers the rest).
export const hasBars = meter => Boolean(meter) && rowsOf(meter).length > 0;
