import { A, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { ordinal } from "../../dates";
import {
  AGES,
  DIVISIONS,
  eventLine,
  placingClass,
  retryUnlessMissing,
  Select,
  SURFACES
} from "../../nationalTeams";
import { fetchNationalTeams } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { chip } from "../../ui";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";

const Filter = props => (
  <div class="flex flex-col gap-1">
    <label
      for={props.id}
      class="sr-only text-sm font-semibold text-gray-900 sm:not-sr-only"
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
      <PageTitle
        title="India national teams"
        tone="indigo"
        sub="India's squads at international events, newest first."
        actions={
          <Show when={store.data?.can_manage_national_teams}>
            <Button href="/national-teams/manage" variant="ghost">
              Manage squads
            </Button>
          </Show>
        }
      />
      <Card class="mb-6">
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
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
          <Button variant="ghost" size="sm" class="mt-3" onClick={clear}>
            Clear filters
          </Button>
        </Show>
      </Card>
      <Show when={query.isLoading}>
        <Loading label="Loading squads">
          <Bar class="h-7 w-64 max-w-full" />
          <Bar class="mt-3 h-36 w-full !rounded-2xl" />
          <Bar class="mt-8 h-7 w-64 max-w-full" />
          <Bar class="mt-3 h-24 w-full !rounded-2xl" />
        </Loading>
      </Show>
      <Show when={query.isError}>
        <LoadError
          illustrated
          role="alert"
          message="Couldn't load the squads."
          onRetry={() => query.refetch()}
        />
      </Show>
      <Show when={query.data}>
        <For
          each={events()}
          fallback={<EmptyState title="No squads match these filters." />}
        >
          {({ event, squads }) => (
            <section class="mb-8" aria-labelledby={`event-${event.slug}`}>
              <h2
                id={`event-${event.slug}`}
                class="font-display text-xl font-extrabold text-gray-900 [overflow-wrap:anywhere]"
              >
                {event.name}
                <Dot tone="saffron" />
              </h2>
              <p class="mb-3 text-sm text-gray-600">{eventLine(event)}</p>
              <ul class="stagger grid gap-3 sm:grid-cols-2">
                <For each={squads}>
                  {squad => (
                    <li>
                      <Card
                        as={A}
                        interactive
                        href={`/national-teams/${squad.slug}`}
                        class="flex h-full min-h-[44px] items-center justify-between gap-3 !py-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                      >
                        <span class="font-display font-bold text-gray-900">
                          {squad.name}
                        </span>
                        <Show when={squad.placing}>
                          <span
                            class={`${chip} ${placingClass(squad.placing)}`}
                          >
                            <span class="sr-only">Placed </span>
                            {ordinal(squad.placing)}
                          </span>
                        </Show>
                      </Card>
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
