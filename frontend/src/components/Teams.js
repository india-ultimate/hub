import "./home/home.css";

import { A, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { xMark } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Show } from "solid-js";

import { initials, ink, tint } from "../homeTones";
import { ChevronLeft, ChevronRight } from "../icons";
import { fetchTeamFacets, fetchUser, searchTeams } from "../queries";
import { Bar, Loading } from "../skeletons/primitives";
import Error from "./alerts/Error";
import { RestDisc } from "./home/disc";
import Dot from "./home/Dot";

const PAGE_SIZE = 10;
const ACTIVE_MS = 365 * 24 * 60 * 60 * 1000;

const chip =
  "inline-flex min-h-[40px] items-center gap-1.5 rounded-full px-3.5 text-sm font-bold focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500";
const chipOff = "border border-gray-200 bg-white text-gray-900";
const chipOn = "bg-field-indigo-500 text-white";

const badgeFor = lastPlayed => {
  if (!lastPlayed) return ["New", "bg-gray-100 text-gray-600"];
  if (Date.now() - new Date(lastPlayed).getTime() <= ACTIVE_MS) {
    return ["Active", "bg-field-green-50 text-field-green-700"];
  }
  return [`Last played ${lastPlayed.slice(0, 4)}`, "bg-gray-100 text-gray-600"];
};

const titleCase = key =>
  key.replace(/(^|[\s-])(\w)/g, (_, sep, c) => sep + c.toUpperCase());

const Teams = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const q = () => searchParams.q ?? searchParams.text ?? "";
  const city = () => searchParams.city ?? "";
  const type = () => searchParams.type ?? "";
  const active = () => searchParams.active === "1";
  const state = () => searchParams.state ?? "";
  const pageIndex = () => Number(searchParams.page) || 0;
  const text = () => q() || state();
  const filters = () => ({
    text: text(),
    city: city(),
    type: type(),
    active: active()
  });

  const [draft, setDraft] = createSignal(q());
  createEffect(() => setDraft(q()));

  const update = changes =>
    setSearchParams({ page: undefined, ...changes }, { scroll: false });

  const dataQuery = createQuery(
    () => ["teams", "search", filters(), pageIndex()],
    () => searchTeams(text(), { pageIndex: pageIndex() }, filters()),
    { keepPreviousData: true }
  );
  const facets = createQuery(
    () => ["teams", "facets", text(), city(), active()],
    () => fetchTeamFacets(filters()),
    { keepPreviousData: true }
  );
  const userQuery = createQuery(() => ["me"], fetchUser);

  const cityLabel = () =>
    facets.data?.cities?.find(c => c.key === city())?.label ??
    titleCase(city());
  const count = () => dataQuery.data?.count ?? 0;
  const pageCount = () => Math.max(1, Math.ceil(count() / PAGE_SIZE));
  const rows = () => dataQuery.data?.items ?? [];
  const empty = () => dataQuery.isSuccess && rows().length === 0;
  const signedOut = () =>
    userQuery.isError || (userQuery.isSuccess && !userQuery.data);
  const cityEmpty = () =>
    empty() && !!city() && !active() && facets.data?.total === 0;
  const fallback = () => (cityEmpty() ? facets.data?.fallback : null);

  return (
    <div class="font-body">
      <h1 class="font-display text-3xl font-extrabold text-gray-900">
        Teams
        <Dot tone="saffron" />
      </h1>

      <div class="relative flex flex-wrap justify-center overflow-x-auto">
        <Show when={!signedOut()}>
          <h2 class="mt-6 w-full text-left font-display text-xl font-bold text-gray-900">
            My Teams
            <Dot tone="green" />
          </h2>
          <h3 class="mb-2 w-full text-left text-sm text-gray-600">
            Teams you run
          </h3>
          <Show
            when={userQuery.isSuccess && userQuery.data}
            fallback={
              <Loading label="Loading your teams" class="w-full">
                <Bar class="h-10 w-full" />
              </Loading>
            }
          >
            <Show
              when={
                userQuery.data.admin_teams &&
                userQuery.data.admin_teams.length > 0
              }
              fallback={
                <p class="my-2 w-full text-left text-sm text-gray-600">
                  You don't run any teams yet.
                </p>
              }
            >
              <For each={userQuery.data.admin_teams}>
                {team => (
                  <div class="mt-1 flex w-full justify-between gap-4">
                    <div class="flex items-center gap-2">
                      <img
                        class="h-8 w-8 rounded-full"
                        src={team.image ?? team.image_url}
                        alt="logo"
                      />
                      <div class="font-medium dark:text-white">
                        <div>{team.name}</div>
                      </div>
                    </div>
                    <A
                      href={`/team/${team.slug}`}
                      class="mb-2 me-2 rounded-lg border border-blue-700 px-5 py-1.5 text-center text-sm font-medium text-blue-700 hover:bg-blue-800 hover:text-white focus:outline-none focus:ring-4 focus:ring-blue-300 dark:border-blue-500 dark:text-blue-500 dark:hover:bg-blue-500 dark:hover:text-white dark:focus:ring-blue-800"
                    >
                      Edit
                    </A>
                  </div>
                )}
              </For>
            </Show>
            <div class="w-full">
              <A
                href={"/teams/new"}
                class="mt-4 block w-full rounded-xl bg-field-indigo-500 px-5 py-2.5 text-center text-sm font-medium text-white hover:bg-field-indigo-700 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/30 md:inline-block md:w-auto"
              >
                Create a team
              </A>
            </div>
          </Show>

          <hr class="my-4 h-px w-full border-0 bg-gray-200 dark:bg-gray-700" />
        </Show>

        <h2
          class={`w-full text-left font-display text-xl font-bold text-gray-900 ${
            signedOut() ? "mt-6" : ""
          }`}
        >
          Find a team
          <Dot tone="peacock" />
        </h2>
        <form
          role="search"
          class="mt-3 w-full"
          onSubmit={e => {
            e.preventDefault();
            update({
              q: draft().trim() || undefined,
              text: undefined,
              state: undefined
            });
          }}
        >
          <label class="sr-only" for="team-search">
            Search teams
          </label>
          <input
            type="search"
            id="team-search"
            class="min-h-[48px] w-full rounded-xl border border-gray-200 px-4 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500"
            placeholder="Team, city or state"
            value={draft()}
            onInput={e => setDraft(e.currentTarget.value)}
          />
        </form>
        <div
          class="mt-3 flex w-full flex-wrap items-center gap-2"
          role="group"
          aria-label="Team type"
        >
          <button
            type="button"
            aria-pressed={!type()}
            class={`${chip} ${type() ? chipOff : chipOn}`}
            onClick={() => update({ type: undefined })}
          >
            All
            <span class={type() ? "text-field-peacock-700" : "text-white/80"}>
              <Show when={facets.data}>{facets.data.total}</Show>
            </span>
          </button>
          <For each={Object.entries(facets.data?.types ?? {})}>
            {([name, n]) => (
              <button
                type="button"
                aria-pressed={type() === name}
                class={`${chip} ${type() === name ? chipOn : chipOff}`}
                onClick={() => update({ type: name })}
              >
                {name}
                <span
                  class={
                    type() === name ? "text-white/80" : "text-field-peacock-700"
                  }
                >
                  {n}
                </span>
              </button>
            )}
          </For>
          <span class="mx-1 w-px self-stretch bg-gray-200" aria-hidden="true" />
          <button
            type="button"
            aria-pressed={active()}
            class={`${chip} ${active() ? chipOn : chipOff}`}
            onClick={() => update({ active: active() ? undefined : "1" })}
          >
            Active only
          </button>
        </div>
        <Show when={city() || state()}>
          <div class="mt-3 flex w-full flex-wrap items-center gap-2 text-sm">
            <Show when={city()}>
              <button
                type="button"
                class="inline-flex min-h-[40px] items-center rounded-full bg-field-indigo-500 px-3 font-bold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500"
                aria-label={`Remove ${cityLabel()} filter`}
                onClick={() => update({ city: undefined })}
              >
                {cityLabel()}
                <Icon path={xMark} class="ml-1 h-4 w-4" aria-hidden="true" />
              </button>
            </Show>
            <Show when={state()}>
              <button
                type="button"
                class="inline-flex min-h-[40px] items-center rounded-full bg-field-indigo-500 px-3 font-bold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500"
                aria-label={`Remove ${state()} filter`}
                onClick={() => update({ state: undefined })}
              >
                {state()}
                <Icon path={xMark} class="ml-1 h-4 w-4" aria-hidden="true" />
              </button>
            </Show>
            <Show when={dataQuery.isSuccess}>
              <span class="font-semibold text-gray-900">
                {count()} {count() === 1 ? "team" : "teams"}
              </span>
            </Show>
          </div>
        </Show>

        <Show when={dataQuery.isLoading}>
          <Loading label="Loading teams" class="mt-4 w-full">
            <For each={Array.from({ length: PAGE_SIZE })}>
              {() => <Bar class="mb-3 h-[82px] w-full" />}
            </For>
          </Loading>
        </Show>
        <Show when={dataQuery.isError}>
          <div class="mt-4 w-full">
            <Error text="Couldn't load the teams. Check your connection and try again." />
          </div>
        </Show>
        <Show when={empty()}>
          <div class="mt-5 grid w-full items-center gap-6 rounded-3xl border border-gray-200 p-6 md:grid-cols-[220px_1fr]">
            <div class="rounded-2xl bg-gray-50">
              <RestDisc />
            </div>
            <div>
              <h3 class="font-display text-3xl font-extrabold text-gray-900">
                {cityEmpty()
                  ? `No teams in ${cityLabel()} yet`
                  : "No teams match those filters"}
              </h3>
              <Show when={!cityEmpty()}>
                <button
                  type="button"
                  class="lift mt-4 min-h-[44px] rounded-xl bg-field-indigo-500 px-5 text-sm font-bold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500"
                  onClick={() =>
                    update({
                      type: undefined,
                      active: undefined,
                      q: undefined,
                      text: undefined,
                      state: undefined,
                      city: undefined
                    })
                  }
                >
                  Clear filters
                </button>
              </Show>
              <Show when={fallback()}>
                <button
                  type="button"
                  class="lift mt-4 min-h-[44px] rounded-xl bg-field-indigo-500 px-5 text-sm font-bold text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500"
                  onClick={() =>
                    update({
                      city: undefined,
                      q: undefined,
                      text: undefined,
                      state: fallback().label
                    })
                  }
                >
                  See {fallback().label} · {fallback().count}
                </button>
              </Show>
            </div>
          </div>
        </Show>
        <Show when={rows().length > 0}>
          <ul class="mt-5 grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
            <For each={rows()}>
              {(team, i) => {
                const [label, tone] = badgeFor(team.last_played);
                const color = [
                  "peacock",
                  "saffron",
                  "green",
                  "marigold",
                  "indigo"
                ][i() % 5];
                return (
                  <li>
                    <A
                      href={`/team/${team.slug}`}
                      class="lift flex min-h-[72px] items-center gap-3 rounded-2xl border border-gray-200 p-4"
                    >
                      <span
                        class={`flex h-12 w-12 shrink-0 items-center justify-center rounded-xl font-display font-bold ${tint[color]} ${ink[color]}`}
                        aria-hidden="true"
                      >
                        {initials(team.name)}
                      </span>
                      <span class="min-w-0 flex-1">
                        <span class="block truncate font-bold text-gray-900">
                          {team.name}
                        </span>
                        <span class="block truncate text-sm text-gray-600">
                          {[team.category, team.city]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </span>
                      <span
                        class={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${tone}`}
                      >
                        {label}
                      </span>
                    </A>
                  </li>
                );
              }}
            </For>
          </ul>
          <Show when={pageCount() > 1}>
            <div class="mt-4 flex items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  setSearchParams({ page: pageIndex() - 1 || undefined })
                }
                disabled={pageIndex() === 0}
                class="flex min-h-[44px] w-28 items-center justify-center rounded-lg border border-gray-300 bg-white px-3 text-sm font-medium text-gray-700 hover:bg-gray-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500 disabled:text-gray-300"
              >
                <ChevronLeft width={20} />
                Previous
              </button>
              <span class="flex items-center gap-1">
                Page
                <strong>
                  {pageIndex() + 1} of {pageCount().toLocaleString()}
                </strong>
              </span>
              <button
                type="button"
                onClick={() => setSearchParams({ page: pageIndex() + 1 })}
                disabled={pageIndex() + 1 >= pageCount()}
                class="flex min-h-[44px] w-28 items-center justify-center rounded-lg border border-gray-300 bg-white px-3 text-sm font-medium text-gray-700 hover:bg-gray-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500 disabled:text-gray-300"
              >
                Next
                <ChevronRight width={20} />
              </button>
            </div>
          </Show>
        </Show>
      </div>
    </div>
  );
};

export default Teams;
