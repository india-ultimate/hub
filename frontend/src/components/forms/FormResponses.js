import { useParams } from "@solidjs/router";
import { createQuery, useQueryClient } from "@tanstack/solid-query";
import { documentText } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Show, Suspense } from "solid-js";

import { dayTime } from "../../homeTones";
import { inr } from "../../money";
import {
  downloadFormResponsesCsv,
  fetchForm,
  fetchFormResponses,
  refundAllFormResponses,
  refundFormResponse,
  updateForm
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import Breadcrumbs from "../Breadcrumbs";
import Modal from "../Modal";
import Button from "../ui/Button";

// A payment with no refund, or whose refund failed, can still be refunded.
const refundable = resp =>
  resp.has_payment &&
  (resp.refund_status === null || resp.refund_status === "failed");

const REFUND_BADGES = {
  pending: ["Refund pending", "bg-amber-100 text-amber-900"],
  refunded: ["Refunded", "bg-gray-200 text-gray-800"],
  failed: ["Refund failed", "bg-red-100 text-red-800"]
};

const RefundBadge = props => (
  <Show when={REFUND_BADGES[props.status]}>
    {badge => (
      <span
        class={`inline-block whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ${badge()[1]}`}
      >
        {badge()[0]}
      </span>
    )}
  </Show>
);

// Asks for a reason before money goes back. `request` is null, or
// { title, confirm, run(reason) }.
const RefundDialog = props => {
  let dialog;
  const [reason, setReason] = createSignal("");

  createEffect(() => {
    if (props.request() && !dialog.open) {
      setReason("");
      dialog.showModal();
    }
    if (!props.request() && dialog.open) dialog.close();
  });

  return (
    <Modal
      ref={el => {
        dialog = el;
        el.addEventListener("close", props.close);
      }}
      title={
        <span class="font-semibold text-gray-900">
          {props.request()?.title}
        </span>
      }
      close={props.close}
    >
      <Show when={props.request()}>
        {request => (
          <form
            class="space-y-4"
            onSubmit={e => {
              e.preventDefault();
              if (!reason().trim()) return;
              request().run(reason().trim());
              props.close();
            }}
          >
            <p class="text-sm">
              Razorpay sends the money back to how they paid. Hub doesn't email
              them about it, so let them know. This can't be undone.
            </p>
            <label class="block text-sm font-medium text-gray-900">
              Reason
              <textarea
                required
                rows="2"
                value={reason()}
                onInput={e => setReason(e.currentTarget.value)}
                placeholder="Tryouts cancelled"
                class="mt-1 block w-full rounded-lg border border-gray-300 p-2 text-base text-gray-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </label>
            <div class="flex flex-wrap justify-end gap-2">
              <Button variant="ghost" onClick={props.close}>
                Keep payments
              </Button>
              <Button
                type="submit"
                variant="danger"
                disabled={!reason().trim()}
              >
                {request().confirm}
              </Button>
            </div>
          </form>
        )}
      </Show>
    </Modal>
  );
};

const ResponsesSkeleton = () => (
  <Loading label="Loading responses" class="mt-6 space-y-3">
    <Bar class="h-32 w-full !rounded-lg" />
    <Bar class="h-32 w-full !rounded-lg" />
  </Loading>
);

const FormResponses = () => {
  const params = useParams();
  const queryClient = useQueryClient();
  const [actionStatus, setActionStatus] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [store] = useStore();
  const [refundRequest, setRefundRequest] = createSignal(null);
  const [refundNote, setRefundNote] = createSignal("");

  const formQuery = createQuery(
    () => ["form", params.slug],
    () => fetchForm(params.slug),
    { refetchOnWindowFocus: false }
  );

  const responsesQuery = createQuery(
    () => ["form-responses", params.slug],
    () => fetchFormResponses(params.slug),
    { refetchOnWindowFocus: false }
  );

  const renderAnswer = value =>
    Array.isArray(value)
      ? value.join(", ")
      : value === "" || value === undefined
        ? "-"
        : value;

  const toggleAcceptingSubmissions = async () => {
    const form = formQuery.data;
    if (!form || busy()) return;

    setBusy(true);
    setActionStatus("");
    try {
      await updateForm({
        slug: params.slug,
        data: {
          title: form.title,
          description: form.description,
          sections: form.sections,
          fields: form.fields,
          payment_amount: form.payment_amount,
          closes_at: form.closes_at,
          is_active: !form.is_active
        }
      });
      await queryClient.invalidateQueries(["form", params.slug]);
      await queryClient.invalidateQueries(["forms"]);
      await queryClient.invalidateQueries(["calendar"]);
    } catch (err) {
      setActionStatus(`Error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const canRefund = resp => store.data.is_staff && refundable(resp);
  const toRefund = () => (responsesQuery.data || []).filter(refundable);
  const peopleCount = n => (n === 1 ? "1 person" : `${n} people`);

  const refund = async (run, summarise) => {
    setBusy(true);
    setActionStatus("");
    setRefundNote("");
    try {
      setRefundNote(summarise(await run()));
    } catch (err) {
      setActionStatus(`Error: ${err.message}`);
    } finally {
      await queryClient.invalidateQueries(["form-responses", params.slug]);
      setBusy(false);
    }
  };

  const askRefundOne = resp =>
    setRefundRequest({
      title: `Refund ${resp.name} ${inr(resp.paid_amount)}?`,
      confirm: `Refund ${inr(resp.paid_amount)}`,
      run: reason =>
        refund(
          () => refundFormResponse({ slug: params.slug, id: resp.id, reason }),
          row =>
            row.refund_status === "pending"
              ? `Refund to ${resp.name} sent. Razorpay is processing it.`
              : `Refunded ${resp.name}.`
        )
    });

  const askRefundAll = () => {
    const rows = toRefund();
    const total = inr(rows.reduce((sum, resp) => sum + resp.paid_amount, 0));
    setRefundRequest({
      title: `Refund ${peopleCount(rows.length)} ${total}?`,
      confirm: `Refund ${total}`,
      run: reason =>
        refund(
          () => refundAllFormResponses({ slug: params.slug, reason }),
          ({ refunded, failed }) =>
            [
              `Refund sent for ${peopleCount(refunded)}.`,
              failed.length
                ? `Couldn't refund ${failed.map(f => `${f.name} (${f.error})`).join(", ")}.`
                : ""
            ]
              .filter(Boolean)
              .join(" ")
        )
    });
  };

  const RefundCell = props => (
    <div class="space-y-1">
      <Show when={props.resp.payment_id}>
        <dl class="grid grid-cols-[auto_1fr] gap-x-2 text-xs text-gray-600">
          <dt>Payment</dt>
          <dd class="min-w-0 break-all text-gray-900">
            {inr(props.resp.paid_amount)} ·{" "}
            <span class="select-all font-mono">{props.resp.payment_id}</span>
          </dd>
          <Show when={props.resp.refund_id}>
            <dt>Refund</dt>
            <dd class="min-w-0 select-all break-all font-mono text-gray-900">
              {props.resp.refund_id}
            </dd>
          </Show>
        </dl>
      </Show>
      <div class="flex flex-wrap items-center gap-2">
        <RefundBadge status={props.resp.refund_status} />
        <Show when={canRefund(props.resp)}>
          <button
            type="button"
            disabled={busy()}
            onClick={() => askRefundOne(props.resp)}
            aria-label={`Refund ${props.resp.name}`}
            class="min-h-[44px] whitespace-nowrap rounded-lg border border-red-300 px-3 text-sm font-medium text-red-700 hover:bg-red-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-500 disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-[36px]"
          >
            Refund
          </button>
        </Show>
      </div>
    </div>
  );

  const showsPayments = () => formQuery.data?.payment_amount > 0;

  const handleDownloadCsv = async () => {
    if (busy()) return;
    setBusy(true);
    setActionStatus("");
    try {
      await downloadFormResponsesCsv(params.slug);
    } catch (err) {
      setActionStatus(`Error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div class="pb-24">
      <Breadcrumbs
        icon={documentText}
        pageList={[
          { url: "/forms", name: "Forms" },
          { name: formQuery.data?.title || "Form" },
          { name: "Responses" }
        ]}
      />
      <Show
        when={!(formQuery.error || responsesQuery.error)}
        fallback={
          <p role="alert" class="mt-3 text-red-600 dark:text-red-400">
            {(formQuery.error || responsesQuery.error).message}
          </p>
        }
      >
        <div class="flex flex-wrap items-center justify-between gap-3">
          <h1 class="min-w-0 break-words text-2xl font-bold text-gray-900 dark:text-white">
            Responses —{" "}
            <Show
              when={!formQuery.isLoading}
              fallback={<Bar class="inline-block h-6 w-40 align-middle" />}
            >
              {formQuery.data?.title}
            </Show>
          </h1>
          <div class="flex w-full flex-col gap-2 sm:w-auto sm:flex-row">
            <Show when={formQuery.data}>
              <button
                type="button"
                disabled={busy()}
                onClick={toggleAcceptingSubmissions}
                class="min-h-[44px] rounded-lg border border-gray-300 px-4 text-sm font-medium text-gray-700 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-50 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-800"
              >
                {formQuery.data.is_active
                  ? "Stop accepting responses"
                  : "Resume accepting responses"}
              </button>
            </Show>
            <Show when={store.data.is_staff && toRefund().length}>
              <button
                type="button"
                disabled={busy()}
                onClick={askRefundAll}
                class="min-h-[44px] rounded-lg border border-red-300 bg-white px-4 text-sm font-medium text-red-700 hover:bg-red-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-500 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Refund everyone who paid
              </button>
            </Show>
            <Show when={responsesQuery.data?.length}>
              <button
                type="button"
                disabled={busy()}
                onClick={handleDownloadCsv}
                class="min-h-[44px] rounded-lg bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-gray-400"
              >
                Download CSV
              </button>
            </Show>
          </div>
        </div>

        <Show when={formQuery.data && !formQuery.data.is_active}>
          <p class="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 dark:bg-gray-800 dark:text-amber-200">
            This form is not accepting new responses.
          </p>
        </Show>

        <p
          role="status"
          aria-atomic="true"
          class="mt-3 text-sm text-gray-800 empty:hidden"
        >
          {refundNote()}
        </p>

        <Show when={actionStatus()}>
          <p role="alert" class="mt-3 text-sm text-red-600">
            {actionStatus()}
          </p>
        </Show>

        <Suspense fallback={<ResponsesSkeleton />}>
          <Show
            when={!responsesQuery.isLoading}
            fallback={<ResponsesSkeleton />}
          >
            <Show
              when={responsesQuery.data?.length}
              fallback={<p class="mt-6 text-gray-500">No responses yet.</p>}
            >
              <ul class="mt-6 space-y-3 sm:hidden">
                <For each={responsesQuery.data}>
                  {resp => (
                    <li
                      data-testid="response-card"
                      class="break-words rounded-lg border border-gray-200 p-4 text-sm text-gray-700 dark:border-gray-700 dark:text-gray-300"
                    >
                      <p class="font-medium text-gray-900 dark:text-white">
                        {resp.name}
                      </p>
                      <p>{resp.email}</p>
                      <p>{resp.phone}</p>
                      <p class="text-xs text-gray-500 dark:text-gray-400">
                        {dayTime(resp.submitted_at)}
                      </p>
                      <Show when={showsPayments()}>
                        <div class="mt-2">
                          <RefundCell resp={resp} />
                        </div>
                      </Show>
                      <dl class="mt-3 space-y-2 border-t border-gray-200 pt-3 dark:border-gray-700">
                        <For each={formQuery.data?.fields}>
                          {field => (
                            <div>
                              <dt class="font-medium text-gray-900 dark:text-white">
                                {field.label}
                              </dt>
                              <dd>{renderAnswer(resp.answers[field.key])}</dd>
                            </div>
                          )}
                        </For>
                      </dl>
                    </li>
                  )}
                </For>
              </ul>
              <div class="mt-6 hidden overflow-x-auto sm:block">
                <table class="w-full text-left text-sm text-gray-700 dark:text-gray-300">
                  <thead class="bg-gray-100 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-300">
                    <tr>
                      <th class="px-4 py-2">Name</th>
                      <th class="px-4 py-2">Email</th>
                      <th class="px-4 py-2">Phone</th>
                      <th class="px-4 py-2">Submitted</th>
                      <Show when={showsPayments()}>
                        <th class="px-4 py-2">Payment</th>
                      </Show>
                      <For each={formQuery.data?.fields}>
                        {field => <th class="px-4 py-2">{field.label}</th>}
                      </For>
                    </tr>
                  </thead>
                  <tbody>
                    <For each={responsesQuery.data}>
                      {resp => (
                        <tr class="border-b dark:border-gray-700">
                          <td class="px-4 py-2">{resp.name}</td>
                          <td class="px-4 py-2">{resp.email}</td>
                          <td class="px-4 py-2">{resp.phone}</td>
                          <td class="px-4 py-2">
                            {dayTime(resp.submitted_at)}
                          </td>
                          <Show when={showsPayments()}>
                            <td class="px-4 py-2">
                              <RefundCell resp={resp} />
                            </td>
                          </Show>
                          <For each={formQuery.data?.fields}>
                            {field => (
                              <td class="px-4 py-2">
                                {renderAnswer(resp.answers[field.key])}
                              </td>
                            )}
                          </For>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
              </div>
            </Show>
          </Show>
        </Suspense>
      </Show>
      <RefundDialog
        request={refundRequest}
        close={() => setRefundRequest(null)}
      />
    </div>
  );
};

export default FormResponses;
