import { useNavigate, useParams, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { createSignal, For, Match, Show, Switch } from "solid-js";

import { guideSection } from "../../../guideSection";
import guide from "../../../markdowns/razorpay-setup.md";
import {
  fetchSetupInvite,
  fetchSetupState,
  makeWebhookSecret,
  saveInviteKeys,
  saveSetupKeys
} from "../../../queries";
import StyledMarkdown from "../../StyledMarkdown";
import Button from "../../ui/Button";
import Card from "../../ui/Card";
import LoadError from "../../ui/LoadError";
import PageTitle from "../../ui/PageTitle";
import KeysStep from "./KeysStep";
import TestStep from "./TestStep";
import WebhookStep from "./WebhookStep";

const STEPS = [
  ["Keys", "Step 1: Paste your API keys"],
  ["Webhook", "Step 2: Add the webhook"],
  ["Test payment", "Step 3: Make the ₹1 test payment"],
  ["Done", null]
];

const SUB =
  "Paste your Razorpay keys, add a webhook, and make a ₹1 test payment.";

const INVITE_PROBLEMS = {
  not_yours:
    "This link isn't for you. Sign in with the Hub account the invite was sent to.",
  expired: "This link has expired. Ask the IU Tech Team for a new one.",
  used: "This link has already been used.",
  cancelled: "This link was cancelled. Ask the IU Tech Team for a new one."
};

// Where to start: the first thing this account still needs.
const stepFor = (state, update) => {
  if (update === "keys") return 1;
  if (update === "secret") return 2;
  if (state.check && state.check.status !== "refunded") return 3;
  if (state.verified && state.is_active) return 4;
  return 2;
};

const Indicator = props => (
  <div class="mb-4">
    <p class="text-sm font-bold text-field-indigo-500">
      Step {props.step} of 4 · {STEPS[props.step - 1][0]}
    </p>
    <ol class="mt-2 grid grid-cols-4 gap-1" aria-hidden="true">
      <For each={STEPS}>
        {(_, i) => (
          <li
            class={`h-1.5 rounded-full ${i() < props.step ? "bg-field-indigo-500" : "bg-gray-200"}`}
          />
        )}
      </For>
    </ol>
  </div>
);

const GuideBeside = props => {
  const text = () => guideSection(guide, STEPS[props.step - 1][1]);
  return (
    <Show when={text()}>
      <aside class="hidden rounded-2xl bg-gray-50 p-5 lg:block">
        <StyledMarkdown markdown={text()} />
      </aside>
    </Show>
  );
};

const GuideBelow = props => {
  const text = () => guideSection(guide, STEPS[props.step - 1][1]);
  return (
    <Show when={text()}>
      <details class="mt-4 rounded-2xl border border-gray-200 bg-white p-4 lg:hidden">
        <summary class="min-h-[44px] cursor-pointer py-2 font-bold text-field-indigo-500">
          How to do this in Razorpay
        </summary>
        <div class="mt-2">
          <StyledMarkdown markdown={text()} />
        </div>
      </details>
    </Show>
  );
};

const Layout = props => (
  <div class="mx-auto max-w-5xl pb-8">
    <PageTitle title={props.title} sub={props.sub} tone="green" quiet />
    {props.children}
  </div>
);

const InviteStep = () => {
  const params = useParams();
  const navigate = useNavigate();
  const invite = createQuery(
    () => ["payment-setup-invite", params.token],
    () => fetchSetupInvite(params.token),
    { cacheTime: 0, retry: false, refetchOnWindowFocus: false }
  );
  const save = async keys => {
    const { slug } = await saveInviteKeys(params.token, keys);
    navigate(`/payments/${slug}/setup`, { replace: true });
  };
  return (
    <Switch>
      <Match when={invite.isError}>
        <LoadError error={invite.error} onRetry={() => invite.refetch()} />
      </Match>
      <Match when={invite.data?.state === "ready"}>
        <Layout
          title={`Connect ${invite.data.name}'s Razorpay account`}
          sub={SUB}
        >
          <Indicator step={1} />
          <div class="grid gap-6 lg:grid-cols-2">
            <Card>
              <KeysStep onSave={save} />
              <GuideBelow step={1} />
            </Card>
            <GuideBeside step={1} />
          </div>
        </Layout>
      </Match>
      <Match when={invite.data}>
        <Layout title="Payment account setup">
          <Card>
            <p class="text-gray-900">{INVITE_PROBLEMS[invite.data.state]}</p>
            <Show when={invite.data.state === "used" && invite.data.slug}>
              <Button class="mt-4" href={`/payments/${invite.data.slug}/setup`}>
                Continue setup
              </Button>
            </Show>
          </Card>
        </Layout>
      </Match>
      <Match when={true}>
        <p class="text-gray-600" aria-live="polite">
          Loading…
        </p>
      </Match>
    </Switch>
  );
};

const AccountSetup = () => {
  const params = useParams();
  const [search] = useSearchParams();
  const update = search.update;
  const query = createQuery(
    () => ["payment-setup", params.slug],
    () => fetchSetupState(params.slug),
    { cacheTime: 0, retry: false, refetchOnWindowFocus: false }
  );
  const state = () => query.data;
  const refetch = () => query.refetch();
  const [step, setStep] = createSignal(null);
  const saveKeys = async keys => {
    await saveSetupKeys(params.slug, keys);
    await refetch();
    setStep(2);
  };
  const newSecret = async () => {
    const result = await makeWebhookSecret(params.slug);
    refetch();
    return result;
  };
  const current = () => step() ?? stepFor(state(), update);

  return (
    <Switch>
      <Match when={query.isError}>
        <LoadError error={query.error} onRetry={refetch} />
      </Match>
      <Match when={state()}>
        <Layout title={`Connect ${state().name}'s Razorpay account`} sub={SUB}>
          <Indicator step={current()} />
          <div class="grid gap-6 lg:grid-cols-2">
            <Card>
              <Switch>
                <Match when={current() === 1}>
                  <KeysStep onSave={saveKeys} />
                </Match>
                <Match when={current() === 2}>
                  <WebhookStep
                    url={state().webhook_url}
                    events={state().events}
                    hasSecret={state().has_webhook_secret}
                    onMakeSecret={newSecret}
                    onDone={() => setStep(3)}
                  />
                </Match>
                <Match when={current() === 3}>
                  <TestStep
                    slug={params.slug}
                    check={
                      state().check?.status === "refunded"
                        ? null
                        : state().check
                    }
                    onRefunded={() => {
                      refetch();
                      setStep(4);
                    }}
                  />
                </Match>
                <Match when={current() === 4}>
                  <div class="space-y-4">
                    <p class="text-lg font-bold text-field-green-700">
                      ✓ Your account is ready.
                    </p>
                    <p class="text-gray-700">
                      {update
                        ? "Your new keys and secret are now in use."
                        : "The IU Tech Team has been told."}
                    </p>
                    <Button href={`/payments/${params.slug}`}>
                      Go to your payments
                    </Button>
                  </div>
                </Match>
              </Switch>
              <GuideBelow step={current()} />
            </Card>
            <GuideBeside step={current()} />
          </div>
        </Layout>
      </Match>
      <Match when={true}>
        <p class="text-gray-600" aria-live="polite">
          Loading…
        </p>
      </Match>
    </Switch>
  );
};

const PaymentSetup = () => {
  const params = useParams();
  return (
    <Show when={params.token} fallback={<AccountSetup />}>
      <InviteStep />
    </Show>
  );
};

export default PaymentSetup;
