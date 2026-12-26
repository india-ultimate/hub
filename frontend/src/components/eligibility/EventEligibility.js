import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  check,
  chevronDown,
  exclamationCircle,
  trophy
} from "solid-heroicons/solid";
import { createSignal, For, Match, Show, Switch } from "solid-js";

import { eligibilityKey } from "../../eligibility";
import { PlayerLink } from "../../playerLinks";
import { fetchEventEligibility } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Breadcrumbs from "../Breadcrumbs";
import Avatar from "../registration/Avatar";
import NotFound from "../ui/NotFound";
import MissingChip from "./MissingChip";
import ReadyChip from "./ReadyChip";

const LABELS = {
  membership: "Membership",
  waiver: "Waiver",
  coc: "Code of conduct",
  accreditation: "Accreditation",
  college_id: "College ID"
};

// A team with nobody paid for can't play yet either.
const notReady = team => team.total === 0 || team.ready < team.total;

const Stat = props => (
  <div class="rounded-xl bg-field-indigo-50 p-3 dark:bg-field-indigo-700/40">
    <p class="text-xs font-medium text-gray-700 dark:text-gray-300">
      {props.label}
    </p>
    <p class="font-display text-2xl font-extrabold text-gray-900 dark:text-white">
      {props.value}{" "}
      <span class="text-base font-semibold text-gray-600 dark:text-gray-400">
        of {props.of}
      </span>
    </p>
  </div>
);

const TeamCard = props => {
  const gaps = () => props.team.players.filter(p => p.paid && !p.ready);
  const counts = () =>
    [
      ...Object.entries(props.team.missing_counts).map(
        ([key, n]) => `${LABELS[key] ?? key} ${n}`
      ),
      props.team.unpaid ? `${props.team.unpaid} not paid yet` : "",
      props.team.total + props.team.unpaid === 0
        ? "No one on the roster yet"
        : ""
    ]
      .filter(Boolean)
      .join(" · ");
  // Read once: a card someone opened stays open while they filter.
  const open = props.open;
  return (
    <Show
      when={notReady(props.team)}
      fallback={
        <div class="flex min-h-[64px] items-center gap-3 rounded-xl border border-gray-200 bg-white px-4 dark:border-gray-700 dark:bg-gray-900">
          <h2 class="flex-1 font-display text-lg font-bold text-gray-900 dark:text-white">
            {props.team.name}
          </h2>
          <span class="whitespace-nowrap text-sm text-gray-700 dark:text-gray-300">
            {props.team.ready} / {props.team.total} ready
          </span>
          <ReadyChip person={{ ready: true, missing: [] }} />
        </div>
      }
    >
      <details
        open={open}
        class="group rounded-xl border border-gray-200 bg-white dark:border-gray-700 dark:bg-gray-900"
      >
        <summary class="flex min-h-[64px] cursor-pointer list-none items-center gap-3 px-4 py-3 [&::-webkit-details-marker]:hidden">
          <div class="min-w-0 flex-1">
            <h2 class="font-display text-lg font-bold text-gray-900 dark:text-white">
              {props.team.name}
            </h2>
            <p class="text-xs font-medium text-field-saffron-700 dark:text-orange-300">
              {counts()}
            </p>
          </div>
          <span class="whitespace-nowrap text-sm font-semibold text-gray-900 dark:text-white">
            {props.team.ready} / {props.team.total} ready
          </span>
          <Icon
            path={chevronDown}
            class="h-5 w-5 flex-none text-gray-500 transition-transform group-open:rotate-180 motion-reduce:transition-none"
            aria-hidden="true"
          />
        </summary>
        <ul class="divide-y divide-gray-100 border-t border-gray-100 px-4 dark:divide-gray-800 dark:border-gray-800">
          <For each={gaps()}>
            {person => (
              <li class="flex flex-wrap items-center gap-2 py-2.5">
                <Avatar name={person.name} />
                <PlayerLink
                  slug={person.slug}
                  class="min-w-0 flex-1 truncate text-sm font-semibold text-field-indigo-500 underline-offset-2 hover:underline dark:text-field-peacock-500"
                >
                  {person.name}
                </PlayerLink>
                <div class="flex flex-wrap gap-1">
                  <For each={person.missing.filter(i => i.state === "missing")}>
                    {item => <MissingChip label={item.label} />}
                  </For>
                </div>
              </li>
            )}
          </For>
          <Show when={props.team.ready > 0}>
            <li class="flex items-center gap-1 py-2.5 text-sm text-field-green-700 dark:text-green-300">
              <Icon path={check} class="h-4 w-4 flex-none" aria-hidden="true" />
              {props.team.unpaid
                ? "Everyone else paid for is ready"
                : "Everyone else is ready"}
            </li>
          </Show>
        </ul>
      </details>
    </Show>
  );
};

// Every team at a tournament, for its directors and staff: who can't play
// yet and why. One request for the whole page.
const EventEligibility = () => {
  const params = useParams();
  const query = createQuery(
    () => eligibilityKey(params.slug),
    () => fetchEventEligibility(params.slug),
    { retry: false, staleTime: 0, refetchOnWindowFocus: true }
  );
  const [filter, setFilter] = createSignal("not");
  const [search, setSearch] = createSignal("");
  const teams = () => query.data?.teams ?? [];
  const waiting = () => teams().filter(notReady);
  const shown = () =>
    (filter() === "not" ? waiting() : teams()).filter(t =>
      t.name.toLowerCase().includes(search().trim().toLowerCase())
    );
  const sum = key => teams().reduce((n, t) => n + t[key], 0);
  const pill = on =>
    clsx(
      "min-h-[44px] rounded-full px-4 text-sm font-semibold focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30",
      on
        ? "bg-white text-field-indigo-500 shadow-sm dark:bg-gray-700 dark:text-white"
        : "text-gray-700 dark:text-gray-300"
    );

  return (
    <div class="mx-auto max-w-5xl px-4 pb-10">
      <Breadcrumbs
        icon={trophy}
        pageList={[
          { url: "/tournaments", name: "All Tournaments" },
          {
            url: `/tournament/${params.slug}`,
            name: query.data?.event.title ?? "Tournament"
          }
        ]}
      />
      <Switch>
        <Match when={query.error?.status === 403}>
          <NotFound
            title="You can't see this page"
            body={`${query.error.message} Ask a tournament director if you need it.`}
          />
        </Match>
        <Match when={query.error?.status === 404}>
          <NotFound
            title="Not found"
            body="There's no such tournament, or it takes registrations elsewhere."
          />
        </Match>
        <Match when={query.isError}>
          <p
            role="alert"
            class="mt-4 flex flex-wrap items-center gap-2 text-red-700 dark:text-red-300"
          >
            <Icon
              path={exclamationCircle}
              class="h-5 w-5 flex-none"
              aria-hidden="true"
            />
            This page could not be loaded.
            <button
              type="button"
              class="inline-flex min-h-[44px] items-center rounded-xl px-2 font-semibold underline focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30"
              onClick={() => query.refetch()}
            >
              Try again
            </button>
          </p>
        </Match>
        <Match when={query.data}>
          <p class="text-sm text-gray-600 dark:text-gray-400">
            {query.data.event.title}
          </p>
          <h1 class="font-display text-3xl font-extrabold tracking-tight text-gray-900 dark:text-white">
            Ready to play
          </h1>
          <div class="mt-4 grid max-w-xl grid-cols-2 gap-3">
            <Stat
              label="Teams ready"
              value={teams().length - waiting().length}
              of={teams().length}
            />
            <Stat
              label="Players ready"
              value={sum("ready")}
              of={sum("total")}
            />
          </div>
          <a
            href={`/api/tournament/${params.slug}/commentary.csv`}
            class="mt-4 inline-flex min-h-[44px] items-center rounded-xl px-1 text-sm font-semibold text-field-indigo-500 underline underline-offset-2 focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30 dark:text-field-peacock-500"
          >
            Download commentary sheet (CSV)
          </a>
          <Show when={teams().length}>
            <div class="mt-5 flex flex-wrap items-center gap-2">
              <div
                class="inline-flex rounded-full bg-gray-100 p-1 dark:bg-gray-800"
                role="group"
                aria-label="Show"
              >
                <button
                  type="button"
                  class={pill(filter() === "not")}
                  aria-pressed={filter() === "not"}
                  onClick={() => setFilter("not")}
                >
                  Not ready ({waiting().length})
                </button>
                <button
                  type="button"
                  class={pill(filter() === "all")}
                  aria-pressed={filter() === "all"}
                  onClick={() => setFilter("all")}
                >
                  All
                </button>
              </div>
              <label for="team-search" class="sr-only">
                Search team
              </label>
              <input
                id="team-search"
                type="search"
                placeholder="Search team"
                value={search()}
                onInput={e => setSearch(e.currentTarget.value)}
                class="min-h-[44px] w-full rounded-xl border border-gray-400 bg-white px-3 text-base dark:border-gray-600 dark:bg-gray-800 dark:text-white sm:w-64"
              />
            </div>
          </Show>
          <Show
            when={shown().length}
            fallback={
              <p class="mt-4 text-sm text-gray-600 dark:text-gray-400">
                {!teams().length
                  ? "No teams registered yet."
                  : search().trim()
                    ? "No team matches."
                    : "Every team is ready to play."}
              </p>
            }
          >
            <div class="mt-4 grid items-start gap-3 md:grid-cols-2">
              <For each={shown()}>
                {team => (
                  <TeamCard
                    team={team}
                    open={team === shown().find(notReady)}
                  />
                )}
              </For>
            </div>
          </Show>
        </Match>
        <Match when={true}>
          <Loading label="Loading every team">
            <Bar class="mt-2 h-9 w-56" />
            <Bar class="mt-4 h-20 w-full max-w-xl !rounded-xl" />
            <Bar class="mt-4 h-16 w-full !rounded-xl" />
            <Bar class="mt-3 h-16 w-full !rounded-xl" />
          </Loading>
        </Match>
      </Switch>
    </div>
  );
};

export default EventEligibility;
