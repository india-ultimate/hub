import assert from "node:assert/strict";
import test from "node:test";

import { placeLabels } from "./fitLabels.mjs";

const PLOT = { left: 44, right: 292, top: 12, bottom: 260 };
const box = l => ({ x0: l.x0, x1: l.x0 + l.width, y0: l.cy - 6, y1: l.cy + 6 });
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
        overlap(box(l), { x0: d.x - 6, x1: d.x + 6, y0: d.y - 6, y1: d.y + 6 }),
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
