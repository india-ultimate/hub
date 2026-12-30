import assert from "node:assert/strict";
import test from "node:test";

import { powerRatings } from "../../powerRating.js";
import { fitLayout, placeLabels } from "./fitChart.mjs";
import { OPEN_NATIONALS_GAMES } from "./nationals2026.mjs";

const PLOT = { left: 44, right: 292, top: 12, bottom: 260 };
const box = l => {
  const half = (l.height ?? 12) / 2;
  return { x0: l.x0, x1: l.x0 + l.width, y0: l.cy - half, y1: l.cy + half };
};
const overlap = (a, b) =>
  a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

test("labels on dots at the same height do not cover each other", () => {
  // Airbenders One: +4 against Blitzkrieg and against Air Traffic Control.
  const dots = [
    { x: 160, y: 171 },
    { x: 157, y: 171 }
  ];
  const labels = placeLabels(
    dots,
    [
      { ...dots[0], width: 67 },
      { ...dots[1], width: 123 }
    ],
    PLOT
  );
  assert.equal(overlap(box(labels[0]), box(labels[1])), false);
  for (const l of labels) {
    for (const d of dots)
      assert.equal(
        overlap(box(l), { x0: d.x - 7, x1: d.x + 7, y0: d.y - 7, y1: d.y + 7 }),
        false
      );
  }
});

test("a label too wide for either side stays inside the plot", () => {
  const [label] = placeLabels(
    [{ x: 168, y: 100 }],
    [{ x: 168, y: 100, width: 240 }],
    PLOT
  );
  assert.ok(label.x0 >= PLOT.left);
  assert.ok(label.x0 + 240 <= PLOT.right);
});

test("every team's labels stay apart, off its own dots and inside the plot", () => {
  const teams = [...new Set(OPEN_NATIONALS_GAMES.flatMap(([a, b]) => [a, b]))];
  const rated = powerRatings(OPEN_NATIONALS_GAMES, teams);
  const ratings = Object.fromEntries(teams.map(t => [t, rated[t].rating]));
  for (const team of teams) {
    const { placed, labelled, perfectFit } = fitLayout(
      OPEN_NATIONALS_GAMES,
      ratings,
      team,
      t => t
    );
    const boxes = labelled.map(box);
    boxes.forEach((b, i) => {
      const where = `${team}: ${labelled[i].text}`;
      assert.ok(b.x0 >= PLOT.left && b.x1 <= PLOT.right, where);
      assert.ok(b.y0 >= PLOT.top && b.y1 <= PLOT.bottom, where);
      for (const other of boxes.slice(0, i))
        assert.equal(overlap(b, other), false, where);
      for (const words of perfectFit)
        assert.equal(overlap(b, words), false, `${where} on "Perfect fit"`);
      for (const d of placed.filter(p => p.mine))
        assert.equal(
          overlap(b, { x0: d.x - 7, x1: d.x + 7, y0: d.y - 7, y1: d.y + 7 }),
          false,
          `${where} on its own dot v ${d.other}`
        );
    });
  }
});

test("a label wider than the plot starts at its left edge", () => {
  const [label] = placeLabels(
    [{ x: 168, y: 100, mine: true }],
    [{ x: 168, y: 100, width: 260 }],
    PLOT
  );
  assert.equal(label.x0, PLOT.left);
});

test("labels too crowded at two lines all fall back to their short form", () => {
  const plot = { left: 0, right: 200, top: 0, bottom: 41 };
  const dots = [
    { x: 50, y: 10, mine: true },
    { x: 50, y: 22, mine: true }
  ];
  const labels = dots.map((d, i) => ({
    ...d,
    width: 60,
    height: 24,
    text: `long ${i}`,
    short: { ...d, width: 60, text: `short ${i}` }
  }));
  const placed = placeLabels(dots, labels, plot);
  assert.deepEqual(
    placed.map(l => l.text),
    ["short 0", "short 1"]
  );
  assert.equal(overlap(box(placed[0]), box(placed[1])), false);
});
