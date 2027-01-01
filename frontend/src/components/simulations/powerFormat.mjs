// The Power Ranking format as plain functions, so the simulator can play a whole
// tournament in the browser the way the server would: set fixtures ranked by power
// rating, then placement blocks fed by that ranking.
import { linkedGroups, powerRatings, roundHalfUp } from "../../powerRating.js";

// Deterministic random numbers (mulberry32): one seed replays one tournament.
export const randomFrom = seed => {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
};

const shuffled = (items, random) => {
  const out = [...items];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
};

// A game to 13 whose margin is the strength gap plus noise (about 3 points).
export const simulatedScore = (gap, random) => {
  const noise =
    Math.sqrt(-2 * Math.log(1 - random())) *
    Math.cos(2 * Math.PI * random()) *
    3;
  const raw = Math.round(gap + noise) || (gap + noise >= 0 ? 1 : -1);
  const margin = Math.max(-12, Math.min(12, raw));
  return margin > 0 ? [13, 13 - margin] : [13 + margin, 13];
};

// Same order as the server's power pool (rank_by_power): Power Rating, then for an
// exact tie head-to-head (only if every tied pair has met), win percentage,
// strength of schedule, points scored per game, then the lot; a step that splits
// a tied group restarts from head-to-head within each part. The lot is the
// team's place in `teams` unless `lots` is given. `tieBreak` names the step that
// put a team above the one below it.
export const rankPowerPool = (games, teams, lots = {}) => {
  const ratings = powerRatings(games, teams);
  const record = new Map(
    teams.map(team => [team, { gf: 0, ga: 0, won: 0, draws: 0 }])
  );
  for (const [team1, team2, score1, score2] of games) {
    for (const [team, own, other] of [
      [team1, score1, score2],
      [team2, score2, score1]
    ]) {
      const row = record.get(team);
      row.gf += own;
      row.ga += other;
      row.won += own > other ? 1 : own === other ? 0.5 : 0;
      row.draws += own === other ? 1 : 0;
    }
  }
  const exact = value => roundHalfUp(value, 6); // float noise must not split a tie
  const perGame = (team, key) => {
    const { played } = ratings[team];
    return played ? record.get(team)[key] / played : 0;
  };
  const steps = [
    ["win percentage", team => exact(perGame(team, "won"))],
    [
      "strength of schedule",
      team => exact(ratings[team].rating - ratings[team].avgDiff)
    ],
    ["points scored", team => exact(perGame(team, "gf"))]
  ];
  const lot = team => [lots[team] ?? teams.length + 1, teams.indexOf(team)];
  const reasons = {};

  const headToHead = group => {
    const among = games.filter(
      ([a, b]) => a !== b && group.includes(a) && group.includes(b)
    );
    const met = new Set(among.map(([a, b]) => [a, b].sort().join("\u0000")));
    for (const [i, a] of group.entries())
      for (const b of group.slice(i + 1))
        if (!met.has([a, b].sort().join("\u0000"))) return null;
    const share = new Map(group.map(team => [team, [0, 0]]));
    for (const [a, b, x, y] of among)
      for (const [team, own, other] of [
        [a, x, y],
        [b, y, x]
      ]) {
        share.get(team)[0] += own > other ? 1 : own === other ? 0.5 : 0;
        share.get(team)[1] += 1;
      }
    return team => exact(share.get(team)[0] / share.get(team)[1]);
  };

  const split = (group, key, step) => {
    const sorted = [...group].sort((a, b) => key(b) - key(a));
    const parts = [];
    for (const team of sorted) {
      const last = parts.at(-1);
      if (last && key(last[0]) === key(team)) last.push(team);
      else parts.push([team]);
    }
    if (parts.length === 1) return null;
    const ranked = [];
    parts.forEach((part, i) => {
      ranked.push(...settle(part));
      if (i < parts.length - 1) reasons[ranked.at(-1)] = step;
    });
    return ranked;
  };

  const settle = group => {
    if (group.length === 1) return group;
    const h2h = headToHead(group);
    for (const [step, key] of [
      ...(h2h ? [["head-to-head", h2h]] : []),
      ...steps
    ]) {
      const ranked = split(group, key, step);
      if (ranked) return ranked;
    }
    const byLot = [...group].sort((a, b) => {
      const [x, y] = [lot(a), lot(b)];
      return x[0] - y[0] || x[1] - y[1];
    });
    byLot.slice(0, -1).forEach(team => (reasons[team] = "lot"));
    return byLot;
  };

  const rating = team => exact(ratings[team].rating);
  const ranked = [];
  let group = [];
  for (const team of [...teams].sort((a, b) => rating(b) - rating(a))) {
    if (group.length && rating(group[0]) !== rating(team)) {
      ranked.push(...settle(group));
      group = [];
    }
    group.push(team);
  }
  if (group.length) ranked.push(...settle(group));

  return ranked.map((team, i) => ({
    team,
    seed: teams.indexOf(team) + 1,
    ...ratings[team],
    gf: record.get(team).gf,
    ga: record.get(team).ga,
    draws: record.get(team).draws,
    rank: i + 1,
    tieBreak: reasons[team]
  }));
};

// The server's pool order (sort_tied_teams): wins, then for teams still level
// head-to-head wins, head-to-head goal difference, goal difference, head-to-head
// goals scored and goals scored, restarting within any group a criterion splits;
// seed (the order of `teams`) last.
const rankRoundRobin = (teams, games) => {
  const stats = among => {
    const rows = new Map(among.map(team => [team, { w: 0, gd: 0, gf: 0 }]));
    for (const { teams: pair, score } of games) {
      if (!pair.every(team => rows.has(team))) continue;
      pair.forEach((team, side) => {
        const [own, other] = side ? [score[1], score[0]] : score;
        const row = rows.get(team);
        row.w += own > other ? 1 : 0;
        row.gd += own - other;
        row.gf += own;
      });
    }
    return rows;
  };
  const all = stats(teams);
  const split = (group, value) =>
    [...new Set(group.map(value))]
      .sort((a, b) => b - a)
      .map(v => group.filter(team => value(team) === v));
  const restart = group => {
    const h2h = stats(group);
    const criteria = [
      t => h2h.get(t).w,
      t => h2h.get(t).gd,
      t => all.get(t).gd,
      t => h2h.get(t).gf,
      t => all.get(t).gf
    ];
    const splitting = criteria.find(c => new Set(group.map(c)).size > 1);
    if (!splitting) return group;
    return split(group, splitting).flatMap(g =>
      g.length > 1 ? restart(g) : g
    );
  };
  return split(teams, t => all.get(t).w).flatMap(g =>
    g.length > 1 ? restart(g) : g
  );
};

// Plays the placement block for places start..end. `seeding` maps a place to a
// team; `play(teamA, teamB)` returns their score. As on the server, a bracket
// winner takes the higher seed, and a block of 7 gives its top seed a bye while
// the other six play a cross pool into a bracket of 4 and a round robin of 3.
export const playBlock = (seeding, start, end, play) => {
  const out = { ...seeding };
  const games = [];
  // The doc's bracket names; every game in one is a placement game.
  const label = `${start}-${end} ${start === 1 ? "Championship" : "Placement"} Bracket`;

  const match = (seedA, seedB, stage, swaps = true) => {
    const [teamA, teamB] = [out[seedA], out[seedB]];
    const score = play(teamA, teamB);
    if (swaps && score[1] > score[0]) [out[seedA], out[seedB]] = [teamB, teamA];
    games.push({ stage, seeds: [seedA, seedB], teams: [teamA, teamB], score });
  };
  const bracket = (from, to, game) => {
    const size = to - from + 1;
    for (let i = 0; i < size / 2; i++) {
      match(from + i, to - i, `${label}, placement game ${game}`);
    }
    if (size > 2) {
      bracket(from, from + size / 2 - 1, game + 1);
      bracket(from + size / 2, to, game + 1);
    }
  };
  // Each team plays every other: placement games first.. on to its last.
  const roundRobin = (from, to, first) => {
    const last = first + to - from - 1;
    const stage =
      last === first
        ? `${label}, placement game ${first}`
        : `${label}, placement games ${first}-${last}`;
    const seeds = [];
    for (let s = from; s <= to; s++) seeds.push(s);
    const teams = seeds.map(s => out[s]);
    const before = games.length;
    seeds.forEach((a, i) =>
      seeds.slice(i + 1).forEach(b => match(a, b, stage, false))
    );
    rankRoundRobin(teams, games.slice(before)).forEach(
      (team, i) => (out[from + i] = team)
    );
  };

  const size = end - start + 1;
  if (size >= 2 && (size & (size - 1)) === 0) bracket(start, end, 1);
  else if (size === 7) {
    for (let i = 1; i <= 3; i++) {
      match(start + i, end - i + 1, `${label}, placement game 1`);
    }
    bracket(start, start + 3, 2);
    roundRobin(start + 4, end, 2); // the cross pool's losers
  } else if (size > 1) roundRobin(start, end, 1);
  return { seeding: out, games };
};

// Why fixtures for `count` teams can't be played, or "" when they can: the same
// checks the server makes when the pool is created.
export const fixturesProblem = (fixtures, count) => {
  const seeds = [...Array(count).keys()].map(i => i + 1);
  const outside = fixtures.flat().find(seed => seed < 1 || seed > count);
  if (outside !== undefined)
    return `Number ${outside} has no team: there are ${count}.`;
  const idle = seeds.find(seed => !fixtures.flat().includes(seed));
  if (idle) return `Number ${idle} has no games.`;
  if (fixtures.some(([a, b]) => a === b)) return "A team can't play itself.";
  const pairs = fixtures.map(
    ([a, b]) => `${Math.min(a, b)} v ${Math.max(a, b)}`
  );
  const twice = pairs.find((pair, i) => pairs.indexOf(pair) !== i);
  if (twice) return `Fixture ${twice} is listed twice.`;
  const groups = linkedGroups(seeds, fixtures).length;
  if (groups > 1) {
    return `These fixtures split the teams into ${groups} groups that never meet, so their Power Ratings can't be compared.`;
  }
  return "";
};

export const placementBlocks = (count, size = 8) => {
  const blocks = [];
  for (let start = 1; start <= count; start += size) {
    blocks.push([start, Math.min(start + size - 1, count)]);
  }
  return blocks;
};

// One whole test tournament. Teams are listed strongest first and drawn into the
// fixture numbers at random; the top team is about 12 points better than the last.
export const simulateTournament = ({
  teams,
  fixtures,
  seed,
  overrides = {}
}) => {
  const random = randomFrom(seed);
  const count = teams.length;
  const strength = teams.map((_, i) => (-12 * i) / Math.max(count - 1, 1));
  const draw = shuffled([...teams.keys()], random); // draw[n - 1] holds number n
  const games = fixtures.map(([x, y], i) => {
    const pair = [draw[x - 1], draw[y - 1]];
    const simulated = simulatedScore(
      strength[pair[0]] - strength[pair[1]],
      random
    );
    return { seeds: [x, y], teams: pair, score: overrides[i] ?? simulated };
  });
  const table = rankPowerPool(
    games.map(g => [...g.teams, ...g.score]),
    draw
  );

  let seeding = Object.fromEntries(table.map(row => [row.rank, row.team]));
  const play = (a, b) => simulatedScore(strength[a] - strength[b], random);
  const blocks = placementBlocks(count).map(([start, end]) => {
    const block = playBlock(seeding, start, end, play);
    seeding = block.seeding;
    return { start, end, games: block.games };
  });

  const played = Object.fromEntries(teams.map((_, i) => [i, 0]));
  for (const g of [...games, ...blocks.flatMap(b => b.games)]) {
    g.teams.forEach(team => (played[team] += 1));
  }
  const final = [...Array(count).keys()].map(place => seeding[place + 1]);
  return { draw, games, table, blocks, final, played };
};

// Real games, one per line: "Sharks 13-9 Comets", or CSV / tab separated
// "Sharks,13,9,Comets". Teams are seeded in the order they first appear.
export const parseGames = text => {
  const games = [];
  const teams = [];
  const lines = text.split("\n");
  for (const [i, raw] of lines.entries()) {
    const line = raw.trim();
    if (!line) continue;
    const commas = line.split(",");
    const spreadsheet =
      commas.length === 4 &&
      commas.slice(1, 3).every(c => /^\s*\d+\s*$/.test(c));
    const parts = line.includes("\t")
      ? line.split("\t")
      : spreadsheet
        ? commas
        : line.match(/^(.+)\s+(\d+)\s*[-–]\s*(\d+)\s+(.+)$/)?.slice(1);
    const [teamA, scoreA, scoreB, teamB] = (parts ?? []).map(p => p.trim());
    if (
      parts?.length !== 4 ||
      !teamA ||
      !teamB ||
      !/^\d+$/.test(scoreA) ||
      !/^\d+$/.test(scoreB)
    ) {
      return {
        games,
        teams,
        error: `Line ${i + 1}: "${line}" is not a game like "Sharks 13-9 Comets".`
      };
    }
    if (teamA === teamB) {
      return { games, teams, error: `Line ${i + 1}: ${teamA} plays itself.` };
    }
    for (const team of [teamA, teamB])
      if (!teams.includes(team)) teams.push(team);
    games.push([teamA, teamB, Number(scoreA), Number(scoreB)]);
  }
  return { games, teams, error: "" };
};

export const toCsv = rows =>
  rows
    .map(row =>
      row
        .map(cell => {
          const text = String(cell);
          return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
        })
        .join(",")
    )
    .join("\n");

// Beach Nationals 2027 as drawn on the schedule sheet, in slot order.
export const BEACH_2027_FIXTURES = [
  [13, 14],
  [8, 20],
  [21, 22],
  [4, 28],
  [1, 10],
  [23, 25],
  [6, 30],
  [5, 27],
  [17, 24],
  [18, 29],
  [3, 11],
  [2, 19],
  [9, 12],
  [7, 16],
  [4, 8],
  [1, 31],
  [13, 28],
  [22, 26],
  [21, 25],
  [20, 30],
  [6, 15],
  [2, 11],
  [18, 19],
  [24, 27],
  [10, 12],
  [16, 23],
  [3, 9],
  [17, 29],
  [5, 15],
  [7, 17],
  [11, 14],
  [4, 26],
  [23, 24],
  [21, 31],
  [9, 13],
  [12, 28],
  [6, 29],
  [2, 16],
  [3, 18],
  [27, 30],
  [20, 22],
  [19, 25],
  [1, 26],
  [13, 15],
  [17, 31],
  [14, 24],
  [7, 10],
  [5, 8],
  [16, 21],
  [9, 23],
  [25, 30],
  [3, 10],
  [8, 14],
  [7, 20],
  [4, 11],
  [1, 6],
  [15, 22],
  [12, 29],
  [23, 26],
  [13, 19],
  [21, 28],
  [18, 27],
  [2, 5],
  [9, 31],
  [11, 30],
  [22, 24],
  [3, 15],
  [1, 14],
  [4, 7],
  [10, 25],
  [6, 16],
  [27, 28],
  [9, 20],
  [5, 31],
  [18, 26],
  [17, 19],
  [2, 12],
  [8, 29]
];
