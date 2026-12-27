// Per-team numbers from a tournament's matches. Pure.

const sides = (match, teamId) => {
  if (match.team_1?.id === teamId) return [1, 2];
  if (match.team_2?.id === teamId) return [2, 1];
  return null;
};

// W-L-D and goal difference from completed matches. A Swiss bye is not a
// match: it is a 0-0 draw, kept in swissRound.byes.
export const teamRecord = (matches, teamId, byes = 0) => {
  const rec = { w: 0, l: 0, d: byes, gd: 0, played: 0 };
  matches.forEach(match => {
    const side = match.status === "COM" && sides(match, teamId);
    if (!side) return;
    const [mine, theirs] = side.map(n => match[`score_team_${n}`]);
    if (mine == null || theirs == null) return;
    rec.played += 1;
    rec.gd += mine - theirs;
    rec[mine > theirs ? "w" : mine < theirs ? "l" : "d"] += 1;
  });
  return rec;
};

// A game counts for spirit when the opponent's score for the team and the
// team's own score are both in, as update_tournament_spirit_rankings counts.
const counted = (match, side) =>
  match[`spirit_score_team_${side}`] && match[`self_spirit_score_team_${side}`];

// What opponents gave a team, what it gave itself, and the games they come
// from, all from the same matches so the three always agree.
export const spiritAverages = (matches, teamId) => {
  const rows = matches.flatMap(match => {
    const side = sides(match, teamId);
    return side && counted(match, side[0])
      ? [
          [
            Number(match[`spirit_score_team_${side[0]}`].total),
            Number(match[`self_spirit_score_team_${side[0]}`].total)
          ]
        ]
      : [];
  });
  const mean = i => rows.reduce((sum, row) => sum + row[i], 0) / rows.length;
  return rows.length
    ? { games: rows.length, points: mean(0), self: mean(1) }
    : { games: 0, points: null, self: null };
};

// Query options for a public page of a tournament with this status. While it
// is live the server answers from its page cache (#694), so going stale after
// 10 s and refetching on focus is cheap. Otherwise the page's own options, or
// App.js's defaults, hold. Getters, so solid-query sees the status change.
export const createLiveOptions = (status, options = {}) => {
  const { staleTime = 60_000, refetchOnWindowFocus = false } = options;
  const live = () => status() === "LIV";
  return Object.defineProperties(options, {
    staleTime: {
      enumerable: true,
      get: () => (live() ? 10_000 : staleTime)
    },
    refetchOnWindowFocus: {
      enumerable: true,
      get: () => live() || refetchOnWindowFocus
    }
  });
};

// What a live page says once its scores may have stopped updating: offline,
// or the last refetch failed. Null while they're fresh. `updatedAt` is the
// query's dataUpdatedAt, from this device's clock like `now`.
export const staleNotice = ({ online, failed, updatedAt, now }) => {
  if (online && !failed) return null;
  const minutes = Math.floor((now - updatedAt) / 60_000);
  const ago =
    minutes < 1
      ? "just now"
      : minutes < 60
        ? `${minutes} min ago`
        : `${Math.floor(minutes / 60)} hr ago`;
  return {
    reason: online ? "Can't refresh" : "Offline",
    ago: `updated ${ago}`
  };
};
