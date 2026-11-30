import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Match, Switch } from "solid-js";

import { electionPhase } from "../../elections";
import { dateRange, istDay } from "../../homeTones";
import { fetchElections } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";
import PhaseChip from "./PhaseChip";

const ElectionsPage = () => {
  const electionsQuery = createQuery({
    queryKey: () => ["elections"],
    queryFn: fetchElections
  });

  return (
    <div class="container mx-auto px-4 py-8">
      <PageTitle
        title="Elections"
        tone="indigo"
        sub="Votes for India Ultimate roles."
      />

      <Switch>
        <Match when={electionsQuery.isLoading}>
          <Loading label="Loading elections">
            <div class="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              <Bar class="h-[152px] w-full !rounded-2xl" />
              <Bar class="h-[152px] w-full !rounded-2xl" />
              <Bar class="h-[152px] w-full !rounded-2xl" />
            </div>
          </Loading>
        </Match>
        <Match when={electionsQuery.error}>
          <LoadError
            illustrated
            role="alert"
            message={electionsQuery.error.message}
            onRetry={() => electionsQuery.refetch()}
          />
        </Match>
        <Match when={electionsQuery.data?.length === 0}>
          <EmptyState
            title="No elections yet"
            body="When India Ultimate holds a vote, it will be listed here."
          />
        </Match>
        <Match when={electionsQuery.data}>
          <div class="stagger grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            <For each={electionsQuery.data}>
              {election => (
                <Card
                  as={A}
                  interactive
                  href={`/election/${election.id}`}
                  class="block"
                >
                  <div class="mb-3 flex items-start justify-between gap-3">
                    <h2 class="font-display text-xl font-bold text-gray-900 [overflow-wrap:anywhere]">
                      {election.title}
                    </h2>
                    <PhaseChip phase={electionPhase(election)} />
                  </div>
                  <p class="mb-3 line-clamp-3 text-gray-600">
                    {election.description}
                  </p>
                  <p class="text-sm font-semibold text-gray-600">
                    {dateRange(
                      istDay(election.start_date),
                      istDay(election.end_date)
                    )}
                  </p>
                </Card>
              )}
            </For>
          </div>
        </Match>
      </Switch>
    </div>
  );
};

export default ElectionsPage;
