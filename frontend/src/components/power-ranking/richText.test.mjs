import assert from "node:assert/strict";
import { test } from "node:test";

import { richText } from "./richText.mjs";
import { TOUR_STEPS } from "./tour.mjs";

test("markers become emphasis and never reach the text", () => {
  assert.deepEqual(richText("A **big** _term_ [diff:+8] **[opp:−4]** ≈ 13–5"), [
    { text: "A ", bold: false, italic: false, role: null },
    { text: "big", bold: true, italic: false, role: null },
    { text: " ", bold: false, italic: false, role: null },
    { text: "term", bold: false, italic: true, role: null },
    { text: " ", bold: false, italic: false, role: null },
    { text: "+8", bold: false, italic: false, role: "diff" },
    { text: " ", bold: false, italic: false, role: null },
    { text: "−4", bold: true, italic: false, role: "opp" },
    { text: " ≈ 13–5", bold: false, italic: false, role: null }
  ]);
  for (const bad of ["**open", "_open", "[diff:open", "stray]", "[pink:x]"])
    assert.throws(() => richText(bad), Error, bad);
});

test("every tour step's text parses, with no markup left in it", () => {
  for (const step of TOUR_STEPS) {
    for (const source of [step.title, step.body]) {
      const plain = richText(source)
        .map(s => s.text)
        .join("");
      assert.doesNotMatch(plain, /\*|_|\[|\]/, step.id);
    }
  }
});
