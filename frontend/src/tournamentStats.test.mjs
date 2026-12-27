import assert from "node:assert/strict";
import { test } from "node:test";

import { createLiveOptions, staleNotice } from "./tournamentStats.js";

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

test("a live page says nothing while its scores keep updating", () => {
  const now = Date.parse("2026-12-28T10:00:00Z");
  assert.equal(
    staleNotice({ online: true, failed: false, updatedAt: now, now }),
    null
  );
});

test("it says why the scores stopped and how old they are", () => {
  const now = Date.parse("2026-12-28T10:00:00Z");
  const at = ms => ({ online: true, failed: true, updatedAt: now - ms, now });
  assert.deepEqual(staleNotice(at(20_000)), {
    reason: "Can't refresh",
    ago: "updated just now"
  });
  assert.equal(staleNotice(at(150_000)).ago, "updated 2 min ago");
  assert.equal(staleNotice(at(59 * 60_000)).ago, "updated 59 min ago");
  assert.equal(staleNotice(at(2 * 3_600_000)).ago, "updated 2 hr ago");
  // Being offline is the likelier cause, so it wins.
  assert.equal(
    staleNotice({ ...at(150_000), online: false }).reason,
    "Offline"
  );
  assert.equal(
    staleNotice({ ...at(150_000), failed: false, online: false }).reason,
    "Offline"
  );
});
