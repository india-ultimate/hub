import assert from "node:assert/strict";
import { test } from "node:test";

import { guideSection } from "./guideSection.js";

const md = "# Title\n\nintro\n\n## One\nfirst\n\n### Sub\nsub\n\n## Two\nsecond\n";

test("returns only the named section, up to the next ## heading", () => {
  assert.equal(guideSection(md, "One"), "first\n\n### Sub\nsub");
  assert.equal(guideSection(md, "Two"), "second");
});

test("returns an empty string for an unknown heading", () => {
  assert.equal(guideSection(md, "Three"), "");
});

test("the real guide has all six sections filled in", async () => {
  const { readFile } = await import("node:fs/promises");
  const guide = await readFile(
    new URL("../../markdowns/razorpay-setup.md", import.meta.url),
    "utf8"
  );
  for (const heading of [
    "Before you start",
    "Step 1: Paste your API keys",
    "Step 2: Add the webhook",
    "Step 3: Make the ₹1 test payment",
    "Changing keys later",
    "Questions"
  ]) {
    assert.notEqual(guideSection(guide, heading), "", heading);
  }
});
