// Where a global seed comes from and where it goes next. Pure: callers pass
// the API payloads (pools, swiss rounds, matches). A group's R-th smallest seed
// is its rank-R slot, and a match at (a, b) sends the winner to min(a, b).

const seedsOf = group =>
  Object.keys(group.initial_seeding || {})
    .map(Number)
    .sort((a, b) => a - b);

export const groupsOf = (pools = [], swissRounds = []) => [
  ...pools.map(p => ({ ...p, kind: "Pool" })),
  ...swissRounds.map(s => ({ ...s, kind: "Swiss" }))
];

export const ordinal = n => {
  const tail = n % 100;
  const suffix =
    tail >= 11 && tail <= 13
      ? "th"
      : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${suffix}`;
};

// {group: "Pool A", rank: 1}, or null for a seed no pool or Swiss holds.
export const source = (seed, groups) => {
  for (const group of groups) {
    const index = seedsOf(group).indexOf(Number(seed));
    if (index >= 0)
      return { group: `${group.kind} ${group.name}`, rank: index + 1 };
  }
  return null;
};

const holds = (match, seed) =>
  match.placeholder_seed_1 === seed || match.placeholder_seed_2 === seed;

const firstPlace = bracketName =>
  Number(/^\d+/.exec(bracketName)?.[0] ?? Infinity);

// The next stage populate_fixtures puts the seed in: cross pool round 1, then
// round 2, then bracket or position pool round 1. null when it plays no more.
export const destination = (seed, matches) => {
  const mine = matches.filter(m => holds(m, Number(seed)));
  const cross = [1, 2]
    .map(n => mine.find(m => m.cross_pool && m.sequence_number === n))
    .find(Boolean);
  if (cross) return { stage: "cross", label: "Cross Pool" };
  const next = mine.find(
    m => (m.bracket || m.position_pool) && m.sequence_number === 1
  );
  if (!next) return null;
  if (next.position_pool)
    return {
      stage: "position",
      label: `Position Pool ${next.position_pool.name}`
    };
  const top = Math.min(
    ...matches.filter(m => m.bracket).map(m => firstPlace(m.bracket.name))
  );
  return {
    stage: "bracket",
    top: firstPlace(next.bracket.name) === top,
    label: `Bracket ${next.bracket.name.replace("-", "–")}`
  };
};

// "Finishes here" only means something once a later stage exists.
export const hasLaterStage = matches =>
  matches.some(m => m.bracket || m.cross_pool || m.position_pool);

export const needsOrigin = match =>
  Boolean(match?.bracket || match?.cross_pool || match?.position_pool);

// The match that fed this slot: an earlier round of the same bracket, an
// earlier cross pool round, or (round 1 of a bracket or position pool) the
// cross pool.
export const feeder = (match, seed, matches) => {
  const fed = m => holds(m, seed) && m !== match;
  const pick = list =>
    list.filter(fed).sort((a, b) => b.sequence_number - a.sequence_number)[0];
  if (match.bracket) {
    const same = pick(
      matches.filter(
        m =>
          m.bracket?.id === match.bracket.id &&
          m.sequence_number < match.sequence_number
      )
    );
    if (same) return same;
  }
  if (match.cross_pool)
    return pick(
      matches.filter(
        m => m.cross_pool && m.sequence_number < match.sequence_number
      )
    );
  return pick(matches.filter(m => m.cross_pool));
};

// "W 3v6" / "L 3v6" (long: "Winner of 3v6") for a slot fed by an earlier
// match, else "1st · Pool A" for a slot fed by a pool or Swiss group.
export const origin = (match, teamNo, groups, matches, long = false) => {
  const seed = match?.[`placeholder_seed_${teamNo}`];
  if (!needsOrigin(match) || seed == null) return null;
  const earlier = feeder(match, seed, matches);
  if (earlier) {
    const [a, b] = [earlier.placeholder_seed_1, earlier.placeholder_seed_2];
    const pair = `${a}v${b}`;
    if (long)
      return `${seed === Math.min(a, b) ? "Winner" : "Loser"} of ${pair}`;
    return `${seed === Math.min(a, b) ? "W" : "L"} ${pair}`;
  }
  const from = source(seed, groups);
  return from ? `${ordinal(from.rank)} · ${from.group}` : null;
};

// The group's ranks in runs that share a destination:
// [{first: 1, last: 2, dest: {label: "Bracket 1–4", ...}}, ...].
export const routes = (group, matches) =>
  (hasLaterStage(matches) ? seedsOf(group) : []).reduce((out, seed, index) => {
    const dest = destination(seed, matches);
    const last = out[out.length - 1];
    if (last && last.dest?.label === dest?.label) last.last = index + 1;
    else out.push({ first: index + 1, last: index + 1, dest });
    return out;
  }, []);
