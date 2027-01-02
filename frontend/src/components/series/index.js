import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { arrowUpRight } from "solid-heroicons/solid";
import { calendarDays } from "solid-heroicons/solid-mini";
import { For, Show } from "solid-js";

import { dateRange } from "../../homeTones";
import { fetchSeasons } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";
import SeriesChips from "./SeriesChips";

const SeriesCard = props => (
  <Card
    as={A}
    interactive
    href={`/series/${props.series?.slug}`}
    class="flex flex-col gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
  >
    <div class="flex items-start justify-between gap-2">
      <h4 class="font-display text-lg font-bold text-gray-900 [overflow-wrap:anywhere]">
        {props.series.name}
      </h4>
      <Icon
        path={arrowUpRight}
        aria-hidden="true"
        class="mt-1 h-5 w-5 flex-none text-gray-600"
        stroke-width="10"
      />
    </div>
    <p class="flex items-center gap-1.5 text-sm text-gray-600">
      <Icon path={calendarDays} aria-hidden="true" class="h-4 w-4 flex-none" />
      {dateRange(props.series.start_date, props.series.end_date)}
    </p>
    <SeriesChips series={props.series} />
  </Card>
);

const AllSeries = () => {
  const seasonsQuery = createQuery(() => ["seasons"], fetchSeasons);
  const seasons = () =>
    (Array.isArray(seasonsQuery.data) ? seasonsQuery.data : []).filter(
      s => s?.series?.length !== 0
    );

  return (
    <div class="mx-auto max-w-4xl">
      <PageTitle
        title="Series"
        tone="peacock"
        sub="Season-long series and their events."
      />

      <Show when={seasonsQuery.isLoading}>
        <Loading label="Loading series">
          <Bar class="h-[60px] w-full !rounded-2xl" />
          <Bar class="mt-4 h-[118px] w-full !rounded-2xl" />
          <Bar class="mt-4 h-[118px] w-full !rounded-2xl" />
        </Loading>
      </Show>
      <Show when={seasonsQuery.isError}>
        <LoadError
          illustrated
          role="alert"
          message="Couldn't load the series."
          onRetry={() => seasonsQuery.refetch()}
        />
      </Show>
      <Show when={seasonsQuery.isSuccess && !seasons().length}>
        <EmptyState title="No series yet" />
      </Show>
      <For each={seasons()}>
        {season => (
          <details open class="group mb-4 open:mb-8">
            <summary class="custom flex min-h-[56px] cursor-pointer items-center rounded-2xl border border-gray-200 bg-white py-3 pl-4 pr-12 transition-colors duration-150 hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2">
              <h3 class="font-display text-xl font-extrabold text-gray-900">
                {season?.name}
              </h3>
            </summary>
            <div class="stagger mt-3 grid gap-3 sm:grid-cols-2">
              <For each={season?.series}>
                {series => <SeriesCard series={series} />}
              </For>
            </div>
          </details>
        )}
      </For>
    </div>
  );
};

export default AllSeries;
