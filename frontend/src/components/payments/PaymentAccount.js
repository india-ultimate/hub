import { useParams, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowDownTray, magnifyingGlass } from "solid-heroicons/outline";
import { createSignal, For, Match, onCleanup, Show, Switch } from "solid-js";

import { dayYear, ink, tint } from "../../homeTones";
import { inr } from "../../money";
import {
  fetchPaymentAccountTransactions,
  paymentAccountCsvUrl
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { chip as chipBase, fieldClass, selectClass, table } from "../../ui";
import Pagination from "../ticket/Pagination";
import Button from "../ui/Button";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import NotFound from "../ui/NotFound";
import PageTitle from "../ui/PageTitle";
import PaymentViewers from "./PaymentViewers";

const day = dayYear;

const STATUS_CHOICES = [
  ["paid", "Paid"],
  ["refunded", "Refunded"],
  ["all", "All"]
];

const chip = selected =>
  clsx(
    "inline-flex min-h-[44px] items-center rounded-full px-4 text-sm font-bold transition duration-150 ease-out focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 motion-reduce:transition-none",
    selected
      ? "bg-field-indigo-500 text-white"
      : "bg-gray-100 text-gray-800 hover:bg-gray-200"
  );

const muted = "text-sm text-gray-600";

// Status in words as well as colour, never colour alone
const StatusBadge = props => (
  <Switch>
    <Match when={props.row.status === "refunded"}>
      <span
        class={clsx(chipBase, "bg-field-marigold-50 text-field-marigold-700")}
      >
        ↺ Refunded
      </span>
    </Match>
    <Match when={props.row.refunded > 0}>
      <span
        class={clsx(chipBase, "bg-field-marigold-50 text-field-marigold-700")}
      >
        ✓ Paid · ↺ {inr(props.row.refunded)} back
      </span>
    </Match>
    <Match when={true}>
      <span class={clsx(chipBase, "bg-field-green-50 text-field-green-700")}>
        ✓ Paid
      </span>
    </Match>
  </Switch>
);

const What = props => (
  <>
    <span>
      {props.row.for}
      <Show when={props.row.days_late > 0}>
        {" "}
        (+{props.row.days_late} {props.row.days_late === 1 ? "day" : "days"}{" "}
        late)
      </Show>
    </span>
    <Show when={props.row.penalty_amount > 0}>
      <span class="block text-xs text-gray-600">
        {inr(props.row.base_amount)} + {inr(props.row.penalty_amount)} late
      </span>
    </Show>
    <Show when={props.row.players.length}>
      <details class="mt-1">
        <summary class="inline-flex min-h-[44px] cursor-pointer items-center rounded-lg text-xs font-semibold text-field-indigo-500 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2">
          {props.row.players.length}{" "}
          {props.row.players.length === 1 ? "person" : "people"}
        </summary>
        <p class="mt-1 text-xs">{props.row.players.join(", ")}</p>
      </details>
    </Show>
  </>
);

const TILES = ["green", "saffron", "indigo", "peacock", "marigold"];

const Totals = props => (
  <div>
    <dl class="grid grid-cols-2 gap-2 sm:grid-cols-5 md:gap-3">
      <For
        each={[
          ["Collected", inr(props.totals.collected)],
          ["Refunded", inr(props.totals.refunded)],
          ["Net", inr(props.totals.net)],
          ["Teams paid", props.totals.teams_paid],
          ["Players paid", props.totals.players_paid]
        ]}
      >
        {([label, value], i) => (
          <div
            class={clsx(
              "min-w-0 rounded-2xl p-3 md:p-4",
              tint[TILES[i()]],
              i() === 4 && "col-span-2 sm:col-span-1"
            )}
          >
            <dt class={clsx("text-xs font-bold md:text-sm", ink[TILES[i()]])}>
              {label}
            </dt>
            <dd
              class={clsx(
                "mt-0.5 font-display text-xl font-extrabold tabular-nums md:text-2xl",
                ink[TILES[i()]]
              )}
            >
              {value}
            </dd>
          </div>
        )}
      </For>
    </dl>
    <p class={clsx(muted, "mt-2")}>
      Net is before Razorpay's fees. Your settlement report has the final
      amount.
    </p>
  </div>
);

const PaymentAccount = () => {
  const routeParams = useParams();
  const [params, setParams] = useSearchParams();
  const [draft, setDraft] = createSignal(params.q ?? "");
  let timer;
  onCleanup(() => clearTimeout(timer));

  const filters = () => ({
    slug: routeParams.slug,
    event: params.event ? Number(params.event) : null,
    status: params.status || "paid",
    q: params.q ?? "",
    page: Math.max(1, Number(params.page) || 1)
  });

  const query = createQuery(
    () => ["payment-account", filters()],
    () => fetchPaymentAccountTransactions(filters()),
    { keepPreviousData: true, retry: false }
  );

  const data = () => query.data;
  const pages = () => (data() ? Math.ceil(data().count / data().page_size) : 0);
  const update = (changes, options) =>
    setParams({ page: null, ...changes }, options);

  const search = value => {
    setDraft(value);
    clearTimeout(timer);
    timer = setTimeout(
      () => update({ q: value.trim() || null }, { replace: true }),
      300
    );
  };

  return (
    <div class="mx-auto max-w-6xl space-y-5 pb-8">
      <Switch>
        <Match when={query.error?.message === "not-found"}>
          <NotFound
            title="Not found"
            body="There is no payments page here, or you have not been given access to it."
            action={<Button href="/dashboard">Back to your dashboard</Button>}
          />
        </Match>
        <Match when={query.isError}>
          <LoadError
            illustrated
            message="The payments could not be loaded. Please try again in a moment."
            onRetry={() => query.refetch()}
          />
        </Match>
        <Match when={!data()}>
          <Loading label="Loading payments">
            <Bar class="h-8 w-64 md:h-9" />
            <Bar class="mt-2 h-5 w-80 max-w-full" />
            <Bar class="mt-5 h-11 w-full !rounded-xl" />
            <Bar class="mt-5 h-72 w-full !rounded-2xl" />
          </Loading>
        </Match>
        <Match when={data()}>
          <PageTitle
            tone="green"
            quiet
            title={data().account.name}
            sub="Payments collected into your Razorpay account"
            actions={
              <Show when={data().account.is_test_mode}>
                <span
                  class={clsx(
                    chipBase,
                    "bg-field-marigold-50 uppercase tracking-wide text-field-marigold-700"
                  )}
                >
                  Test mode
                </span>
              </Show>
            }
          />

          <Show when={data().account.is_manager}>
            <div class="flex flex-wrap gap-2">
              <Button
                variant="ghost"
                href={`/payments/${routeParams.slug}/setup?update=keys`}
              >
                Update keys
              </Button>
              <Button
                variant="ghost"
                href={`/payments/${routeParams.slug}/setup?update=secret`}
              >
                New webhook secret
              </Button>
            </div>
            <PaymentViewers slug={routeParams.slug} />
          </Show>

          <Show
            when={data().events.length}
            fallback={
              <EmptyState
                title="No payments yet"
                body="They appear here as teams and players pay."
              />
            }
          >
            <div class="flex flex-col gap-3 lg:flex-row lg:items-center">
              <label class="sr-only" for="payments-event">
                Tournament
              </label>
              <select
                id="payments-event"
                class={`${selectClass} lg:!w-auto`}
                value={data().event}
                onChange={e => update({ event: e.currentTarget.value })}
              >
                <For each={data().events}>
                  {event => <option value={event.id}>{event.title}</option>}
                </For>
              </select>
              <div class="flex gap-2" role="group" aria-label="Status">
                <For each={STATUS_CHOICES}>
                  {([value, label]) => (
                    <button
                      type="button"
                      class={chip(filters().status === value)}
                      aria-pressed={filters().status === value}
                      onClick={() =>
                        update({ status: value === "paid" ? null : value })
                      }
                    >
                      {label}
                    </button>
                  )}
                </For>
              </div>
              <div class="relative flex-1">
                <label for="payments-search" class="sr-only">
                  Search payments
                </label>
                <Icon
                  path={magnifyingGlass}
                  class="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-600"
                  aria-hidden="true"
                />
                <input
                  id="payments-search"
                  type="search"
                  value={draft()}
                  onInput={e => search(e.currentTarget.value)}
                  placeholder="Team, payer or payment ID"
                  autocomplete="off"
                  class={`${fieldClass} !h-11 !py-2 !pl-10 !text-sm`}
                />
              </div>
              <Button
                as="a"
                variant="ghost"
                href={paymentAccountCsvUrl({
                  ...filters(),
                  event: data().event
                })}
              >
                <Icon path={arrowDownTray} class="h-5 w-5" aria-hidden="true" />
                Export CSV
              </Button>
            </div>

            <Totals totals={data().totals} />

            <Show
              when={data().results.length}
              fallback={<EmptyState title="No payments match these filters" />}
            >
              {/* Cards on a phone or tablet */}
              <ul class="space-y-3 lg:hidden">
                <For each={data().results}>
                  {row => (
                    <Card as="li">
                      <div class="flex items-start justify-between gap-3">
                        <span class="font-bold text-gray-900">{row.team}</span>
                        <span class="font-bold tabular-nums text-gray-900">
                          {inr(row.amount)}
                        </span>
                      </div>
                      <p class="mt-1 text-sm text-gray-600">
                        {row.payer.name} · <What row={row} />
                      </p>
                      <div class="mt-2 flex items-center justify-between gap-3">
                        <StatusBadge row={row} />
                        <span class={clsx(muted, "text-xs")}>
                          {day(row.date)}
                        </span>
                      </div>
                      <p class="mt-1 break-all font-mono text-xs text-gray-600">
                        {row.payment_id}
                      </p>
                    </Card>
                  )}
                </For>
              </ul>
              {/* A table on anything wider */}
              <div class={`hidden lg:block ${table.wrap}`}>
                <table class={`${table.table} tabular-nums`}>
                  <thead class="bg-gray-50 text-xs font-semibold uppercase tracking-wider text-gray-600">
                    <tr>
                      <th scope="col" class="px-4 py-3">
                        Date
                      </th>
                      <th scope="col" class="px-4 py-3">
                        Team
                      </th>
                      <th scope="col" class="px-4 py-3">
                        Paid by
                      </th>
                      <th scope="col" class="px-4 py-3">
                        For
                      </th>
                      <th scope="col" class="px-4 py-3 text-right">
                        Amount
                      </th>
                      <th scope="col" class="px-4 py-3">
                        Status
                      </th>
                      <th scope="col" class="px-4 py-3">
                        Payment ID
                      </th>
                    </tr>
                  </thead>
                  <tbody class={table.body}>
                    <For each={data().results}>
                      {row => (
                        <tr class="align-top">
                          <td class="whitespace-nowrap px-4 py-3">
                            {day(row.date)}
                          </td>
                          <td class="px-4 py-3 font-semibold text-gray-900">
                            {row.team}
                          </td>
                          <td class="px-4 py-3">{row.payer.name}</td>
                          <td class="px-4 py-3">
                            <What row={row} />
                          </td>
                          <td class="whitespace-nowrap px-4 py-3 text-right font-bold text-gray-900">
                            {inr(row.amount)}
                          </td>
                          <td class="px-4 py-3">
                            <StatusBadge row={row} />
                          </td>
                          <td class="px-4 py-3 font-mono text-xs text-gray-600">
                            {row.payment_id}
                          </td>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
              </div>
              <Pagination
                page={filters().page}
                pages={pages()}
                onChange={p =>
                  setParams({ page: p === 1 ? null : p }, { scroll: true })
                }
              />
            </Show>
          </Show>
        </Match>
      </Switch>
    </div>
  );
};

export default PaymentAccount;
