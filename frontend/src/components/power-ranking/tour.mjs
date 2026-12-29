// The Power Ranking tour: its steps, in the format doc's words, and where each of
// the 31 Beach Nationals teams sits in the picture at every step.

export const STAGE = { width: 300, height: 240 };
export const TEAMS = 31;
export const GAMES = 78;
// The team the tour follows, and its five predetermined opponents.
export const FEATURED = 3;
export const OPPONENTS = [0, 9, 15, 22, 28];

export const TOUR_STEPS = [
  {
    id: "phases",
    title: "Two phases",
    body: "31 teams play a Power Ranking Phase, then a Placement Bracket Phase."
  },
  {
    id: "fixtures",
    title: "Up to five games against predetermined opponents",
    body: "Fixtures are generated before the tournament, with a varied set of opponents across different competitive levels."
  },
  {
    id: "points",
    title: "Every point matters.",
    body: "Both winning and losing margins contribute to a team's rating, making every point meaningful regardless of the scoreline."
  },
  {
    id: "opposition",
    title: "Strength of opposition",
    body: "Despite winning by a smaller margin, Team B has delivered a stronger performance relative to its opposition."
  },
  {
    id: "formula",
    title:
      "Power Rating = Average Opponent Rating + Average Score Differential",
    body: "Airbenders One at Open Nationals: one bar per game. The average of a team's implied ratings is its Power Rating: 6.59."
  },
  {
    id: "connected",
    title: "Comparing teams that haven't played each other",
    body: "Suppose Team A beats Team B by four points, and Team B beats Team C by three points. These results suggest a seven-point difference in strength between Team A and Team C."
  },
  {
    id: "simultaneous",
    title: "All team ratings calculated simultaneously",
    body: "Suppose Team A also beats Team C by five points. Every opponent's rating is also dependent on their own performances and opponents, so the final ratings consider all games together."
  },
  {
    id: "wins",
    title: "Wins alone do not determine rankings.",
    body: "Despite winning fewer games, Airbenders One ranked higher than Flight Club because they faced considerably stronger opposition."
  },
  {
    id: "published",
    title: "Published once all Power Ranking Phase games are completed",
    body: "Results from other games can influence your ranking as the estimated strength of your opponents changes. Rankings are provisional until all preliminary games are completed."
  },
  {
    id: "brackets",
    title: "Four brackets",
    body: "1-8: Championship Bracket. 9-16, 17-24 and 25-31: Placement Brackets. The 25th-ranked team gets a bye."
  },
  {
    id: "placements",
    title: "Final placements earned through direct competition",
    body: "Teams play up to three placement games within their brackets. Progression and final tournament placements are determined by the outcomes of these games, not by Power Ranking. Each team plays 7-9 games."
  }
];

export const stepOf = id => TOUR_STEPS.findIndex(s => s.id === id) + 1;

// The doc's Example 3, plus a third game that doesn't quite agree with it:
// [winner, loser, points].
export const TRIANGLE = [
  ["Team A", "Team B", 4],
  ["Team B", "Team C", 3],
  ["Team A", "Team C", 5]
];

// Ratings round by round from zero: each team becomes its Average Opponent
// Rating + Average Score Differential, using the last round's ratings, centred
// around zero. The rounds close in on the least-squares Power Ratings, which is
// what the tour shows; the hub solves for them directly.
export const settle = (games, teams, rounds) => {
  const out = [Object.fromEntries(teams.map(t => [t, 0]))];
  for (let k = 0; k < rounds; k++) {
    const last = out.at(-1);
    const next = {};
    for (const team of teams) {
      const mine = games.flatMap(([a, b, by]) =>
        a === team ? [[b, by]] : b === team ? [[a, -by]] : []
      );
      const avg = values => values.reduce((x, y) => x + y, 0) / values.length;
      next[team] =
        avg(mine.map(([o]) => last[o])) + avg(mine.map(([, d]) => d));
    }
    const mean = teams.reduce((x, t) => x + next[t], 0) / teams.length;
    for (const team of teams) next[team] -= mean;
    out.push(next);
  }
  return out;
};

export const stepFromParam = (value, count) => {
  if (!/^\d+$/.test(`${value ?? ""}`)) return 1;
  return Math.min(Math.max(Number(value), 1), count);
};

// Final placements by place within each bracket: the Power Ranking rank that
// finishes there.
const PLACED = [
  [2, 1, 4, 3, 5, 6, 8, 7],
  [9, 11, 10, 12, 13, 15, 14, 16],
  [17, 18, 20, 19, 22, 21, 23, 24],
  [25, 27, 26, 28, 29, 31, 30]
];
const placeOf = rank => {
  const row = PLACED[Math.floor((rank - 1) / 8)];
  return Math.floor((rank - 1) / 8) * 8 + row.indexOf(rank) + 1;
};

// Before the ranking: a mixed field, 7 across, the followed team in the middle.
const fieldSpot = i => {
  const slot = (13 * i + 9) % TEAMS;
  const row = Math.floor(slot / 7);
  const col = (slot % 7) + (row === 4 ? 2 : 0);
  return { x: 33 + col * 39, y: 28 + row * 46, r: 10 };
};

// After it: one row per bracket, in rank order.
export const rankedSpot = place => ({
  x: 24 + ((place - 1) % 8) * 36,
  y: 44 + Math.floor((place - 1) / 8) * 52,
  r: 12
});

export const discLayout = (step, settled) =>
  Array.from({ length: TEAMS }, (_, i) => {
    const rank = i + 1;
    const field = fieldSpot(i);
    switch (TOUR_STEPS[step - 1]?.id) {
      case "phases":
        return settled
          ? { ...field, opacity: 1, label: "" }
          : { ...field, y: field.y - 16, opacity: 0, label: "" };
      case "fixtures":
        return {
          ...field,
          opacity: i === FEATURED || OPPONENTS.includes(i) ? 1 : 0.3,
          label: ""
        };
      case "published":
        return settled
          ? { ...rankedSpot(rank), opacity: 1, label: rank }
          : { ...field, opacity: 0.3, label: "" };
      case "brackets":
        return { ...rankedSpot(rank), opacity: 1, label: rank };
      case "placements":
        return {
          ...rankedSpot(placeOf(rank)),
          opacity: 1,
          label: placeOf(rank)
        };
      default:
        return { ...field, opacity: 0, label: "" };
    }
  });

// A chart's value axis: zero, every value, and room for the end labels.
export const ratingDomain = values => {
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  if (lo === hi) return [lo - 1, hi + 1];
  const pad = (hi - lo) * 0.22;
  return [lo - pad, hi + pad];
};

export const ticks = (lo, hi) => {
  const span = hi - lo;
  const step = span <= 8 ? 2 : span <= 30 ? 5 : 10;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v + 0); // + 0 turns -0 into 0
  return out;
};
