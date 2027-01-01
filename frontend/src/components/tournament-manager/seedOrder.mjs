/** Team ids A to Z by name, compared the way the public standings sort them. */
export const sortByName = (ids, teamsMap) =>
  [...ids].sort((a, b) =>
    (teamsMap[a] ?? "").localeCompare(teamsMap[b] ?? "", undefined, {
      sensitivity: "base"
    })
  );
