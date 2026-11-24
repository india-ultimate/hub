import { A, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { card, focusRing, secondaryButton } from "../../committees";
import {
  AGES,
  DIVISIONS,
  eventLine,
  linkClass,
  placingClass,
  placingLabel,
  placingText,
  retryUnlessMissing,
  Select,
  SURFACES
} from "../../nationalTeams";
import { fetchNationalTeams } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";

const Filter = props => (
  <div class="flex flex-col gap-1">
    <label
      for={props.id}
      class="sr-only text-sm font-medium text-gray-900 dark:text-white sm:not-sr-only"
    >
      {props.label}
    </label>
    <Select
      id={props.id}
      all={`All ${props.plural}`}
      options={props.options}
      value={props.value}
      onChange={props.onChange}
    />
  </div>
);

const NationalTeams = () => {
  const [params, setParams] = useSearchParams();
  const [store] = useStore();
  const query = createQuery(
    () => ["national-teams"],
    () => fetchNationalTeams(),
    { retry: retryUnlessMissing }
  );

  const years = () => [
    ...new Set(query.data?.map(s => s.event.start_date.slice(0, 4)))
  ];
  const active = (key, options) =>
    options.includes(params[key]) ? params[key] : undefined;
  const division = () => active("division", DIVISIONS);
  const age = () => active("age", AGES);
  const surface = () => active("surface", SURFACES);
  const year = () => active("year", years());
  const filtered = () => division() || age() || surface() || year();
  const matches = squad =>
    (!division() || squad.division === division()) &&
    (!age() || squad.age === age()) &&
    (!surface() || squad.surface === surface()) &&
    (!year() || squad.event.start_date.startsWith(year()));
  const events = () => {
    const grouped = new Map();
    query.data?.filter(matches).forEach(squad => {
      const slug = squad.event.slug;
      grouped.set(slug, {
        event: squad.event,
        squads: [...(grouped.get(slug)?.squads ?? []), squad]
      });
    });
    return [...grouped.values()];
  };
  const set = key => value =>
    setParams({ [key]: value || undefined }, { replace: true });
  const clear = () =>
    setParams(
      {
        division: undefined,
        age: undefined,
        surface: undefined,
        year: undefined
      },
      { replace: true }
    );

  return (
    <div class="mx-auto max-w-3xl">
      <div class="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 class="mb-2 text-4xl font-bold text-blue-700 dark:text-white">
            India National Teams
          </h1>
          <p class="text-lg text-gray-600 dark:text-gray-400">
            India's squads at international events, newest first.
          </p>
        </div>
        <Show when={store.data?.can_manage_national_teams}>
          <A href="/national-teams/manage" class={secondaryButton}>
            Manage squads
          </A>
        </Show>
      </div>
      <div class="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Filter
          id="division"
          label="Division"
          plural="divisions"
          options={DIVISIONS}
          value={division()}
          onChange={set("division")}
        />
        <Filter
          id="age"
          label="Age"
          plural="ages"
          options={AGES}
          value={age()}
          onChange={set("age")}
        />
        <Filter
          id="surface"
          label="Surface"
          plural="surfaces"
          options={SURFACES}
          value={surface()}
          onChange={set("surface")}
        />
        <Filter
          id="year"
          label="Year"
          plural="years"
          options={years()}
          value={year()}
          onChange={set("year")}
        />
      </div>
      <Show when={filtered()}>
        <button type="button" class={`${linkClass} mb-4`} onClick={clear}>
          Clear filters
        </button>
      </Show>
      <Show when={query.isLoading}>
        <Loading label="Loading squads">
          <Bar class="h-7 w-64 max-w-full" />
          <Bar class="mt-3 h-36 w-full !rounded-xl" />
          <Bar class="mt-8 h-7 w-64 max-w-full" />
          <Bar class="mt-3 h-24 w-full !rounded-xl" />
        </Loading>
      </Show>
      <Show when={query.isError}>
        <p role="alert" class="mb-3 text-red-700 dark:text-red-400">
          Couldn't load the squads. Please try again.
        </p>
        <button
          type="button"
          class={secondaryButton}
          onClick={() => query.refetch()}
        >
          Try again
        </button>
      </Show>
      <Show when={query.data}>
        <For
          each={events()}
          fallback={
            <p class="text-gray-600 dark:text-gray-400">
              No squads match these filters.
            </p>
          }
        >
          {({ event, squads }) => (
            <section class="mb-8" aria-labelledby={`event-${event.slug}`}>
              <h2
                id={`event-${event.slug}`}
                class="text-xl font-semibold text-blue-700 dark:text-white"
              >
                {event.name}
              </h2>
              <p class="mb-3 text-sm text-gray-600 dark:text-gray-400">
                {eventLine(event)}
              </p>
              <ul
                class={`${card} divide-y divide-gray-200 !p-0 dark:divide-gray-700`}
              >
                <For each={squads}>
                  {squad => (
                    <li>
                      <A
                        href={`/national-teams/${squad.slug}`}
                        class={`flex min-h-[44px] items-center justify-between gap-3 px-4 py-2 first:rounded-t-xl last:rounded-b-xl hover:bg-gray-50 dark:hover:bg-gray-700 ${focusRing}`}
                      >
                        <span class="font-medium text-gray-900 dark:text-white">
                          {squad.name}
                        </span>
                        <Show when={squad.placing}>
                          <span
                            class={`rounded-full px-2.5 py-1 text-sm font-semibold ${placingClass(squad.placing)}`}
                          >
                            <span class="sr-only">
                              {placingText(squad.placing)}
                            </span>
                            <span aria-hidden="true">
                              {placingLabel(squad.placing)}
                            </span>
                          </span>
                        </Show>
                      </A>
                    </li>
                  )}
                </For>
              </ul>
            </section>
          )}
        </For>
      </Show>
    </div>
  );
};

export default NationalTeams;
