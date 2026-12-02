import { createQuery } from "@tanstack/solid-query";
import { For, Match, Show, Switch } from "solid-js";

import { shortDate } from "../../homeTones";
import { fetchTicketStats } from "../../queries";
import { STATUSES } from "../../tickets";
import Button from "../ui/Button";
import Card from "../ui/Card";
import DiscSpinner from "../ui/DiscSpinner";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";

const Stat = props => (
  <Card>
    <dt class="text-sm text-gray-600">{props.label}</dt>
    <dd class="mt-1 font-display text-3xl font-extrabold text-gray-900">
      {props.value}
    </dd>
    <Show when={props.note}>
      <dd class="mt-1 text-sm text-gray-600">{props.note}</dd>
    </Show>
  </Card>
);

const duration = hours =>
  hours < 48 ? `${hours} h` : `${Math.round(hours / 2.4) / 10} days`;

const hours = spread => (spread ? duration(spread.median) : "No data");

const Cell = props => (
  <td class="px-3 py-3 text-right tabular-nums">{props.children}</td>
);

const Stats = props => (
  <div class="space-y-6">
    <dl class="grid grid-cols-2 gap-3 md:grid-cols-4">
      <For each={Object.entries(STATUSES)}>
        {([key, status]) => (
          <Stat label={status.label} value={props.data.by_status[key]} />
        )}
      </For>
      <Stat
        label="Open over 3 business days"
        value={props.data.open_over_three_business_days}
      />
    </dl>

    <dl class="grid gap-3 md:grid-cols-2">
      <Stat
        label="Median time to resolve"
        value={hours(props.data.hours_to_resolve)}
        note={
          props.data.hours_to_resolve
            ? `90th percentile ${duration(props.data.hours_to_resolve.p90)}, over ${props.data.resolved_count} resolved tickets`
            : "Only tickets resolved since this was recorded are counted"
        }
      />
      <Stat
        label="Median time to first reply"
        value={hours(props.data.hours_to_first_reply)}
        note={
          props.data.hours_to_first_reply
            ? `90th percentile ${duration(props.data.hours_to_first_reply.p90)}, over ${props.data.first_reply_count} tickets`
            : "No resolved ticket has had a reply from a handler yet"
        }
      />
    </dl>

    <div class="grid items-start gap-6 lg:grid-cols-2">
      <Card>
        <h2 class="font-display text-lg font-bold text-gray-900">
          By category
        </h2>
        <ul class="mt-2 divide-y divide-gray-100 text-sm">
          <For each={props.data.by_category}>
            {row => (
              <li class="flex min-h-[44px] items-center justify-between gap-3">
                <span>{row.name}</span>
                <span class="font-bold tabular-nums">{row.count}</span>
              </li>
            )}
          </For>
        </ul>
      </Card>

      <Card class="overflow-x-auto">
        <h2 class="font-display text-lg font-bold text-gray-900">
          The last 12 weeks
        </h2>
        <table class="mt-2 w-full text-sm">
          <thead>
            <tr class="border-b border-gray-200 text-gray-600">
              <th scope="col" class="px-3 py-3 text-left font-semibold">
                Week of
              </th>
              <th scope="col" class="px-3 py-3 text-right font-semibold">
                Opened
              </th>
              <th scope="col" class="px-3 py-3 text-right font-semibold">
                Resolved
              </th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <For each={[...props.data.weekly].reverse()}>
              {week => (
                <tr>
                  <th scope="row" class="px-3 py-3 text-left font-normal">
                    {shortDate(week.week_start)}
                  </th>
                  <Cell>{week.opened}</Cell>
                  <Cell>{week.resolved}</Cell>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </Card>
    </div>
  </div>
);

const TicketStats = () => {
  const statsQuery = createQuery(() => ["ticket-stats"], fetchTicketStats);

  return (
    <div class="mx-auto max-w-5xl">
      <PageTitle
        title="Help Center stats"
        sub="Every ticket, private ones included. Only staff can see this page."
        actions={
          <Button variant="ghost" href="/tickets">
            Back to tickets
          </Button>
        }
      />
      <Switch>
        <Match when={statsQuery.data}>
          <Stats data={statsQuery.data} />
        </Match>
        <Match when={statsQuery.isError}>
          <Card>
            <LoadError
              illustrated
              role="alert"
              message="Couldn't load the stats."
              onRetry={() => statsQuery.refetch()}
            />
          </Card>
        </Match>
        <Match when={true}>
          <div class="flex justify-center py-10">
            <DiscSpinner standalone size={32} />
          </div>
        </Match>
      </Switch>
    </div>
  );
};

export default TicketStats;
