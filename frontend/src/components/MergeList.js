import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { For, Show } from "solid-js";

import { fetchMine } from "../queries";
import { backLink, chip, chipTone, table } from "../ui";
import Button from "./ui/Button";
import EmptyState from "./ui/EmptyState";
import PageTitle from "./ui/PageTitle";

// Every badge carries its own words - colour never carries the meaning by
// itself, for anyone who can't tell these colours apart.
const STATUS_BADGES = {
  Detected: ["Waiting to be reviewed", "live"],
  Notified: ["Ready to review", "upcoming"],
  Resolved: ["Merged", "green"],
  Dismissed: ["Closed", "done"]
};

// A group resolves when a deletion or a merge elsewhere leaves nothing to
// do, too - so only say "Merged" when something did, as the group page does.
// An open group past its link's expiry can't be acted on; asking again
// for the same address starts a fresh one.
const statusBadge = group =>
  group.expired
    ? ["Link expired", "done"]
    : group.status === "Resolved" && !group.anything_merged
      ? ["Sorted out", "done"]
      : STATUS_BADGES[group.status] || [group.status, "done"];

const RELATIVE_TIME = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const DIVISIONS = [
  [60, "second"],
  [60, "minute"],
  [24, "hour"],
  [30, "day"],
  [12, "month"],
  [Number.POSITIVE_INFINITY, "year"]
];

const timeAgo = iso => {
  let value = (Date.now() - new Date(iso).getTime()) / 1000;
  for (const [amount, unit] of DIVISIONS) {
    if (Math.abs(value) < amount)
      return RELATIVE_TIME.format(-Math.round(value), unit);
    value /= amount;
  }
  return "";
};

const startedLabel = group => {
  const who = group.is_requester
    ? "You asked"
    : group.origin === "requested"
      ? "Someone asked"
      : "We found it";
  return `${who}, ${timeAgo(group.started_at)}`;
};

export default function MergeList() {
  const query = createQuery(() => ["merge-accounts-mine"], fetchMine);
  const groups = () => query.data || [];

  return (
    <div class="mx-auto max-w-3xl px-4 py-8">
      <PageTitle
        eyebrow="Account"
        title="Merge accounts"
        tone="indigo"
        quiet
        actions={
          <Button id="merge-list-new" href="/merge-accounts/new">
            Start a merge
          </Button>
        }
      />

      <Show when={query.isLoading}>
        <p class="text-gray-600">Loading…</p>
      </Show>

      <Show when={query.isError}>
        <p
          id="merge-list-error"
          role="alert"
          class="rounded-xl bg-red-50 p-4 text-sm text-red-700"
        >
          Something went wrong. Please try again.
        </p>
      </Show>

      <Show when={query.isSuccess && groups().length === 0}>
        <div id="merge-list-empty">
          <EmptyState
            title="Nothing to merge right now"
            body="Start a merge if you have a second account."
          />
        </div>
      </Show>

      <Show when={query.isSuccess && groups().length > 0}>
        <div class={table.wrap}>
          <table
            id="merge-list-table"
            class={`${table.table} max-md:block max-md:[&_tbody]:block max-md:[&_thead]:hidden`}
          >
            <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
              <tr>
                <th scope="col" class="px-4 py-3 font-semibold">
                  Account
                </th>
                <th scope="col" class="px-4 py-3 font-semibold">
                  Started
                </th>
                <th scope="col" class="px-4 py-3 font-semibold">
                  Status
                </th>
                <th scope="col" class="px-4 py-3">
                  <span class="sr-only">Open</span>
                </th>
              </tr>
            </thead>
            <tbody class={table.body}>
              <For each={groups()}>
                {group => {
                  const [text, tone] = statusBadge(group);
                  return (
                    <tr
                      id={`merge-list-row-${group.token}`}
                      class="relative bg-white hover:bg-gray-50 max-md:block max-md:py-2"
                    >
                      <td class="px-4 py-3 font-mono text-gray-900 max-md:block max-md:pb-1">
                        <A
                          href={`/merge-accounts/${group.token}`}
                          class="absolute inset-0 rounded focus:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30"
                        >
                          <span class="sr-only">
                            {group.other_email
                              ? `View merge with ${group.other_email}`
                              : "View this merge"}
                          </span>
                        </A>
                        {group.other_email || "—"}
                        <Show when={group.other_count > 1}>
                          <span class="block text-xs text-gray-600">
                            and {group.other_count - 1} more
                          </span>
                        </Show>
                      </td>
                      <td class="px-4 py-3 max-md:block max-md:py-0.5">
                        {startedLabel(group)}
                      </td>
                      <td class="px-4 py-3 max-md:block max-md:pt-1">
                        <span class={clsx(chip, chipTone[tone])}>{text}</span>
                        <Show when={group.expired}>
                          {/* Above the row's full-size link, or it can't
                              be clicked. */}
                          <A
                            id={`merge-list-start-again-${group.token}`}
                            href="/merge-accounts/new"
                            class={`relative z-10 flex min-h-[44px] items-center ${backLink}`}
                          >
                            Start again
                          </A>
                        </Show>
                      </td>
                      <td
                        aria-hidden="true"
                        class="px-4 py-3 text-right text-gray-400 max-md:hidden"
                      >
                        →
                      </td>
                    </tr>
                  );
                }}
              </For>
            </tbody>
          </table>
        </div>
      </Show>
    </div>
  );
}
