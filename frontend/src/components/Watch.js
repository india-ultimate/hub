import { useLocation, useSearchParams } from "@solidjs/router";
import { createInfiniteQuery, createQuery } from "@tanstack/solid-query";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  on,
  Show
} from "solid-js";

import { dayYear } from "../homeTones";
import { fetchWatchFilters, fetchWatchVideos } from "../queries";
import { Bar, Loading } from "../skeletons/primitives";
import { fieldLabel, selectClass } from "../ui";
import Button from "./ui/Button";
import EmptyState from "./ui/EmptyState";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
import { teamLabels } from "./videos/teamLabels.mjs";
import VideoCard from "./videos/VideoCard";

const PAGE = 24;
const KEYS = ["team", "tournament", "year", "division", "type"];
const NONE = Object.fromEntries(KEYS.map(k => [k, undefined]));

const plural = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

const line = item =>
  [
    item.tournament?.title ?? item.event,
    item.stage,
    item.score?.join("–"),
    item.date && dayYear(item.date)
  ]
    .filter(Boolean)
    .join(" · ");

const Card = props => (
  <VideoCard
    video={props.item.videos[0]}
    parts={props.item.videos.slice(1)}
    title={props.item.title}
    line={line(props.item)}
  />
);

const Grid = props => (
  <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{props.children}</div>
);

// A labelled select; a value the link brought that isn't a choice still shows.
const Select = props => (
  <div class={props.class}>
    <label for={props.id} class={fieldLabel}>
      {props.label}
    </label>
    <select
      id={props.id}
      class={selectClass}
      value={props.value}
      onChange={e => props.onChange(e.currentTarget.value)}
    >
      <option value="">{props.all}</option>
      <Show
        when={props.value && !props.options.some(o => o.value === props.value)}
      >
        <option value={props.value}>{props.value}</option>
      </Show>
      <For each={props.options}>
        {o => (
          <option value={o.value} selected={o.value === props.value}>
            {o.label}
          </option>
        )}
      </For>
    </select>
  </div>
);

// Every public match video, newest first, filtered by team, tournament, year
// and division. The filters live in the URL, so a link shares them.
const Watch = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const filters = () =>
    new URLSearchParams(
      KEYS.filter(k => searchParams[k]).map(k => [k, searchParams[k]])
    ).toString();
  const filtered = () => filters() !== "";
  const setFilter = (key, value) =>
    setSearchParams({ [key]: value || undefined }, { scroll: false });

  const optionsQuery = createQuery(
    () => ["watch-filters", searchParams.type ?? ""],
    () => fetchWatchFilters(searchParams.type),
    { keepPreviousData: true }
  );
  const options = () => optionsQuery.data ?? {};
  const videosQuery = createInfiniteQuery({
    queryKey: () => ["watch", filters()],
    queryFn: ({ pageParam = 0 }) =>
      fetchWatchVideos(`${filters()}&limit=${PAGE}`, pageParam),
    getNextPageParam: (last, pages) => {
      const shown = pages.reduce((n, p) => n + p.items.length, 0);
      return shown < last.total ? shown : undefined;
    },
    keepPreviousData: true,
    // New streams and scores turn up every minute while anything is live.
    refetchInterval: data => (data?.pages?.[0]?.live?.length ? 60_000 : false),
    refetchIntervalInBackground: false
  });
  const first = () => videosQuery.data?.pages?.[0];
  const items = () => videosQuery.data?.pages.flatMap(p => p.items) ?? [];
  const total = () => first()?.total ?? 0;
  const live = () => first()?.live ?? [];
  const lastPageStart = () =>
    items().length - (videosQuery.data?.pages.at(-1)?.items.length ?? 0);

  // Show more puts focus on the first new card, so keyboard users carry on.
  const [focusAt, setFocusAt] = createSignal(null);
  createEffect(() => {
    const at = focusAt();
    if (at === null || items().length <= at) return;
    setFocusAt(null);
    queueMicrotask(() => document.querySelector("[data-first-new] a")?.focus());
  });
  const showMore = () => {
    if (videosQuery.isFetchingNextPage) return;
    setFocusAt(items().length);
    videosQuery.fetchNextPage();
  };

  // The team box: a search over the teams with videos (a native combobox).
  // Each option is one team (see teamLabels); the URL carries the slug.
  const teams = createMemo(() => teamLabels(options().teams ?? []));
  const teamName = () =>
    teams().find(t => t.slug === searchParams.team)?.label ??
    searchParams.team ??
    "";
  const [draft, setDraft] = createSignal("");
  const near = text => {
    const q = text.trim().toLowerCase();
    return q ? teams().filter(t => t.label.toLowerCase().includes(q)) : [];
  };
  const exact = text =>
    teams().find(t => t.label.toLowerCase() === text.trim().toLowerCase());
  // The box keeps what's typed through its own URL changes, and a round of
  // typing (until the box loses focus) is one history entry. Any other URL
  // change (a link, Back, another filter) ends the round and shows the URL's
  // team. The team list arriving swaps a slug for its name, or applies what
  // was typed before it came.
  let own = false;
  let round = false;
  let shown = "";
  createEffect(
    on([() => location.search, teamName], ([search, name], before) => {
      const moved = !before || search !== before[0];
      if (own) own = false;
      else {
        if (moved) round = false;
        if (moved || draft() === shown) setDraft(name);
        else pickTeam(draft(), false);
      }
      shown = name;
    })
  );
  // The team filter is on only while the text names one team: typing on
  // keeps it while the picked team is still the only match, Enter takes it.
  const pickTeam = (text, partial) => {
    // Before the team list comes, the URL's own team can't be told apart.
    if (!optionsQuery.data && text === shown) return;
    const [only, ...rest] = near(text);
    const one = rest.length ? undefined : only;
    const team =
      exact(text) ?? (partial || one?.slug === searchParams.team ? one : null);
    if (team?.slug !== searchParams.team) {
      own = true;
      setSearchParams({ team: team?.slug }, { scroll: false, replace: round });
      round = true;
    }
  };
  const noTeam = () =>
    optionsQuery.data && draft().trim() && !near(draft()).length;
  let teamInput;
  const clear = () => {
    setSearchParams(NONE, { scroll: false });
    setDraft("");
    teamInput?.focus();
  };

  const count = () => {
    if (!first()) return "";
    const n = plural(total(), "video");
    return live().length ? `${n} · ${live().length} live now` : n;
  };
  const tournamentOptions = () =>
    (options().tournaments ?? []).map(t => ({ value: t.slug, label: t.title }));
  const yearOptions = () =>
    (options().years ?? []).map(y => ({ value: String(y), label: String(y) }));
  const divisionOptions = () =>
    (options().divisions ?? []).map(d => ({ value: d.value, label: d.label }));
  // Talks and committee videos sit apart from the match results, the default.
  const typeOptions = () =>
    (options().types ?? [])
      .filter(t => t.value !== "matches")
      .map(t => ({ value: t.value, label: t.label }));

  return (
    <div>
      <PageTitle
        title="Watch"
        tone="saffron"
        sub="Match videos from every tournament. Find your team's games."
      />

      <form
        role="search"
        aria-label="Filter videos"
        onSubmit={e => {
          e.preventDefault();
          pickTeam(draft(), true);
        }}
        class="grid grid-cols-2 gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto_auto_auto]"
      >
        <div class="col-span-2 lg:col-span-1">
          {/* The hint shares the label's line, so nothing moves when it shows. */}
          <div class="flex items-baseline justify-between gap-2">
            <label for="watch-team" class={fieldLabel}>
              Team
            </label>
            <p
              id="watch-team-hint"
              aria-live="polite"
              class="text-sm text-gray-600"
            >
              {noTeam() && "No team matches"}
            </p>
          </div>
          <input
            ref={teamInput}
            id="watch-team"
            type="search"
            list="watch-teams"
            autocomplete="off"
            enterkeyhint="search"
            placeholder="Search teams"
            aria-describedby="watch-team-hint"
            class={`${selectClass} text-base placeholder-gray-500 sm:text-sm`}
            value={draft()}
            onInput={e => {
              setDraft(e.currentTarget.value);
              pickTeam(e.currentTarget.value, false);
            }}
            onChange={e => pickTeam(e.currentTarget.value, true)}
            onBlur={() => (round = false)}
          />
          <datalist id="watch-teams">
            <For each={teams()}>
              {t => <option value={t.label}>{plural(t.count, "video")}</option>}
            </For>
          </datalist>
        </div>
        <Select
          id="watch-tournament"
          class="col-span-2 lg:col-span-1"
          label="Tournament"
          all="All tournaments"
          value={searchParams.tournament ?? ""}
          options={tournamentOptions()}
          onChange={v => setFilter("tournament", v)}
        />
        <Select
          id="watch-year"
          label="Year"
          all="All years"
          value={searchParams.year ?? ""}
          options={yearOptions()}
          onChange={v => setFilter("year", v)}
        />
        <Select
          id="watch-division"
          label="Division"
          all="All divisions"
          value={searchParams.division ?? ""}
          options={divisionOptions()}
          onChange={v => setFilter("division", v)}
        />
        <Select
          id="watch-type"
          class="col-span-2 lg:col-span-1"
          label="Type"
          all="Matches & streams"
          value={
            searchParams.type === "matches" ? "" : (searchParams.type ?? "")
          }
          options={typeOptions()}
          onChange={v => setFilter("type", v)}
        />
      </form>

      <div class="mt-4 flex min-h-[44px] flex-wrap items-center justify-between gap-2">
        <p
          role="status"
          aria-live="polite"
          aria-atomic="true"
          class="text-sm font-semibold text-gray-700"
        >
          {count()}
        </p>
        <Show when={filtered()}>
          <Button variant="ghost" size="sm" onClick={clear}>
            Clear filters
          </Button>
        </Show>
      </div>

      <Show
        when={first()}
        fallback={
          <Show
            when={videosQuery.isError}
            fallback={
              <Loading label="Loading videos" class="mt-4">
                <Grid>
                  <For each={[0, 1, 2]}>
                    {() => <Bar class="aspect-video w-full !rounded-2xl" />}
                  </For>
                </Grid>
              </Loading>
            }
          >
            <LoadError
              role="alert"
              message="Couldn't load the videos"
              error={videosQuery.error}
              onRetry={() => videosQuery.refetch()}
            />
          </Show>
        }
      >
        <div class="mt-4 space-y-8">
          <Show when={live().length}>
            <section aria-labelledby="watch-live">
              <h2
                id="watch-live"
                class="mb-3 font-display text-2xl font-extrabold text-gray-900"
              >
                Live now
              </h2>
              <Grid>
                <For each={live()}>{item => <Card item={item} />}</For>
              </Grid>
            </section>
          </Show>

          <section id="watch-results" aria-labelledby="watch-latest">
            {/* Visible only under Live now, so the two lists don't blur. */}
            <h2
              id="watch-latest"
              class={
                live().length
                  ? "mb-3 font-display text-2xl font-extrabold text-gray-900"
                  : "sr-only"
              }
            >
              Latest videos
            </h2>
            <Show
              when={items().length}
              fallback={
                <EmptyState
                  title={
                    filtered()
                      ? "No videos match these filters"
                      : "No videos yet"
                  }
                  body={
                    filtered()
                      ? "Try another team, tournament, year or division."
                      : "Match videos show up here once they are on YouTube."
                  }
                  action={
                    filtered() && (
                      <Button variant="ghost" onClick={clear}>
                        Clear filters
                      </Button>
                    )
                  }
                />
              }
            >
              <Grid>
                <For each={items()}>
                  {(item, i) => (
                    <div
                      data-first-new={
                        (i() > 0 && i() === lastPageStart()) || undefined
                      }
                    >
                      <Card item={item} />
                    </div>
                  )}
                </For>
              </Grid>
              <Show when={videosQuery.hasNextPage}>
                <Button
                  variant="ghost"
                  onClick={showMore}
                  aria-disabled={
                    videosQuery.isFetchingNextPage ? "true" : undefined
                  }
                  class="mt-5 w-full border-dashed !text-field-indigo-700"
                >
                  Show {Math.min(PAGE, total() - items().length)} more
                </Button>
              </Show>
            </Show>
          </section>
        </div>
      </Show>
    </div>
  );
};

export default Watch;
