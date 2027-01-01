/** Team ids A to Z by name, compared exactly as the public standings sort them. */
export const sortByName = (ids, teamsMap) =>
  [...ids].sort((a, b) => (teamsMap[a] ?? "").localeCompare(teamsMap[b] ?? ""));

/** The order with the team at `from` moved to `to`; the same array if `to` is off the end. */
export const moveTeam = (ids, from, to) => {
  if (to < 0 || to >= ids.length || from === to) return ids;
  const moved = ids.slice();
  moved.splice(to, 0, ...moved.splice(from, 1));
  return moved;
};
