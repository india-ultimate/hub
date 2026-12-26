import assert from "node:assert/strict";
import { test } from "node:test";

import { liveSpiritRows } from "./liveSpiritRows.js";

// A completed match where team 1 and team 2 each get `a` / `b` from the other.
const match = (id, [t1, a], [t2, b]) => ({
  id,
  status: "COM",
  team_1: { id: t1 },
  team_2: { id: t2 },
  spirit_score_team_1: { total: a },
  spirit_score_team_2: { total: b },
  self_spirit_score_team_1: { total: 10 },
  self_spirit_score_team_2: { total: 10 }
});

test("live rows follow the recomputed average and are ranked in that order", () => {
  // Server order: 1, 2, 3. Recomputed: team 3 averages highest.
  const ranking = [
    { team_id: 1, rank: 1, points: 9 },
    { team_id: 2, rank: 2, points: 8 },
    { team_id: 3, rank: 3, points: 7 }
  ];
  const matches = [match(1, [1, 0], [3, 12]), match(2, [2, 0], [3, 12])];
  const rows = liveSpiritRows(ranking, matches);
  assert.deepEqual(
    rows.map(r => [r.team_id, r.rank]),
    [
      [3, 1],
      [1, 2],
      [2, 3]
    ]
  );
});

test("equal averages put the team with more games first", () => {
  const ranking = [
    { team_id: 1, rank: 1, points: 0 },
    { team_id: 2, rank: 2, points: 0 }
  ];
  const matches = [
    match(1, [1, 10], [2, 10]),
    match(2, [1, 10], [3, 10]),
    match(3, [2, 10], [4, 10])
  ];
  const rows = liveSpiritRows(
    [{ team_id: 4 }, { team_id: 3 }, ...ranking.reverse()],
    matches
  );
  assert.deepEqual(
    rows.map(r => r.games),
    [2, 2, 1, 1]
  );
});

test("teams with no games stay last and unranked by points", () => {
  const rows = liveSpiritRows(
    [
      { team_id: 5, rank: 1, points: 9 },
      { team_id: 1, rank: 2, points: 8 }
    ],
    [match(1, [1, 0], [2, 10])]
  );
  assert.deepEqual(
    rows.map(r => r.team_id),
    [1, 5]
  );
  assert.equal(rows[1].games, 0);
});
