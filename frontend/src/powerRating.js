// Power ratings by least squares over every game, each group of teams linked
// by games centred on zero. At the solution, every team's rating equals its
// average opponent rating plus its average margin.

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
export const signed = (value, digits = 2) => {
  // Round first so a value like -0.001 shows "0.00", not "−0.00".
  const text = Math.abs(value).toFixed(digits);
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${Number(text) === 0 ? "" : sign}${text}`;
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
