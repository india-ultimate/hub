import assert from "node:assert/strict";
import { test } from "node:test";

import { apiError } from "./apiError.js";

const json = (status, body) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" }
  });

test("message", async () => {
  const e = await apiError(
    json(401, { message: "Only Tournament volunteers can create match stats" })
  );
  assert.equal(e.message, "Only Tournament volunteers can create match stats");
  assert.equal(e.status, 401);
  assert.equal(e.signedOut, false);
  assert.deepEqual(e.body, {
    message: "Only Tournament volunteers can create match stats"
  });
});

test("nested_loc", async () => {
  const e = await apiError(
    json(422, {
      detail: [
        { loc: ["body", "details", "name"], msg: "Field required" },
        { loc: ["query", "page"], msg: "Input should be a valid integer" }
      ]
    })
  );
  assert.equal(
    e.message,
    "name: Field required\npage: Input should be a valid integer"
  );
});

test("detail_string", async () => {
  const e = await apiError(json(400, { detail: "Team is full" }));
  assert.equal(e.message, "Team is full");
});

test("status_401", async () => {
  const e = await apiError(json(401, { detail: "Unauthorized" }));
  assert.equal(e.message, "You're signed out. Sign in again to continue.");
  assert.equal(e.status, 401);
  assert.equal(e.signedOut, true);
});

test("ninja_not_found", async () => {
  const e = await apiError(json(404, { detail: "Not Found" }));
  assert.equal(e.message, "Hub couldn't find that. It may have been removed.");
});

test("fly_html_502", async () => {
  const e = await apiError(
    new Response("<html><body>502 Bad Gateway</body></html>", {
      status: 502,
      headers: { "Content-Type": "text/html" }
    })
  );
  assert.equal(e.message, "Hub is briefly unavailable. Try again in a minute.");
  assert.equal(e.body, "<html><body>502 Bad Gateway</body></html>");
});

test("by_status", async () => {
  const cases = {
    403: "You don't have access to this.",
    404: "Hub couldn't find that. It may have been removed.",
    429: "Too many tries. Wait a minute and try again.",
    503: "Hub is briefly unavailable. Try again in a minute.",
    504: "Hub is briefly unavailable. Try again in a minute.",
    500: "Something went wrong on Hub's side (error 500).",
    409: "Hub couldn't do that (error 409)."
  };
  for (const [status, text] of Object.entries(cases)) {
    const e = await apiError(new Response(null, { status: Number(status) }));
    assert.equal(e.message, text, status);
  }
});

test("crash_message_wins_over_status", async () => {
  const e = await apiError(
    json(500, {
      message:
        "Something went wrong on Hub's side. We've been told. Reference: abc123"
    })
  );
  assert.match(e.message, /Reference: abc123$/);
});

test("unreadable_body_never_throws", async () => {
  const response = json(400, { message: "x" });
  await response.text();
  const e = await apiError(response);
  assert.equal(e.message, "Hub couldn't do that (error 400).");
});
