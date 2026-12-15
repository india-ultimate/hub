import {
  createEffect,
  createMemo,
  createSignal,
  For,
  onCleanup,
  Show,
  untrack
} from "solid-js";

import {
  fetchSetupCheck,
  retrySetupRefund,
  startSetupCheck
} from "../../../queries";
import { openCheckout } from "../../../razorpay";
import { errorText } from "../../../utils";
import Button from "../../ui/Button";
import FieldError from "./FieldError";

const POLL_MS = 3000;
const LATE_POLL_MS = 10000;
const GIVE_UP_SECONDS = 180;

const PROBLEMS = {
  no_webhook:
    "Razorpay hasn't called Hub. Check the webhook URL and that you added it in Live mode.",
  bad_signature:
    "Razorpay reached Hub, but the secret doesn't match. Make a new secret and paste it into the webhook.",
  wrong_events: "Tick payment.captured and order.paid on the webhook.",
  not_captured:
    "Your account doesn't capture payments automatically. Turn on automatic capture in Razorpay's payment capture settings, then try again.",
  refund_failed: "Razorpay couldn't refund the ₹1."
};

const STAGES = [
  ["Paid", ["paid", "webhook", "refunded"]],
  ["Razorpay reached Hub", ["webhook", "refunded"]],
  ["Refunded", ["refunded"]]
];

const waiting = check =>
  ["started", "paid", "webhook"].includes(check.status) &&
  !check.problem &&
  check.seconds <= GIVE_UP_SECONDS;

const TestStep = props => {
  const [check, setCheck] = createSignal(untrack(() => props.check));
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");
  const [refundMessage, setRefundMessage] = createSignal("");

  // A reply for a check the person has since left (Try again) is stale.
  const update = next => {
    if (check()?.id === next.id) setCheck(next);
  };

  const pollId = createMemo(() =>
    check() && waiting(check()) ? check().id : null
  );
  // A webhook can land after Hub gave up; keep looking, slowly, so the person
  // isn't left to pay another ₹1 for a check that has just passed.
  const lateId = createMemo(() =>
    check()?.problem === "no_webhook" ? check().id : null
  );
  createEffect(() => {
    const id = pollId() ?? lateId();
    if (id === null) return;
    const ms = pollId() === null ? LATE_POLL_MS : POLL_MS;
    const timer = setInterval(async () => {
      try {
        update(await fetchSetupCheck(props.slug, id));
        setError("");
      } catch (e) {
        setError(errorText(e));
      }
    }, ms);
    onCleanup(() => clearInterval(timer));
  });

  createEffect(() => {
    if (check()?.status === "refunded") props.onRefunded();
  });

  const refresh = async () => {
    try {
      update(await fetchSetupCheck(props.slug, check().id));
    } catch (e) {
      setError(errorText(e));
    }
  };

  const pay = async () => {
    setBusy(true);
    setError("");
    try {
      const { check: started, order } = await startSetupCheck(props.slug);
      setCheck(started);
      openCheckout(order, {
        callbackUrl: `/api/payment-accounts/setup/${props.slug}/checks/${started.id}/callback`,
        onPaid: refresh,
        onSuccess: refresh,
        onFailure: setError,
        onUnconfirmed: setError,
        onDismiss: () => setCheck(null)
      });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const retryRefund = async () => {
    setBusy(true);
    setError("");
    try {
      const result = await retrySetupRefund(props.slug, check().id);
      setRefundMessage(result.message ?? "");
      update(result);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const stalled = () =>
    check() &&
    !waiting(check()) &&
    !check().problem &&
    check().status !== "refunded";

  return (
    <div class="space-y-4">
      <Show
        when={check()}
        fallback={
          <>
            <p class="text-gray-700">
              Hub will ask for a ₹1 payment, then refund it by itself.
            </p>
            <Button onClick={pay} disabled={busy()}>
              {busy() ? "Starting…" : "Pay ₹1"}
            </Button>
          </>
        }
      >
        <ul class="space-y-1">
          <For each={STAGES}>
            {([label, done]) => (
              <li class="flex items-center gap-2 text-gray-900">
                <span aria-hidden="true">
                  {done.includes(check().status) ? "✓" : "○"}
                </span>
                {label}
                <span class="sr-only">
                  {done.includes(check().status) ? " (done)" : " (waiting)"}
                </span>
              </li>
            )}
          </For>
        </ul>
        <p aria-live="polite" class="text-sm font-semibold text-gray-900">
          <Show when={pollId() !== null}>
            … Waiting for Razorpay to tell Hub about your payment
          </Show>
          <Show when={check().problem}>⚠ {PROBLEMS[check().problem]}</Show>
          <Show when={stalled()}>⚠ This test payment didn't finish.</Show>
        </p>
        <Show when={check().problem === "refund_failed" && refundMessage()}>
          <p class="text-sm text-gray-700">{refundMessage()}</p>
        </Show>
        <Show when={check().problem === "refund_failed"}>
          <Button onClick={retryRefund} disabled={busy()}>
            {busy() ? "Refunding…" : "Try the refund again"}
          </Button>
        </Show>
        <Show
          when={
            (check().problem && check().problem !== "refund_failed") ||
            stalled()
          }
        >
          <Button onClick={() => setCheck(null)}>Try again</Button>
        </Show>
      </Show>
      <FieldError message={error()} />
    </div>
  );
};

export default TestStep;
