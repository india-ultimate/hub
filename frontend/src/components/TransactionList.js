import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { createEffect, createSignal, For, Show, Suspense } from "solid-js";

import { transactionTypes } from "../constants";
import { dayYear } from "../homeTones";
import { inr } from "../money";
import {
  fetchAllInvalidManualTransactions,
  fetchAllManualTransactions,
  fetchTransactions
} from "../queries";
import TransactionsSkeleton from "../skeletons/Transactions";
import { chip, chipTone, table } from "../ui";
import { getLabel } from "../utils";
import TransactionPlayersList from "./TransactionPlayersList";
import Button from "./ui/Button";
import EmptyState from "./ui/EmptyState";
import LoadError from "./ui/LoadError";

const isDone = transaction =>
  transaction.validated || transaction.status === "completed";

const TransactionList = props => {
  const [query, setQuery] = createSignal();

  createEffect(() => {
    const _ts = props.ts; // Added to trigger a refetch if required
    const q = createQuery(
      () => ["transactions", !!props.admin, !!props.onlyInvalid],
      props.admin
        ? props.onlyInvalid
          ? fetchAllInvalidManualTransactions
          : fetchAllManualTransactions
        : fetchTransactions,
      {
        refetchOnWindowFocus: false,
        staleTime: 0
      }
    );
    setQuery(q);
  });

  const renderWhatsappLink = phone => (
    <a
      class="-my-3 inline-block whitespace-nowrap py-3 font-semibold text-field-indigo-500 underline-offset-4 after:content-['_↗'] hover:underline"
      href={`https://api.whatsapp.com/send?phone=${phone.slice(1)}`}
    >
      {phone}
    </a>
  );

  const getPaidBy = user => (
    <>
      {user.first_name} {user.last_name}
      <Show when={props.admin && user.phone}>
        <span class="block">{renderWhatsappLink(user.phone)}</span>
      </Show>
    </>
  );

  const th = "px-4 py-3";

  return (
    <div>
      <Show when={!query()?.isError && query()?.data?.length !== 0}>
        <div class={table.wrap}>
          <table class={`${table.table} tabular-nums`}>
            <thead class="bg-gray-50 text-xs font-semibold uppercase tracking-wider text-gray-600">
              <tr>
                <th scope="col" class={th}>
                  Date
                </th>
                <th scope="col" class={th}>
                  Amount
                </th>
                <th scope="col" class={th}>
                  Paid By
                </th>
                <th scope="col" class={th}>
                  Players
                </th>
                <th scope="col" class={th}>
                  Annual / Event
                </th>
                <th scope="col" class={th}>
                  Transaction ID
                </th>
                <th scope="col" class={th}>
                  Receipt
                </th>
                <th scope="col" class={th}>
                  Transaction Type
                </th>
                <Show when={props.admin}>
                  <th scope="col" class={th}>
                    Validate
                  </th>
                </Show>
              </tr>
            </thead>
            <tbody class={table.body}>
              <Suspense fallback={<TransactionsSkeleton />}>
                <For each={query()?.data}>
                  {transaction => {
                    let date = dayYear(transaction.payment_date);
                    let nPlayers = transaction.players?.length;
                    const bgColor = isDone(transaction)
                      ? "bg-field-green-50"
                      : "bg-field-marigold-50";

                    return (
                      <tr class={`${bgColor} align-top text-gray-900`}>
                        <th
                          scope="row"
                          class="whitespace-nowrap px-4 py-3 font-medium text-gray-900"
                        >
                          {date}
                        </th>
                        <td class="whitespace-nowrap px-4 py-3 font-bold">
                          {inr(transaction.amount)}
                          <span
                            class={`${chip} ml-2 ${isDone(transaction) ? chipTone.green : chipTone.live}`}
                          >
                            {isDone(transaction) ? "Validated" : "Pending"}
                          </span>
                        </td>
                        <td class="px-4 py-3">{getPaidBy(transaction.user)}</td>
                        <td class="px-4 py-3">
                          <Show
                            when={nPlayers !== 1}
                            fallback={transaction.players[0]}
                          >
                            <TransactionPlayersList
                              players={transaction.players}
                            />
                          </Show>
                        </td>
                        <td class="px-4 py-3">
                          {transaction.event?.title || "Annual"}
                        </td>
                        <td class="px-4 py-3">
                          {transaction.transaction_id || "—"}
                        </td>
                        <td class="px-4 py-3">
                          <Show when={transaction.receipt_id} fallback="—">
                            <A
                              href={`/receipts/${transaction.receipt_id}`}
                              class="font-mono font-semibold text-field-indigo-500 underline hover:no-underline"
                            >
                              {transaction.receipt_number}
                            </A>
                          </Show>
                        </td>
                        <td class="px-4 py-3">
                          {getLabel(transactionTypes, transaction.type)}
                        </td>
                        <Show when={props.admin}>
                          <td class="px-4 py-3">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => props.onValidate(transaction)}
                            >
                              Validate
                            </Button>
                          </td>
                        </Show>
                      </tr>
                    );
                  }}
                </For>
              </Suspense>
            </tbody>
          </table>
        </div>
      </Show>
      <Show when={query()?.isError}>
        <LoadError
          illustrated
          role="alert"
          error={query().error}
          onRetry={() => query().refetch()}
        />
      </Show>
      <Show when={query()?.isSuccess && !query().data?.length}>
        <EmptyState title="No transactions to show" />
      </Show>
    </div>
  );
};

export default TransactionList;
