import { A, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { checkBadge } from "solid-heroicons/solid";
import {
  calendarDays,
  check,
  chevronRight,
  mapPin
} from "solid-heroicons/solid-mini";
import { createEffect, createSignal, For, Show } from "solid-js";

import { SANCTIONED, TagChips, tournamentTags } from "../eventTags";
import { dateRange, shortDate } from "../homeTones";
import { fetchTournamentCards } from "../queries";
import { CardGridSkeleton, Loading } from "../skeletons/primitives";
import { chip, divisionChip, divisionName } from "../ui";
import { parseLocalDate, todayIST, tournamentLink } from "../utils";
import Card from "./ui/Card";
import EmptyState from "./ui/EmptyState";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
import StatusChip from "./ui/StatusChip";

// A filter's label and its choices: label above on phones, beside them on
// wider screens, so the rows line up.
const FilterRow = props => (
  <div class="grid grid-cols-1 gap-2 md:grid-cols-[7.5rem_minmax(0,1fr)] md:items-start md:gap-4">
    <span
      id={props.id}
      class="text-xs font-bold uppercase tracking-wider text-gray-600 md:pt-3"
    >
      {props.label}
    </span>
    {props.children}
  </div>
);

const TournamentCard = props => {
  const evt = props.tournament.event;
  const status = props.tournament.status;
  const regs = () => {
    const now = todayIST();
    const window = (from, to, late) => {
      const start = parseLocalDate(evt?.[from]);
      if (now < start) return { before: evt[from] };
      if (now <= parseLocalDate(evt?.[to])) return { open: true };
      if (evt?.[late] && now <= parseLocalDate(evt[late]))
        return { late: true };
      return {};
    };
    const team = window(
      "team_registration_start_date",
      "team_registration_end_date",
      "team_late_penalty_end_date"
    );
    const player = window(
      "player_registration_start_date",
      "player_registration_end_date",
      "player_late_penalty_end_date"
    );
    const gray = "bg-gray-100 text-gray-600";
    if (team.before && team.before === player.before)
      return [[`Registration opens ${shortDate(team.before)}`, gray]];
    const chips = [
      [team, "Teams open", "Late team entry", "Teams from"],
      [player, "Players open", "Late player entry", "Players from"]
    ].flatMap(([w, open, late, from]) =>
      w.open
        ? [[open, "bg-field-green-50 text-field-green-700"]]
        : w.late
          ? [[late, "bg-field-marigold-50 text-field-marigold-700"]]
          : w.before
            ? [[`${from} ${shortDate(w.before)}`, gray]]
            : []
    );
    return chips.length ? chips : [["Registration closed", gray]];
  };
  return (
    <Card
      as={A}
      interactive
      href={tournamentLink(props.tournament)}
      class="flex flex-col gap-2"
    >
      <div class="flex flex-wrap gap-1.5">
        <Show when={evt?.type}>
          <span class={clsx(chip, divisionChip[evt.type])}>
            {divisionName[evt.type]}
          </span>
        </Show>
        <Show when={status === "SCH"}>
          <For each={regs()}>
            {([text, tone]) => <span class={clsx(chip, tone)}>{text}</span>}
          </For>
        </Show>
        <StatusChip status={status} startDate={evt?.start_date} />
        <Show when={evt?.is_iu_sanctioned}>
          <span
            aria-hidden="true"
            class={clsx(chip, "bg-field-indigo-50 text-field-indigo-700")}
          >
            <Icon
              path={checkBadge}
              class="h-4 w-4 shrink-0 text-field-indigo-500"
            />
            Sanctioned
          </span>
        </Show>
      </div>
      <TagChips event={evt} variant="card" />
      <div>
        <h5 class="line-clamp-3 font-display text-lg font-bold capitalize text-gray-900 [overflow-wrap:anywhere]">
          {evt.title}
          <Show when={evt?.is_iu_sanctioned}>
            <span class="sr-only">{SANCTIONED}</span>
          </Show>
        </h5>
        <Show when={evt?.series}>
          <p class="text-sm text-gray-600">
            Part of <span class="font-semibold">{evt?.series?.name}</span>
          </p>
        </Show>
      </div>
      <div class="space-y-1 pt-1 text-sm text-gray-600">
        <p class="flex items-center gap-1.5 capitalize">
          <Icon path={mapPin} aria-hidden="true" class="h-4 w-4 shrink-0" />
          {evt.location}
        </p>
        <p class="flex items-center gap-1.5">
          <Icon
            path={calendarDays}
            aria-hidden="true"
            class="h-4 w-4 shrink-0"
          />
          {dateRange(evt.start_date, evt.end_date)}
        </p>
      </div>
    </Card>
  );
};

const Tournaments = () => {
  // "" is this year and anything upcoming; otherwise one year's tournaments.
  // The year lives in the URL (?year=2025) so it survives back and sharing.
  const [searchParams, setSearchParams] = useSearchParams();
  // Anything but 1-4 digits above zero (?year=abc, 0, 10000) is the default view.
  const year = () => {
    const y = searchParams.year;
    return typeof y === "string" && /^\d{1,4}$/.test(y) && +y > 0
      ? String(+y)
      : "";
  };
  // A pill click replaces the entry: Back isn't a stack of years.
  const setYear = y =>
    setSearchParams({ year: y || undefined }, { replace: true, scroll: false });
  const tournamentsQuery = createQuery(
    () => ["tournament-cards", year()],
    () => fetchTournamentCards(year() ? `?year=${year()}` : ""),
    { keepPreviousData: true }
  );

  const [settled, setSettled] = createSignal(false);
  createEffect(() => {
    if (tournamentsQuery.data) setTimeout(() => setSettled(true), 1000);
  });

  const [showMixed, setShowMixed] = createSignal(true);
  const [showOpens, setShowOpens] = createSignal(true);
  const [showWomens, setShowWomens] = createSignal(true);

  // Tag filters live in the URL too (?surface=Beach&age=U24,U18&iu=1).
  // Values that aren't a tag's choices are ignored.
  const tagFilters = tournamentTags.filter(t => t.filter);
  const picked = tag => {
    const raw = searchParams[tag.name];
    if (typeof raw !== "string") return [];
    const valid = tag.options.map(o => o.value);
    return [...new Set(raw.split(","))].filter(v => valid.includes(v));
  };
  const iuOnly = () => searchParams.iu === "1";
  const activeFilters = () =>
    tagFilters.reduce((n, tag) => n + picked(tag).length, 0) +
    (iuOnly() ? 1 : 0);
  const setFilters = params =>
    setSearchParams(params, { replace: true, scroll: false });
  const toggleTag = (tag, value) => {
    const now = picked(tag);
    const next = now.includes(value)
      ? now.filter(v => v !== value)
      : [...now, value];
    setFilters({ [tag.name]: next.join(",") || undefined });
  };
  const clearFilters = () =>
    setFilters(
      Object.fromEntries(
        [...tagFilters.map(t => t.name), "iu"].map(k => [k, undefined])
      )
    );
  // Open on load when the link brought filters; after that it's the user's.
  const startOpen = activeFilters() > 0;
  const matchesTags = event =>
    (!iuOnly() || event?.is_iu_sanctioned === true) &&
    tagFilters.every(tag => {
      const p = picked(tag);
      return !p.length || p.includes(event?.[tag.name]);
    });

  // Newest first, whatever order the API sends.
  const yearOptions = () => [
    { value: "", label: "This year & upcoming" },
    ...[...(tournamentsQuery.data?.years ?? [])]
      .sort((x, y) => y - x)
      .map(y => ({ value: String(y), label: String(y) }))
  ];

  // The checked pill is the one tab stop; with none checked (an unlisted
  // year) it is the first, so the group can still be focused.
  const isTabStop = (o, i) =>
    year() === o.value ||
    (i === 0 && !yearOptions().some(x => x.value === year()));

  let pillsRef;
  // A deep-linked old year can start off-screen in the scrolling row.
  createEffect(() => {
    if (!tournamentsQuery.data?.years) return;
    pillsRef
      ?.querySelector(`[data-year="${year()}"]`)
      ?.scrollIntoView({ inline: "center", block: "nearest" });
  });

  const divisionOn = type =>
    ({ OPN: showOpens(), MXD: showMixed(), WMN: showWomens() })[type] ?? false;
  const shown = () =>
    (tournamentsQuery.data?.tournaments ?? []).filter(
      t =>
        t.status !== "DFT" && divisionOn(t.event?.type) && matchesTags(t.event)
    );

  const pill =
    "inline-flex min-h-[40px] shrink-0 snap-start items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-3.5 text-sm font-bold transition-colors duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500";
  const on = "bg-field-indigo-500 text-white";
  const off = "border border-gray-300 bg-white text-gray-900 hover:bg-gray-50";

  // A pill for a choice of many: its icon, its label and, when on, a check,
  // so its state isn't shown by colour alone.
  const Toggle = props => (
    <button
      type="button"
      aria-pressed={props.on}
      onClick={props.onClick}
      class={clsx(pill, props.on ? on : off)}
    >
      <Show when={props.icon}>
        <Icon
          path={props.icon}
          aria-hidden="true"
          class={clsx("h-5 w-5 shrink-0", !props.on && props.iconClass)}
        />
      </Show>
      {props.children}
      <Show when={props.on}>
        <Icon path={check} aria-hidden="true" class="h-4 w-4 shrink-0" />
      </Show>
    </button>
  );

  // Radiogroup: arrows move the selection, and only the selected pill is a tab stop.
  const onKeyDown = e => {
    const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    if (!(e.key in keys)) return;
    e.preventDefault();
    const opts = yearOptions();
    const i = opts.findIndex(o => o.value === year());
    const next = opts[(i + keys[e.key] + opts.length) % opts.length];
    setYear(next.value);
    e.currentTarget
      .querySelector(`[data-year="${next.value}"]`)
      ?.focus({ preventScroll: false });
  };

  const categories = [
    { label: "Mixed", on: showMixed, set: setShowMixed },
    { label: "Opens", on: showOpens, set: setShowOpens },
    { label: "Womens", on: showWomens, set: setShowWomens }
  ];

  return (
    <div>
      <PageTitle
        title="Tournaments"
        tone="saffron"
        sub="Find a tournament, register your team and follow the scores."
      />

      <Card>
        <div class="space-y-4">
          <FilterRow id="year-label" label="Year">
            <div
              ref={pillsRef}
              role="radiogroup"
              aria-labelledby="year-label"
              onKeyDown={onKeyDown}
              class="-mx-1 flex min-w-0 snap-x gap-2 overflow-x-auto px-1 py-0.5 [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
            >
              <For each={yearOptions()}>
                {(o, i) => (
                  <button
                    type="button"
                    role="radio"
                    data-year={o.value}
                    aria-checked={year() === o.value}
                    tabindex={isTabStop(o, i()) ? 0 : -1}
                    onClick={() => setYear(o.value)}
                    class={clsx(pill, year() === o.value ? on : off)}
                  >
                    {o.label}
                  </button>
                )}
              </For>
            </div>
          </FilterRow>
          <FilterRow id="category-label" label="Category">
            <div
              class="flex flex-wrap gap-2"
              role="group"
              aria-labelledby="category-label"
            >
              <For each={categories}>
                {c => (
                  <Toggle on={c.on()} onClick={() => c.set(!c.on())}>
                    {c.label}
                  </Toggle>
                )}
              </For>
            </div>
          </FilterRow>
        </div>

        <div class="mt-4 flex items-center justify-between gap-2 border-t border-gray-100 pt-2">
          <details
            id="more-filters"
            class="group min-w-0 flex-1"
            open={startOpen}
          >
            <summary class="inline-flex min-h-[44px] cursor-pointer list-none items-center gap-1.5 rounded-lg text-sm font-bold text-field-indigo-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500 [&::-webkit-details-marker]:hidden">
              <Icon
                path={chevronRight}
                aria-hidden="true"
                class="h-4 w-4 transition-transform duration-200 group-open:rotate-90 motion-reduce:transition-none"
              />
              More filters
              <Show when={activeFilters()}>
                <span class="rounded-full bg-field-indigo-500 px-2 py-0.5 text-xs font-bold text-white">
                  {activeFilters()}
                  <span class="sr-only"> active</span>
                </span>
              </Show>
            </summary>
            <div class="space-y-4 pb-1 pt-3">
              <FilterRow id="iu-label" label="Sanctioning">
                <div role="group" aria-labelledby="iu-label">
                  <Toggle
                    on={iuOnly()}
                    icon={checkBadge}
                    iconClass="text-field-indigo-500"
                    onClick={() =>
                      setFilters({ iu: iuOnly() ? undefined : "1" })
                    }
                  >
                    {SANCTIONED}
                  </Toggle>
                </div>
              </FilterRow>
              <For each={tagFilters}>
                {tag => (
                  <FilterRow id={`${tag.name}-label`} label={tag.label}>
                    <div
                      class="flex flex-wrap gap-2"
                      role="group"
                      aria-labelledby={`${tag.name}-label`}
                    >
                      <For each={tag.options}>
                        {o => (
                          <Toggle
                            on={picked(tag).includes(o.value)}
                            icon={o.icon}
                            onClick={() => toggleTag(tag, o.value)}
                          >
                            {o.label}
                          </Toggle>
                        )}
                      </For>
                    </div>
                  </FilterRow>
                )}
              </For>
            </div>
          </details>
          <Show when={activeFilters()}>
            <button
              type="button"
              onClick={clearFilters}
              class="min-h-[44px] shrink-0 self-start rounded-lg px-2 text-sm font-bold text-field-indigo-500 underline hover:no-underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500"
            >
              Clear filters
            </button>
          </Show>
        </div>
      </Card>

      <Show when={tournamentsQuery.isLoading}>
        <Loading label="Loading tournaments">
          <CardGridSkeleton count={6} class="mt-5" />
        </Loading>
      </Show>
      <Show when={tournamentsQuery.isError}>
        <LoadError
          illustrated
          role="alert"
          class="mt-8 text-center"
          message="Couldn't load the tournaments."
          onRetry={() => tournamentsQuery.refetch()}
        />
      </Show>
      <Show when={tournamentsQuery.data && shown().length === 0}>
        <EmptyState
          title={`No tournaments match these filters${year() ? ` in ${year()}` : " yet"}`}
          body="Try another year, category or filter."
        />
      </Show>
      <div
        aria-busy={tournamentsQuery.isFetching}
        class={clsx(
          "mt-5 grid grid-cols-1 gap-4 transition-opacity duration-200 motion-reduce:transition-none md:grid-cols-2 lg:grid-cols-3",
          !settled() && "stagger",
          tournamentsQuery.isFetching && "opacity-50"
        )}
      >
        <For each={shown()}>
          {tournament => <TournamentCard tournament={tournament} />}
        </For>
      </div>
    </div>
  );
};

export default Tournaments;
