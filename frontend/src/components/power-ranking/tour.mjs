import { powerRatings } from "../../powerRating.js";

// The Power Ranking tour: its steps, in the format doc's words, and where each of
// the 31 Beach Nationals teams sits in the picture at every step.

export const STAGE = { width: 300, height: 256 };
export const TEAMS = 31;
export const GAMES = 78;
// The team the tour follows, and its five predetermined opponents.
export const FEATURED = 3;
// The top-row opponent sits beside it, so no line runs under other discs there.
export const OPPONENTS = [4, 9, 15, 22, 28];

const FORMAT = "The format";
const MATHS = "Understanding the mathematics";
const PRACTICE = "Power Ranking in practice";
const BRACKETS = "Placement Bracket Phase";

export const TOUR_STEPS = [
  {
    id: "phases",
    chapter: FORMAT,
    title: "Two phases",
    body: "31 teams play a _Power Ranking Phase_, then a _Placement Bracket Phase_."
  },
  {
    id: "fixtures",
    chapter: FORMAT,
    title: "Up to five games against predetermined opponents",
    body: "Fixtures are generated **before the tournament**, with a varied set of opponents across different competitive levels."
  },
  {
    id: "points",
    chapter: FORMAT,
    title: "Every point matters.",
    body: "Team A wins 13–5, so Team A gets [diff:+8] and its opponent gets [diff:−8]. That's the score differential, points scored minus points conceded. Both winning and losing margins contribute to a team's rating, making **every point meaningful** regardless of the scoreline."
  },
  {
    id: "ratings",
    chapter: MATHS,
    title: "Every team can be assigned a numerical rating",
    body: "The rating represents a team's _relative strength_. **The gap between two teams' ratings is the expected score differential** if they play. Team A (+5) would be expected to beat Team B (+2) by 3 points."
  },
  {
    id: "equations",
    chapter: MATHS,
    title: "Every game becomes an equation",
    body: "Every [diff:score differential] should match the [rating:gap between two ratings], so **each game gives one equation**. Here ≈ means “as close as possible”."
  },
  {
    id: "disagree",
    chapter: MATHS,
    title: "Actual results never fit perfectly",
    body: "Team A beats Team B by four points, and Team B beats Team C by three. In isolation, these results suggest a **seven-point** difference in strength between Team A and Team C. Team C beats Team D by two, so Team A should beat Team D by **nine**, not **five**."
  },
  {
    id: "compare",
    chapter: MATHS,
    title: "Compare actual and estimated score differentials",
    body: "Start with ratings that fit the chain exactly: Team\u00a0A\u00a0[rating:+5], Team\u00a0B\u00a0[rating:+1], Team\u00a0C\u00a0[rating:−2], Team\u00a0D\u00a0[rating:−4]. The _difference_ is actual minus estimated, and squared it becomes each game's [miss:square]. Three games come out exact, but Team A v Team D is off by 4: a square of **16**."
  },
  {
    id: "least-squares",
    chapter: MATHS,
    title: "Least-squares regression",
    body: "The algorithm finds the combination of ratings that **minimises the sum of the squared differences** across all games: Team\u00a0A\u00a0[rating:+3.50], Team\u00a0B\u00a0[rating:+0.50], Team\u00a0C\u00a0[rating:−1.50], Team\u00a0D\u00a0[rating:−2.50]. The 4 points get shared out, so every game is off by 1. Four [miss:squares] of 1 make **4**, far less than one square of 16."
  },
  {
    id: "smallest",
    chapter: MATHS,
    title: "No other ratings give a smaller total",
    body: "Nudge any rating and the total goes up. Move Team A from +3.50 to +4.00 or +3.00, and the sum of the squared differences rises from 4.00 to 4.50. **Least squares picks the bottom of that curve.**"
  },
  {
    id: "dots",
    chapter: MATHS,
    title: "How close each game came",
    body: "Each game sits across at its estimated score differential and up at its actual one. **On the dashed line, the ratings got it exactly.** The [miss:red line] is the difference. The standings page has this chart for every game."
  },
  {
    id: "unplayed",
    chapter: MATHS,
    title: "Comparing teams that haven't played each other",
    body: "Power Ranking uses these interconnected results across the entire tournament to establish a common ranking for all teams, **even when they have not directly played each other**. Team A and Team C never met, yet the ratings put Team A **5 points** ahead."
  },
  {
    id: "centred",
    chapter: MATHS,
    title: "Ratings are centred around zero",
    body: "Add 1 to every rating and the gaps don't change, so **only the gaps matter**. That's why the ratings are set to average zero: +3.50\u00a0+\u00a00.50 +\u00a0(−1.50)\u00a0+\u00a0(−2.50)\u00a0=\u00a00. A negative rating does not indicate a penalty."
  },
  {
    id: "intuitive",
    chapter: MATHS,
    title:
      "Power Rating = Average Opponent Rating + Average Score Differential",
    body: "This is another intuitive way to understand the calculation, and the least-squares ratings always add up this way. Team A's opponents average −1.00 and Team A won by 4.50 on average. **[opp:−1.00]\u00a0+\u00a0[diff:4.50]\u00a0=\u00a0[rating:+3.50]**."
  },
  {
    id: "simultaneous",
    chapter: MATHS,
    title: "All team ratings calculated simultaneously",
    body: "Every opponent's rating is also dependent on their own performances and opponents, so the ratings are **solved together**. To watch it, update one team at a time from its opponents' latest ratings and repeat. They settle on the least-squares ratings."
  },
  {
    id: "expectations",
    chapter: MATHS,
    title: "Performance against expectations",
    body: "**Winning by more than the expected margin pushes a rating up.** Team A was expected to beat Team D by 6 and won by 5. Make it 13–6 and Team A rises to [rating:+4.25] while Team D drops to [rating:−3.25]. Team B and Team C shift a little too."
  },
  {
    id: "opposition",
    chapter: MATHS,
    title: "Strength of opposition",
    body: "One game on its own gives an _implied rating_, the opponent's rating plus the score differential. Team A: [opp:−4]\u00a0+\u00a0[diff:8]\u00a0=\u00a0[rating:+4]. Team B: [opp:+3]\u00a0+\u00a0[diff:3]\u00a0=\u00a0[rating:+6]. Despite winning by a smaller margin, Team B has delivered a stronger performance relative to its opposition."
  },
  {
    id: "practice",
    chapter: PRACTICE,
    title: "Airbenders One at Open Nationals",
    body: "We can also see the mathematics in action using Airbenders One as an example. Average its opponents' ratings, average its score differentials, **then add the two**."
  },
  {
    id: "wins",
    chapter: PRACTICE,
    title: "Wins alone do not determine rankings.",
    body: "Despite winning fewer games, Airbenders One ranked higher than Flight Club because they faced **[opp:considerably stronger opposition]**."
  },
  {
    id: "published",
    chapter: BRACKETS,
    title: "Published once all Power Ranking Phase games are completed",
    body: "Results from other games can influence [you:your ranking] as the estimated strength of your opponents changes. Rankings are therefore **provisional** until all preliminary games are completed."
  },
  {
    id: "brackets",
    chapter: BRACKETS,
    title: "Four brackets",
    body: "1–8: **Championship Bracket**. 9–16, 17–24 and 25–31: Placement Brackets. The 25th-ranked team gets a bye."
  },
  {
    id: "placements",
    chapter: BRACKETS,
    title: "Final placements earned through direct competition",
    body: "Teams play up to three placement games within their brackets. Progression and final tournament placements are determined by the outcomes of these games, **not by Power Ranking**. Each team plays up to eight games in all."
  }
];

export const stepOf = id => TOUR_STEPS.findIndex(s => s.id === id) + 1;

// The maths chapter's example: the doc's Example 3 (A beats B by 4, B beats C
// by 3) and two more games that close a loop, so no team plays every other
// and the loop doesn't quite agree with itself.
export const EXAMPLE_TEAMS = ["Team A", "Team B", "Team C", "Team D"];
export const EXAMPLE_GAMES = [
  ["Team A", "Team B", 13, 9],
  ["Team B", "Team C", 13, 10],
  ["Team C", "Team D", 13, 11],
  ["Team A", "Team D", 13, 8]
];
// [winner, loser, points]
export const LOOP = EXAMPLE_GAMES.map(([a, b, x, y]) => [a, b, x - y]);
// The format doc's own example ratings.
export const DOC_RATINGS = { "Team A": 5, "Team B": 2, "Team C": -3 };
// A first try that fits the chain A, B, C, D exactly, and the least-squares
// Power Ratings.
export const GUESS = { "Team A": 5, "Team B": 1, "Team C": -2, "Team D": -4 };
const ratingsOf = games => {
  const rated = powerRatings(games, EXAMPLE_TEAMS);
  return Object.fromEntries(EXAMPLE_TEAMS.map(t => [t, rated[t].rating]));
};
export const BEST = ratingsOf(EXAMPLE_GAMES);
// Had Team A beaten Team D by seven, not five.
export const BIGGER = 3;
export const BIGGER_WIN = EXAMPLE_GAMES.map((game, i) =>
  i === BIGGER ? ["Team A", "Team D", 13, 6] : game
);
export const EXPECTED = ratingsOf(BIGGER_WIN);

// Each game's actual score differential against the one the ratings estimate.
export const residuals = (games, ratings) =>
  games.map(([a, b, x, y]) => {
    const estimated = ratings[a] - ratings[b];
    return { a, b, actual: x - y, estimated, difference: x - y - estimated };
  });
export const sumOfSquares = rows =>
  rows.reduce((total, row) => total + row.difference ** 2, 0);
// Partway from one set of ratings to another.
export const between = (from, to, t) =>
  Object.fromEntries(
    Object.keys(from).map(team => [
      team,
      from[team] + (to[team] - from[team]) * t
    ])
  );

// Ratings pass by pass from zero: one team at a time becomes its Average
// Opponent Rating + Average Score Differential, using the latest ratings, and
// each pass is centred around zero. (Working every team out at once from the
// last pass swings forever on a loop of four.) The passes close in on the
// least-squares Power Ratings, which is what the tour shows; the hub solves
// for them directly.
export const settle = (games, teams, rounds) => {
  const out = [Object.fromEntries(teams.map(t => [t, 0]))];
  for (let k = 0; k < rounds; k++) {
    const next = { ...out.at(-1) };
    for (const team of teams) {
      const mine = games.flatMap(([a, b, by]) =>
        a === team ? [[b, by]] : b === team ? [[a, -by]] : []
      );
      const avg = values => values.reduce((x, y) => x + y, 0) / values.length;
      next[team] =
        avg(mine.map(([o]) => next[o])) + avg(mine.map(([, d]) => d));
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

// Step 1's left panel: the same mixed field, small, beside the brackets.
const phaseSpot = i => {
  const slot = (13 * i + 9) % TEAMS;
  const row = Math.floor(slot / 7);
  const col = (slot % 7) + (row === 4 ? 2 : 0);
  return { x: 20 + col * 18, y: 84 + row * 22, r: 7 };
};

// After it: one row per bracket, in rank order.
export const BYE = 25;
export const rankedSpot = place => ({
  x: 24 + ((place - 1) % 8) * 36,
  y: 44 + Math.floor((place - 1) / 8) * 56,
  r: 12
});

export const discLayout = (step, settled) =>
  Array.from({ length: TEAMS }, (_, i) => {
    const rank = i + 1;
    const field = fieldSpot(i);
    switch (TOUR_STEPS[step - 1]?.id) {
      case "phases": {
        const spot = phaseSpot(i);
        return settled
          ? { ...spot, opacity: 1, label: "" }
          : { ...spot, y: spot.y - 16, opacity: 0, label: "" };
      }
      // One row per competitive level, strongest at the top. The rest are
      // muted with a solid pale fill, not opacity, so no line shows through.
      case "fixtures":
        return {
          ...rankedSpot(rank),
          opacity: 1,
          muted: i !== FEATURED && !OPPONENTS.includes(i),
          label: ""
        };
      case "published":
        return settled
          ? { ...rankedSpot(rank), opacity: 1, label: rank }
          : { ...field, opacity: 0.3, label: "" };
      // 26 to 31 make room for the bye beside 25, the team that gets it.
      case "brackets":
        return {
          ...rankedSpot(rank > BYE ? rank + 1 : rank),
          opacity: 1,
          label: rank
        };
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

// A chart's value axis: zero, every value, and room for the end labels on
// the sides that have them ([left, right]); a side without labels keeps a
// little air.
export const ratingDomain = (values, labelled = [true, true]) => {
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  if (lo === hi) return [lo - 1, hi + 1];
  const pad = (hi - lo) * 0.22;
  let from = lo - (labelled[0] ? pad : pad / 5);
  let to = hi + (labelled[1] ? pad : pad / 5);
  // A bar more than half a tick past zero gets a tick on its side, so the
  // axis never stops at 0 while a bar runs on.
  const step = tickStep(to - from);
  if (lo <= -step / 2 && from > -step) from = -step;
  if (hi >= step / 2 && to < step) to = step;
  return [from, to];
};

const tickStep = span => (span <= 8 ? 2 : span <= 30 ? 5 : 10);
export const ticks = (lo, hi) => {
  const step = tickStep(hi - lo);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v + 0); // + 0 turns -0 into 0
  return out;
};
