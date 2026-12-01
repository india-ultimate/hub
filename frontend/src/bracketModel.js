// A bracket is a placement bracket: every team plays every round, the winner
// of (a, b) takes position min(a, b) and the loser max(a, b). Pure helpers over
// the /matches payload; callers filter to one bracket first.

const low = m => Math.min(m.placeholder_seed_1, m.placeholder_seed_2);

// [{number, matches}] by round, matches in seed order.
export const roundsOf = matches => {
  const byRound = new Map();
  matches.forEach(m => {
    if (!byRound.has(m.sequence_number)) byRound.set(m.sequence_number, []);
    byRound.get(m.sequence_number).push(m);
  });
  return [...byRound.entries()]
    .sort(([a], [b]) => a - b)
    .map(([number, ms]) => ({
      number,
      matches: [...ms].sort((a, b) => low(a) - low(b))
    }));
};

export const spanOf = matches => {
  const seeds = matches.flatMap(m => [
    m.placeholder_seed_1,
    m.placeholder_seed_2
  ]);
  return { start: Math.min(...seeds), end: Math.max(...seeds) };
};

// Sizes 2, 4, 8 and 16 halve cleanly: round n has size / 2 matches.
export const isClean = matches => {
  const rounds = roundsOf(matches);
  const { start, end } = spanOf(matches);
  const size = end - start + 1;
  return (
    [2, 4, 8, 16].includes(size) &&
    rounds.length === Math.log2(size) &&
    rounds.every(r => r.matches.length === size / 2)
  );
};

// "Final" is the round holding the match between the top two seeds.
export const roundLabel = (rounds, index, start) =>
  rounds[index].matches.some(
    m =>
      low(m) === start &&
      Math.max(m.placeholder_seed_1, m.placeholder_seed_2) === start + 1
  )
    ? "Final"
    : `Round ${index + 1}`;

// Where the loser of a clean-bracket match plays on: "5–8" for the bottom half
// of the sub-bracket the match sits in. null in the last round.
export const loserRange = (match, roundIndex, start, size) => {
  const span = size / 2 ** roundIndex;
  if (span <= 2) return null;
  const from =
    start + Math.floor((low(match) - start) / span) * span + span / 2;
  return `${from}–${from + span / 2 - 1}`;
};

// Position p is settled once the latest match naming seed p is COM.
export const places = matches => {
  const { start, end } = spanOf(matches);
  const ordered = roundsOf(matches).flatMap(r => r.matches);
  return Array.from({ length: end - start + 1 }, (_, i) => {
    const place = start + i;
    const match = ordered
      .filter(
        m => m.placeholder_seed_1 === place || m.placeholder_seed_2 === place
      )
      .pop();
    return { place, final: match?.status === "COM", match };
  });
};

// Rows for the Places list: a settled place on its own, the undecided places
// of one match together.
export const placeRows = matches => {
  const rows = [];
  places(matches).forEach(p => {
    const open = rows.find(r => !p.final && !r.final && r.match === p.match);
    if (open) open.places.push(p.place);
    else rows.push({ places: [p.place], final: p.final, match: p.match });
  });
  return rows;
};

// The round in progress, else the first with an unfinished match, else null
// (the caller shows Places).
export const defaultRound = (rounds, isLive) =>
  rounds.find(r => r.matches.some(isLive))?.number ??
  rounds.find(r => r.matches.some(m => m.status !== "COM"))?.number ??
  null;
