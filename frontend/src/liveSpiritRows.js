import { spiritAverages } from "./tournamentStats.js";

// The overview's live spirit table: points and games recomputed from matches,
// then ranked by those points (ties by games) so order and rank match what is
// shown. Teams with no counted game go last, in the server's order.
export const liveSpiritRows = (ranking, matches) => {
  const rows = ranking.map(row => {
    const avg = spiritAverages(matches, row.team_id);
    return {
      ...row,
      games: avg.games,
      points: avg.points,
      self_points: avg.self
    };
  });
  const played = rows
    .filter(r => r.games)
    .sort((a, b) => b.points - a.points || b.games - a.games)
    .map((r, i) => ({ ...r, rank: i + 1 }));
  return [...played, ...rows.filter(r => !r.games)];
};
