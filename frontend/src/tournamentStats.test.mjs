import assert from "node:assert/strict";
import { test } from "node:test";

import { createLiveOptions } from "./tournamentStats.js";

test("a live tournament goes stale after 10 s and refetches on focus", () => {
  const opts = createLiveOptions(() => "LIV");
  assert.equal(opts.staleTime, 10_000);
  assert.equal(opts.refetchOnWindowFocus, true);
});

test("otherwise App.js's defaults hold", () => {
  const opts = createLiveOptions(() => "COM");
  assert.equal(opts.staleTime, 60_000);
  assert.equal(opts.refetchOnWindowFocus, false);
  assert.equal(createLiveOptions(() => undefined).staleTime, 60_000);
});

test("otherwise the page's own values hold", () => {
  const opts = createLiveOptions(() => "SCH", {
    staleTime: 300_000,
    refetchOnWindowFocus: true,
    refetchInterval: 60_000
  });
  assert.equal(opts.staleTime, 300_000);
  assert.equal(opts.refetchOnWindowFocus, true);
  assert.equal(opts.refetchInterval, 60_000);
});

test("follows the status as it changes, through a spread", () => {
  let status;
  let enabled = false;
  const opts = createLiveOptions(() => status, {
    get enabled() {
      return enabled;
    }
  });
  assert.deepEqual(
    { ...opts },
    { enabled: false, staleTime: 60_000, refetchOnWindowFocus: false }
  );
  status = "LIV";
  enabled = true;
  assert.deepEqual(
    { ...opts },
    { enabled: true, staleTime: 10_000, refetchOnWindowFocus: true }
  );
});
