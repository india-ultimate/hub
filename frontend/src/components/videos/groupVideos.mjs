// A match's stage, named the way the standings page names it.
export const stageLabel = match => {
  if (match.pool) return `Pool ${match.pool.name}`;
  if (match.cross_pool) return "Cross Pool";
  if (match.bracket) return `Bracket ${match.bracket.name.replace("-", "–")}`;
  if (match.position_pool) return `Position Pool ${match.position_pool.name}`;
  if (match.swiss_round) return `Swiss ${match.swiss_round.name}`;
  return match.name ?? "";
};

/**
 * The Watch page's lists: live streams, then matches by day and stage, then
 * the rest. Days run newest first once the tournament is over (`status` COM).
 */
export const groupVideos = (matches, response, status) => {
  const byId = new Map((matches ?? []).map(m => [m.id, m]));
  const live = (response?.live ?? []).map(video => ({
    video,
    match: byId.get(video.match_id) ?? null
  }));

  const items = (response?.matches ?? [])
    .filter(entry => byId.has(entry.match_id))
    .map(entry => ({ match: byId.get(entry.match_id), videos: entry.videos }))
    // Match times are wall-clock times stored as UTC, so ISO strings sort.
    .sort((a, b) => (a.match.time ?? "~").localeCompare(b.match.time ?? "~"));

  const days = [];
  for (const item of items) {
    const day = item.match.time?.slice(0, 10) ?? null;
    let entry = days.find(d => d.day === day);
    if (!entry) days.push((entry = { day, stages: [] }));
    const stage = stageLabel(item.match);
    let group = entry.stages.find(s => s.stage === stage);
    if (!group) entry.stages.push((group = { stage, items: [] }));
    group.items.push(item);
  }
  if (status === "COM") {
    const dated = days.filter(d => d.day).reverse();
    days.splice(0, dated.length, ...dated);
  }

  return { live, days, more: response?.more ?? [] };
};
