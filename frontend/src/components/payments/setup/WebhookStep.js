import { createEffect, createSignal, For, Show } from "solid-js";

import { errorText } from "../../../utils";
import Button from "../../ui/Button";
import CopyField from "./CopyField";
import FieldError from "./FieldError";

const WebhookStep = props => {
  const [secret, setSecret] = createSignal(null);
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");
  let asked = false;

  const make = async () => {
    setBusy(true);
    setError("");
    try {
      setSecret((await props.onMakeSecret()).secret);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  // An account with no secret yet gets one as soon as it reaches this step.
  createEffect(() => {
    if (!props.hasSecret && !asked) {
      asked = true;
      make();
    }
  });

  return (
    <div class="space-y-4">
      <CopyField id="setup-webhook-url" label="Webhook URL" value={props.url} />
      <Show
        when={secret()}
        fallback={
          <Show when={props.hasSecret}>
            <p class="text-sm text-gray-700">
              Hub showed you the webhook secret only once and doesn't keep a
              copy you can read. If you no longer have it, make a new secret and
              paste it into Razorpay.
            </p>
          </Show>
        }
      >
        <CopyField
          id="setup-webhook-secret"
          label="Webhook secret"
          value={secret()}
        />
        <p class="text-sm font-semibold text-gray-900">
          ⚠ This secret is shown only now. Copy it into Razorpay before you
          leave this page.
        </p>
      </Show>
      <div>
        <p class="mb-1 text-sm font-semibold text-gray-900">
          Events to tick in Razorpay
        </p>
        <ul class="list-inside list-disc text-sm text-gray-700">
          <For each={props.events}>
            {event => <li class="font-mono">{event}</li>}
          </For>
        </ul>
      </div>
      <FieldError message={error()} />
      <div class="flex flex-wrap gap-3">
        <Button onClick={props.onDone} disabled={busy()}>
          I've added it
        </Button>
        <Show when={secret() || props.hasSecret}>
          <Button variant="ghost" onClick={make} disabled={busy()}>
            {busy() ? "Making a secret…" : "Make a new secret"}
          </Button>
        </Show>
      </div>
    </div>
  );
};

export default WebhookStep;
