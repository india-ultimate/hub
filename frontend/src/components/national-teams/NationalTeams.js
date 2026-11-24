import { A, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { card, focusRing } from "../../committees";
import { eventLine, placingClass, placingLabel } from "../../nationalTeams";
import { fetchNationalTeams } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";

const DIVISIONS = ["Mixed", "Open", "Women's"];
const AGES = [
  "Open",
  "U17",
  "U20",
  "U24",
  "Masters",
  "Grand Masters",
  "Great Grand Masters"
];
const SURFACES = ["Grass", "Beach", "Indoor"];

const Filter = props => (
  <div class="flex flex-col gap-1">
    <label
      for={props.id}
      class="text-sm font-medium text-gray-900 dark:text-white"
    >
      {props.label}
    </label>
    <select
      id={props.id}
      class={`min-h-[44px] w-full rounded-lg border border-gray-300 bg-white px-3 text-sm text-gray-900 dark:border-gray-600 dark:bg-gray-800 dark:text-white ${focusRing}`}
      onChange={e => props.onChange(e.target.value)}
    >
      <option value="">All {props.plural}</option>
      <For each={props.options}>
        {option => (
          <option value={option} selected={props.value === String(option)}>
            {option}
          </option>
        )}
      </For>
    </select>
  </div>
);

const NationalTeams = () => {
  const [params, setParams] = useSearchParams();
  const query = createQuery(
    () => ["national-teams"],
    () => fetchNationalTeams()
  );

  const years = () => [
    ...new Set(query.data?.map(s => s.event.start_date.slice(0, 4)))
  ];
  const matches = squad =>
    (!params.division || squad.division === params.division) &&
    (!params.age || squad.age === params.age) &&
    (!params.surface || squad.surface === params.surface) &&
    (!params.year || squad.event.start_date.startsWith(params.year));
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
  const set = key => value => setParams({ [key]: value || undefined });

  return (
    <div class="mx-auto max-w-3xl">
      <h1 class="mb-2 text-4xl font-bold text-blue-700 dark:text-white">
        India National Teams
      </h1>
      <p class="mb-6 text-lg text-gray-600 dark:text-gray-400">
        India's squads at international events.
      </p>
      <div class="mb-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Filter
          id="division"
          label="Division"
          plural="divisions"
          options={DIVISIONS}
          value={params.division}
          onChange={set("division")}
        />
        <Filter
          id="age"
          label="Age"
          plural="ages"
          options={AGES}
          value={params.age}
          onChange={set("age")}
        />
        <Filter
          id="surface"
          label="Surface"
          plural="surfaces"
          options={SURFACES}
          value={params.surface}
          onChange={set("surface")}
        />
        <Filter
          id="year"
          label="Year"
          plural="years"
          options={years()}
          value={params.year}
          onChange={set("year")}
        />
      </div>
      <Show when={query.isLoading}>
        <Loading label="Loading squads">
          <Bar class="h-7 w-64 max-w-full" />
          <Bar class="mt-3 h-36 w-full !rounded-xl" />
          <Bar class="mt-8 h-7 w-64 max-w-full" />
          <Bar class="mt-3 h-24 w-full !rounded-xl" />
        </Loading>
      </Show>
      <Show when={query.isError}>
        <p role="alert" class="text-red-700 dark:text-red-400">
          Couldn't load the squads. Please try again.
        </p>
      </Show>
      <Show when={query.data}>
        <For
          each={events()}
          fallback={
            <p class="text-gray-600 dark:text-gray-400">
              No squads match these filters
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
                        <span
                          class={`rounded-full px-2.5 py-1 text-sm font-semibold ${placingClass(squad.placing)}`}
                        >
                          {placingLabel(squad.placing)}
                        </span>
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
