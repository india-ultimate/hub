import { A, useParams } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { lockClosed } from "solid-heroicons/outline";
import {
  createResource,
  createSignal,
  For,
  Match,
  Show,
  Switch
} from "solid-js";

import { inr } from "../../money";
import { openCheckout } from "../../razorpay";
import { Bar, Loading } from "../../skeletons/primitives";
import Error from "../alerts/Error";
import Button from "../ui/Button";
import Card from "../ui/Card";
import DiscSpinner from "../ui/DiscSpinner";
import PageTitle from "../ui/PageTitle";
import SuccessMoment from "../ui/SuccessMoment";

const loadOrder = async orderId => {
  const response = await fetch(
    `/api/transactions/razorpay/orders/${encodeURIComponent(orderId)}`,
    { credentials: "same-origin" }
  );
  if (response.ok) return { order: await response.json() };
  if (response.status === 404 || response.status === 409) {
    return {
      problem: (await response.json()).message,
      status: response.status
    };
  }
  return { problem: "We couldn't load this order. Please try again." };
};

// Razorpay gets only its own options, not what the page shows.
const checkoutOptions = order => {
  const { issues_receipt: _issuesReceipt, lines: _lines, ...options } = order;
  return options;
};

const muted = "text-sm text-gray-600";

const Back = () => (
  <A
    href="/dashboard"
    class="inline-flex min-h-[44px] items-center rounded-lg text-sm font-semibold text-field-indigo-500 underline hover:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
  >
    Go to your dashboard
  </A>
);

// A long roster folds away, as on the payment account page.
const People = props => {
  const list = () => (
    <For each={props.people}>{person => <p class={muted}>{person}</p>}</For>
  );
  return (
    <Show when={props.people.length > 3} fallback={list()}>
      <details class="mt-1">
        <summary class="inline-flex min-h-[44px] cursor-pointer items-center text-sm font-semibold text-field-indigo-500">
          {props.people.length} people
        </summary>
        {list()}
      </details>
    </Show>
  );
};

const Line = props => (
  <li class="flex justify-between gap-4 py-4">
    <div class="min-w-0">
      <p class="font-semibold text-gray-900">{props.line.particulars}</p>
      <People people={props.line.people} />
      <Show when={props.line.quantity > 1 && props.line.rate !== null}>
        <p class="mt-1 font-mono text-xs text-gray-600">
          {props.line.quantity} × {inr(props.line.rate)}
        </p>
      </Show>
    </div>
    <p class="whitespace-nowrap font-mono tabular-nums text-gray-900">
      {inr(props.line.amount)}
    </p>
  </li>
);

const PayOrder = () => {
  const params = useParams();
  const [loaded] = createResource(() => params.orderId, loadOrder);
  const [paying, setPaying] = createSignal(false);
  const [paid, setPaid] = createSignal(false);
  const [error, setError] = createSignal("");
  // Once Razorpay has taken the money, never offer Pay again.
  const [taken, setTaken] = createSignal(false);

  const pay = order => {
    setError("");
    setPaying(true);
    if (!window.Razorpay) {
      setPaying(false);
      setError("Razorpay failed to load. Check your connection and retry.");
      return;
    }
    openCheckout(checkoutOptions(order), {
      onPaid: () => setTaken(true),
      onSuccess: () => setPaid(true),
      onFailure: message => {
        setError(message);
        if (!taken()) setPaying(false);
      },
      onUnconfirmed: message => setError(message),
      onDismiss: () => setPaying(false)
    });
  };

  return (
    <div class="mx-auto max-w-[640px] pb-8">
      <PageTitle
        title={paid() ? "Payment received" : "Pay your order"}
        tone="green"
        quiet
      />
      <Switch>
        <Match when={loaded.loading}>
          <Loading label="Loading order">
            <Bar class="h-64 w-full !rounded-2xl" />
          </Loading>
        </Match>
        <Match when={loaded()?.problem}>
          <div>
            <Error text={loaded().problem} />
            <Show when={loaded().status === 409}>
              <p class="mb-2 text-sm text-gray-600">
                Nothing more to pay. It's under Transactions on your dashboard.
              </p>
            </Show>
            <Back />
          </div>
        </Match>
        <Match when={paid()}>
          <div class="space-y-4">
            <SuccessMoment
              celebrate
              text="Thank you. Your payment went through."
            />
            <Card class="text-center">
              <p class="font-display text-4xl font-extrabold tabular-nums text-gray-900">
                {inr(loaded().order.amount)}
              </p>
              <p class="mt-2 text-sm text-gray-600">
                <Show
                  when={loaded().order.issues_receipt}
                  fallback="It's under Transactions on your dashboard."
                >
                  Your receipt will be on your dashboard shortly.
                </Show>
              </p>
              <Back />
            </Card>
          </div>
        </Match>
        <Match when={loaded()?.order}>
          {order => (
            <>
              <p class={`-mt-3 mb-4 ${muted}`}>Paying {order().name}</p>
              <Card
                as="section"
                aria-labelledby="order-summary"
                class="overflow-hidden !p-0"
              >
                <header class="flex items-baseline justify-between gap-3 border-b border-gray-200 bg-gray-50 px-5 py-3">
                  <h2
                    id="order-summary"
                    class="text-xs font-bold uppercase tracking-wider text-gray-600"
                  >
                    Order summary
                  </h2>
                  <span class="truncate font-mono text-xs text-gray-600">
                    {order().order_id}
                  </span>
                </header>
                <ul class="divide-y divide-gray-100 px-5">
                  <For each={order().lines}>{line => <Line line={line} />}</For>
                </ul>
                <div class="mx-5 flex items-baseline justify-between border-t-2 border-gray-900 py-4">
                  <p class="font-bold text-gray-900">Total</p>
                  <p class="font-display text-3xl font-extrabold tabular-nums text-gray-900">
                    {inr(order().amount)}
                  </p>
                </div>
                <div class="px-5 pb-5">
                  <Show when={error()}>
                    <Error text={error()} />
                  </Show>
                  <Button
                    disabled={paying() || taken()}
                    aria-busy={paying()}
                    onClick={() => pay(order())}
                    class="w-full"
                  >
                    <Show
                      when={paying()}
                      fallback={`Pay ${inr(order().amount)}`}
                    >
                      <DiscSpinner />
                      <span class="sr-only">Paying</span>
                    </Show>
                  </Button>
                  <p class="mt-3 flex items-center justify-center gap-1.5 text-xs text-gray-600">
                    <Icon
                      path={lockClosed}
                      class="h-4 w-4"
                      aria-hidden="true"
                    />
                    Paid securely through Razorpay
                  </p>
                </div>
              </Card>
              <div class="mt-2 text-center">
                <Back />
              </div>
            </>
          )}
        </Match>
      </Switch>
    </div>
  );
};

export default PayOrder;
