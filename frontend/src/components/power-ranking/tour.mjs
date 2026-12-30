import { powerRatings } from "../../powerRating.js";

// The Power Ranking tour: its steps, in the format doc's words, and where each of
// the 31 Beach Nationals teams sits in the picture at every step.

export const STAGE = { width: 300, height: 256 };
export const TEAMS = 31;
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
    body: "Teams play a _Power Ranking Phase_, then a _Placement Bracket Phase_.",
    event: "31 teams."
  },
  {
    id: "fixtures",
    chapter: FORMAT,
    title: "Games against predetermined opponents",
    body: "Fixtures are set **before the tournament**, against opponents from every level. Seeds and past results **don't count** toward the ranking.",
    event: "Up to five games per team."
  },
  {
    id: "points",
    chapter: FORMAT,
    title: "Every point matters",
    body: "Not just who wins, but **by how much**. Win 13–5 and [you:your team] has a [diff:score differential] of 8."
  },
  {
    id: "ratings",
    chapter: MATHS,
    title: "Every team can be assigned a numerical rating",
    body: "A rating represents a team's _relative strength_. Say Team\u00a0A is [rating:+5], Team\u00a0B [rating:+2] and Team\u00a0C [rating:−3]. **The gap between two ratings is the expected score differential**: Team A by 3 over Team B, Team B by 5 over Team C, so Team A by **8** over Team C."
  },
  {
    id: "equations",
    chapter: MATHS,
    title: "Every game becomes an equation",
    body: "Team A beat Team B by 4, so Team A's [rating:rating] should be about [diff:4] above Team B's. **One game, one equation.**"
  },
  {
    id: "disagree",
    chapter: MATHS,
    title: "Results rarely fit perfectly",
    body: "Team A beat Team B by 4, Team B beat Team C by 3, and Team C beat Team D by 2. Add them up and Team A should beat Team D by **9**. But when they played, Team A won by only **5**."
  },
  {
    id: "compare",
    chapter: MATHS,
    title: "Compare actual and estimated score differentials",
    body: "Start with ratings that fit the first three games exactly: Team\u00a0A\u00a0[rating:+5], Team\u00a0B\u00a0[rating:+1], Team\u00a0C\u00a0[rating:−2], Team\u00a0D\u00a0[rating:−4]. Each game's _difference_, actual minus estimated, is squared. Team A v Team D is off by 4, a [miss:square] of **16**."
  },
  {
    id: "least-squares",
    chapter: MATHS,
    title: "Least-squares regression",
    body: "The algorithm finds the combination of ratings that **minimises the sum of the squared differences** across all games: Team\u00a0A\u00a0[rating:+3.50], Team\u00a0B\u00a0[rating:+0.50], Team\u00a0C\u00a0[rating:−1.50], Team\u00a0D\u00a0[rating:−2.50]. The 4-point miss is spread out, 1 per game. Four [miss:squares] of 1 make **4**, far less than one of 16."
  },
  {
    id: "smallest",
    chapter: MATHS,
    title: "No other ratings give a smaller total",
    body: "Move Team A half a point either way and the total rises from 4.00 to 4.50. The same goes for any rating. **Least squares picks the bottom of the curve.**"
  },
  {
    id: "centred",
    chapter: MATHS,
    title: "Ratings are centred around zero",
    body: "Add 1 to every rating and no gap changes: **only the gaps matter**. So ratings are set to average zero. A negative rating isn't a penalty; it just means below the tournament average."
  },
  {
    id: "intuitive",
    chapter: MATHS,
    title: "Another way to read the same ratings",
    body: "**Not a second calculation.** Team A's differences, +1 and −1, cancel out, so its rating is exactly **Average Opponent Rating + Average Score Differential**: **[opp:−1.00]\u00a0+\u00a0[diff:4.50]\u00a0=\u00a0[rating:+3.50]**."
  },
  {
    id: "simultaneous",
    chapter: MATHS,
    title: "All team ratings calculated simultaneously",
    body: "The sum also gives a way to reach the same ratings by hand. Team A's sum needs its opponents' ratings, and theirs need their opponents', so all ratings are **solved together**: update each team in turn and repeat until nothing changes."
  },
  {
    id: "unplayed",
    chapter: MATHS,
    title: "Comparing teams that haven't played each other",
    body: "Team\u00a0A never played Team\u00a0C, but their ratings, [rating:+3.50] and [rating:−1.50], still say **Team\u00a0A by\u00a05**."
  },
  {
    id: "dots",
    chapter: MATHS,
    title: "How close each game came",
    body: "Each dot is a game: estimated score differential across, actual up. **On the dashed line, the estimate was exact**; the [miss:red line] is the difference."
  },
  {
    id: "expectations",
    chapter: MATHS,
    title: "Performance against expectations",
    body: "**Winning by more than the expected margin pushes a rating up.** Team A was expected to beat Team D by 6 and won by 5. Had it been 13–6, Team A would rise to [rating:+4.25] and Team D drop to [rating:−3.25]. Team B and Team C shift a little too."
  },
  {
    id: "opposition",
    chapter: MATHS,
    title: "Strength of opposition",
    body: "One game on its own gives an _implied rating_, the opponent's rating plus the score differential. Team X: [opp:−4]\u00a0+\u00a0[diff:8]\u00a0=\u00a0[rating:+4]. Team Y: [opp:+3]\u00a0+\u00a0[diff:3]\u00a0=\u00a0[rating:+6]. Despite the smaller margin, Team Y did better against its opposition. **A Power Rating averages a team's implied ratings.**"
  },
  {
    id: "practice",
    chapter: PRACTICE,
    title: "Airbenders One at Open Nationals",
    body: "Power Ranking applied to Open Nationals' games, as an illustration, not the official standings. Read Airbenders One's rating as the sum: average its opponents' ratings, average its score differentials, **then add the two**."
  },
  {
    id: "wins",
    chapter: PRACTICE,
    title: "Wins alone do not determine rankings",
    body: "Despite winning fewer games, Airbenders One ranked higher than Flight Club because it faced **[opp:considerably stronger opposition]**. Head-to-head doesn't override either: a team can rank above one it lost to."
  },
  {
    id: "published",
    chapter: BRACKETS,
    title: "Rankings stay provisional until the phase ends",
    body: "[you:Your ranking] appears once results link every team. After that, other games can still move it as your opponents' ratings change. It's **final** once every Power Ranking Phase game is done, and sets the brackets."
  },
  {
    id: "placements",
    chapter: BRACKETS,
    title: "Final placements earned through direct competition",
    body: "Teams play placement games in brackets set by Power Ranking. Final placements are determined by the outcomes of these games, **not by Power Ranking**.",
    event: "Four brackets, up to three placement games per team."
  }
];

export const stepOf = id => TOUR_STEPS.findIndex(s => s.id === id) + 1;

// The maths chapter's example: the doc's Example 3 (A beats B by 4, B beats C
// by 3) and two more games that close a loop, so no team plays every other
// and the loop doesn't quite agree with itself.
export const EXAMPLE_TEAMS = ["Team A", "Team B", "Team C", "Team D"];
// One colour per team, only ever on its disc, so the teams are told apart
// at a glance; numbers keep their own colours (indigo ratings, saffron score
// differentials, red differences). The letter on each disc names it too.
export const TEAM_COLOUR = {
  "Team A": "#7E3AF2",
  "Team B": "#008A17",
  "Team C": "#D61F69",
  "Team D": "#4B5563"
};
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

// Step 1's left box: the same mixed field, 8 across, on the same rows and
// at the same size as the brackets beside it.
const phaseSpot = i => {
  const slot = (13 * i + 9) % TEAMS;
  return {
    x: 21 + (slot % 8) * 15,
    y: 82 + Math.floor(slot / 8) * 30,
    r: 5
  };
};

// After it: one row per bracket, in rank order.
export const rankedSpot = place => ({
  x: 24 + ((place - 1) % 8) * 36,
  y: 44 + Math.floor((place - 1) / 8) * 56,
  r: 12
});

// While the phase runs: no ranking until results link every team, then a
// provisional one near the final order, closer with every game.
export const LINKED_AT = 0.25;
const provisionalRanks = progress => {
  const round = progress < 0.5 ? 1 : progress < 0.75 ? 2 : 3;
  const reach = [4, 2, 1][round - 1]; // places a team can sit from its final rank
  const key = i => i + (((i * 7 + round * 11) % (2 * reach + 1)) - reach);
  const order = Array.from({ length: TEAMS }, (_, i) => i).sort(
    (a, b) => key(a) - key(b) || a - b
  );
  const ranks = [];
  order.forEach((team, place) => (ranks[team] = place + 1));
  return ranks;
};

export const discLayout = (step, settled, progress = settled ? 1 : 0) =>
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
      case "published": {
        if (settled) return { ...rankedSpot(rank), opacity: 1, label: rank };
        if (progress < LINKED_AT) return { ...field, opacity: 0.6, label: "" };
        const now = provisionalRanks(progress)[i];
        return { ...rankedSpot(now), opacity: 0.75, label: now };
      }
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
