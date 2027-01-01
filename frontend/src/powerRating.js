// Power ratings, the same least-squares fit as server/tournament/power_rating.py:
// every team's rating is its average opponent rating plus its average margin, and
// each group of teams linked by games is centred on zero.

export const powerRatings = (games, teams) => {
  const rows = {};
  for (const team of teams) {
    rows[team] = { opponents: [], margins: [], wins: 0, losses: 0 };
  }
  for (const [team1, team2, score1, score2] of games) {
    rows[team1].opponents.push(team2);
    rows[team2].opponents.push(team1);
    rows[team1].margins.push(score1 - score2);
    rows[team2].margins.push(score2 - score1);
    if (score1 !== score2) {
      rows[score1 > score2 ? team1 : team2].wins += 1;
      rows[score1 > score2 ? team2 : team1].losses += 1;
    }
  }

  const rating = {};
  for (const group of linkedGroups(
    teams,
    games.map(([a, b]) => [a, b])
  )) {
    Object.assign(rating, solveGroup(group, rows));
  }

  const out = {};
  for (const team of teams) {
    const { opponents, margins, wins, losses } = rows[team];
    const played = margins.length;
    const average = values =>
      played ? values.reduce((sum, v) => sum + v, 0) / played : 0;
    out[team] = {
      rating: rating[team],
      avgDiff: average(margins),
      oppRating: average(opponents.map(o => rating[o])),
      played,
      wins,
      losses
    };
  }
  return out;
};

// A rating with its sign: +6.59, −0.37.
// Rounded to `digits` places the way the server rounds: halves away from zero.
// Float noise is snapped off first, at a thousandth of a millionth, so it can't
// tip a half (7.1249999999, or an exact tie the solver returns a hair either
// side); whole millionths keep the rest exact. Mirrors the server's round_half_up.
export const roundHalfUp = (value, digits = 2) => {
  const micro = Math.floor(Number((Math.abs(value) * 1e6).toFixed(3)) + 0.5);
  const scale = 10 ** (6 - digits);
  const rounded = Math.floor((micro + scale / 2) / scale) / 10 ** digits;
  return value < 0 && rounded ? -rounded : rounded;
};

export const signed = (value, digits = 2) => {
  // Round first so a value like -0.001 shows "0.00", not "−0.00".
  const rounded = roundHalfUp(value, digits);
  const text = Math.abs(rounded).toFixed(digits);
  const sign = rounded > 0 ? "+" : rounded < 0 ? "−" : "";
  return `${sign}${text}`;
};

// One team's games with each opponent's rating: Opponent Rating + Score
// Differential is the game's implied rating, and their average is the team's
// Power Rating.
export const gameBreakdown = (team, games, ratings) =>
  games.flatMap(([team1, team2, score1, score2]) => {
    if (team !== team1 && team !== team2) return [];
    const [opponent, scored, conceded] =
      team === team1 ? [team2, score1, score2] : [team1, score2, score1];
    const oppRating = ratings[opponent];
    const diff = scored - conceded;
    return [
      { opponent, scored, conceded, oppRating, diff, implied: oppRating + diff }
    ];
  });

// Teams split into groups linked, directly or through others, by `pairs`.
export const linkedGroups = (teams, pairs) => {
  const opponents = new Map([...teams].map(team => [team, []]));
  for (const [a, b] of pairs) {
    opponents.get(a).push(b);
    opponents.get(b).push(a);
  }
  const seen = new Set();
  const groups = [];
  for (const start of opponents.keys()) {
    if (seen.has(start)) continue;
    seen.add(start);
    const group = [start];
    for (let i = 0; i < group.length; i++) {
      for (const other of opponents.get(group[i])) {
        if (!seen.has(other)) {
          seen.add(other);
          group.push(other);
        }
      }
    }
    groups.push(group);
  }
  return groups;
};

// Normal equations plus a row of ones, which pins the group's ratings to sum to zero.
const solveGroup = (group, rows) => {
  const size = group.length;
  const index = new Map(group.map((team, i) => [team, i]));
  const m = group.map(team => {
    const row = Array(size).fill(1);
    row.push(rows[team].margins.reduce((sum, v) => sum + v, 0));
    return row;
  });
  group.forEach((team, i) => {
    m[i][i] += rows[team].opponents.length;
    for (const other of rows[team].opponents) m[i][index.get(other)] -= 1;
  });
  for (let col = 0; col < size; col++) {
    let pivot = col;
    for (let r = col + 1; r < size; r++) {
      if (Math.abs(m[r][col]) > Math.abs(m[pivot][col])) pivot = r;
    }
    [m[col], m[pivot]] = [m[pivot], m[col]];
    for (let r = 0; r < size; r++) {
      if (r === col || !m[r][col]) continue;
      const factor = m[r][col] / m[col][col];
      for (let c = col; c <= size; c++) m[r][c] -= factor * m[col][c];
    }
  }
  return Object.fromEntries(
    group.map((team, i) => [team, m[i][size] / m[i][i]])
  );
};

// "T4 v T20", "4 vs 20" and "4-20", one per line or comma-separated.
const GAME = /^[a-z]*\s*(\d+)\s*(?:vs?\.?|[-–—])\s*[a-z]*\s*(\d+)$/i;

export const parseFixtures = text => {
  const fixtures = [];
  for (const [i, line] of text.split("\n").entries()) {
    for (const part of line.split(",").map(p => p.trim())) {
      if (!part) continue;
      const game = part.match(GAME);
      if (!game) {
        return {
          error: `Line ${i + 1}: "${part}" is not a game like "4 v 20".`
        };
      }
      fixtures.push([Number(game[1]), Number(game[2])]);
    }
  }
  return { fixtures };
};

export const formatFixtures = fixtures =>
  fixtures.map(([a, b]) => `${a} v ${b}`).join("\n");

// Why a seeding list can't be suggested from, or "" when it can. Checks the raw
// values, since Number() would turn null, "", true or [3] into a seed.
export const seedsError = seeds => {
  if (!Array.isArray(seeds) || seeds.length < 2) {
    return "Enter at least two seeds, like [1,2,3,4].";
  }
  const whole = s =>
    ["number", "string"].includes(typeof s) && /^[1-9]\d*$/.test(`${s}`.trim());
  if (!seeds.every(whole)) {
    return "Seeds must be whole numbers, like [1,2,3,4].";
  }
  if (new Set(seeds.map(Number)).size !== seeds.length) {
    return "Each seed can appear only once.";
  }
  return "";
};

// Rounds of a round robin (circle method), spread evenly through it so each team
// meets opponents from across the seed range. With an odd number of teams, those
// who sat out a round are paired up with each other where they have not met.
export const suggestFixtures = (seeds, gamesPerTeam) => {
  seeds = seeds.map(Number); // the seeding box also accepts ["1", "2"]
  const slots = seeds.length % 2 ? [...seeds, null] : [...seeds];
  const size = slots.length;
  const totalRounds = size - 1;
  // One game each only pairs teams off and leaves no common opponents.
  const count = Math.min(Math.max(gamesPerTeam, 2), totalRounds);
  const spread = Array.from({ length: count }, (_, i) =>
    Math.floor((i * totalRounds) / count)
  );
  const build = rounds => {
    const fixtures = [];
    const resting = [];
    const met = new Set();
    const key = (a, b) => `${Math.min(a, b)}-${Math.max(a, b)}`;
    const add = (a, b) => {
      fixtures.push([Math.min(a, b), Math.max(a, b)]);
      met.add(key(a, b));
    };
    for (const r of rounds) {
      const pairs = [[slots[size - 1], slots[r]]];
      for (let k = 1; k < size / 2; k++) {
        pairs.push([
          slots[(r + k) % totalRounds],
          slots[(r - k + totalRounds) % totalRounds]
        ]);
      }
      for (const [a, b] of pairs) {
        if (a === null || b === null) resting.push(a ?? b);
        else add(a, b);
      }
    }
    while (resting.length > 1) {
      const a = resting.shift();
      const partner = resting.findIndex(b => !met.has(key(a, b)));
      if (partner >= 0) add(a, resting.splice(partner, 1)[0]);
    }
    return fixtures.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  };

  const fixtures = build(spread);
  if (count < 2 || linkedGroups(seeds, fixtures).length === 1) return fixtures;
  // Evenly spaced rounds can share a step and leave groups that never meet. Two
  // consecutive rounds of the circle method always link everyone, so swap the
  // last round for the one after the first.
  return build([...spread.slice(0, -1), spread[0] + 1]);
};

// The server ranks a power pool once its results link every team; until then
// its results are the starting rows, with no ratings.
export const powerRankingPending = pool =>
  pool?.ranking === "PWR" &&
  !Object.values(pool.results ?? {}).every(row => "rating" in row);
