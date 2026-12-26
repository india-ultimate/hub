import assert from "node:assert/strict";
import { test } from "node:test";

import { groupVideos, stageLabel, watchLine } from "./groupVideos.mjs";

const video = (id, status = "completed") => ({
  id,
  watch_url: `https://www.youtube.com/watch?v=${id}`,
  title: `Video ${id}`,
  status,
  thumbnail_url: null,
  actual_start: null
});
const match = (id, time, stage = { pool: { name: "A" } }) => ({
  id,
  time,
  team_1: { name: `T${id}a` },
  team_2: { name: `T${id}b` },
  ...stage
});

const day1 = "2026-12-20T09:00:00Z";
const day1Later = "2026-12-20T11:00:00Z";
const day2 = "2026-12-21T09:00:00Z";

test("live videos come first, each with its match", () => {
  const matches = [match(1, day1), match(2, day2)];
  const grouped = groupVideos(matches, {
    live: [{ ...video(10, "live"), match_id: 2 }],
    matches: [{ match_id: 1, videos: [video(11)] }],
    more: []
  });
  assert.deepEqual(
    grouped.live.map(l => [l.video.id, l.match?.id]),
    [[10, 2]]
  );
  assert.deepEqual(grouped.days[0].items[0].match.id, 1);
});

test("a live video without a match keeps a null match", () => {
  const grouped = groupVideos([], {
    live: [{ ...video(10, "live"), match_id: null }],
    matches: [],
    more: []
  });
  assert.equal(grouped.live[0].match, null);
});

test("two videos on one match stay together", () => {
  const grouped = groupVideos([match(1, day1)], {
    live: [],
    matches: [{ match_id: 1, videos: [video(11), video(12)] }],
    more: []
  });
  const [item] = grouped.days[0].items;
  assert.deepEqual(
    item.videos.map(v => v.id),
    [11, 12]
  );
});

test("days run oldest first while the tournament is on", () => {
  const matches = [match(1, day2), match(2, day1)];
  const response = {
    live: [],
    matches: [
      { match_id: 1, videos: [video(11)] },
      { match_id: 2, videos: [video(12)] }
    ],
    more: []
  };
  assert.deepEqual(
    groupVideos(matches, response, "LIV").days.map(d => d.day),
    ["2026-12-20", "2026-12-21"]
  );
  assert.deepEqual(
    groupVideos(matches, response, "COM").days.map(d => d.day),
    ["2026-12-21", "2026-12-20"]
  );
});

test("a day lists its matches in time order, across stages", () => {
  const matches = [
    match(1, day1Later, { cross_pool: { id: 1 } }),
    match(2, day1, { pool: { name: "B" } }),
    match(3, day1Later, { pool: { name: "B" } })
  ];
  const grouped = groupVideos(matches, {
    live: [],
    matches: [1, 2, 3].map(id => ({ match_id: id, videos: [video(id)] })),
    more: []
  });
  assert.deepEqual(
    grouped.days[0].items.map(i => i.match.id),
    [2, 1, 3]
  );
});

test("a match with no time comes after the dated days, finished or not", () => {
  const matches = [match(1, null), match(2, day1), match(3, day2)];
  const response = {
    live: [],
    matches: [1, 2, 3].map(id => ({ match_id: id, videos: [video(id)] })),
    more: []
  };
  assert.deepEqual(
    groupVideos(matches, response, "LIV").days.map(d => d.day),
    ["2026-12-20", "2026-12-21", null]
  );
  assert.deepEqual(
    groupVideos(matches, response, "COM").days.map(d => d.day),
    ["2026-12-21", "2026-12-20", null]
  );
});

test("unlinked videos go to more", () => {
  const grouped = groupVideos([], {
    live: [],
    matches: [],
    more: [video(20, "video")]
  });
  assert.deepEqual(
    grouped.more.map(v => v.id),
    [20]
  );
  assert.deepEqual(grouped.days, []);
});

test("no response yet gives empty lists", () => {
  assert.deepEqual(groupVideos(undefined, undefined), {
    live: [],
    days: [],
    more: []
  });
});

test("stage labels read like the standings", () => {
  assert.equal(stageLabel({ pool: { name: "A" } }), "Pool A");
  assert.equal(stageLabel({ cross_pool: { id: 1 } }), "Cross Pool");
  assert.equal(stageLabel({ bracket: { name: "1-8" } }), "Bracket 1–8");
  assert.equal(stageLabel({ position_pool: { name: "C" } }), "Position Pool C");
  assert.equal(stageLabel({ swiss_round: { name: "A" } }), "Swiss A");
  assert.equal(stageLabel({ name: "Show Match" }), "Show Match");
});

test("the Watch tile counts match videos apart from the rest", () => {
  const twice = { match_id: 2, videos: [video(1)] };
  const matches = [{ match_id: 1, videos: [video(1), video(2)] }, twice];
  assert.equal(watchLine({ live: [video(9, "live")], matches }), "1 live now");
  assert.equal(
    watchLine({ live: [], matches, more: [video(3), video(4)] }),
    "2 match videos"
  );
  assert.equal(
    watchLine({ live: [], matches: [], more: [video(3), video(4)] }),
    "2 videos"
  );
  assert.equal(
    watchLine({ live: [], matches: [], more: [video(3)] }),
    "1 video"
  );
  assert.equal(watchLine({ live: [], matches: [], more: [] }), null);
  assert.equal(watchLine(undefined), null);
});
