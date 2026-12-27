import assert from "node:assert/strict";
import { test } from "node:test";

import { teamLabels } from "./teamLabels.mjs";

const team = (name, city, slug) => ({ name, city, slug });

test("a unique name is its own label", () => {
  const [t] = teamLabels([team("Thunder", "Pune", "thunder")]);
  assert.equal(t.label, "Thunder");
});

test("a shared name gets the city, else the slug", () => {
  const labels = teamLabels([
    team("Thunder", "Pune", "thunder"),
    team("thunder", null, "thunder-1"),
    team("Storm", "Goa", "storm")
  ]).map(t => t.label);
  assert.deepEqual(labels, ["Thunder (Pune)", "thunder (thunder-1)", "Storm"]);
});

test("cities that differ only in case count as the same city", () => {
  const labels = teamLabels([
    team("Thunder", "Pune", "thunder"),
    team("Thunder", "pune", "thunder-1")
  ]).map(t => t.label.toLowerCase());
  assert.equal(new Set(labels).size, 2, labels.join(" | "));
});
