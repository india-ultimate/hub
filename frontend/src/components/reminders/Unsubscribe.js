import { A, useSearchParams } from "@solidjs/router";
import { createSignal, onMount, Show } from "solid-js";

import { primaryButton, secondaryButton } from "../../committees";
import { fetchUnsubscribe, unsubscribeReminders } from "../../queries";

const capitalise = text => text.charAt(0).toUpperCase() + text.slice(1);

const Unsubscribe = () => {
  const [params] = useSearchParams();
  const [state, setState] = createSignal(null);
  const [problem, setProblem] = createSignal(params.t ? "" : "bad");
  const [pending, setPending] = createSignal(false);
  const [justTurnedOn, setJustTurnedOn] = createSignal(false);

  const fail = e => setProblem(e.status === 400 ? "bad" : "error");

  onMount(async () => {
    if (!params.t) return;
    try {
      setState(await fetchUnsubscribe(params.t));
    } catch (e) {
      fail(e);
    }
  });

  const send = async on => {
    setPending(true);
    setProblem("");
    try {
      setState(await unsubscribeReminders({ token: params.t, on }));
      setJustTurnedOn(on);
    } catch (e) {
      fail(e);
    }
    setPending(false);
  };

  return (
    <div class="mx-auto max-w-xl rounded-lg border border-gray-200 p-4 dark:border-gray-700">
      <Show when={!problem() && !state()}>
        <p aria-busy="true" class="text-gray-600 dark:text-gray-400">
          Loading…
        </p>
      </Show>
      <Show when={problem() === "bad"}>
        <p role="alert" class="text-gray-900 dark:text-white">
          This link doesn't work. Open{" "}
          <A
            href="/settings/emails"
            class="text-blue-700 underline dark:text-blue-400"
          >
            Email settings
          </A>{" "}
          instead.
        </p>
      </Show>
      <Show when={problem() === "error"}>
        <p role="alert" class="mb-4 text-gray-900 dark:text-white">
          Something went wrong. Try again.
        </p>
      </Show>
      <Show when={problem() !== "bad" && state()}>
        <Show
          when={!state().on}
          fallback={
            <>
              <Show
                when={justTurnedOn()}
                fallback={
                  <h1 class="mb-4 text-xl font-bold text-gray-900 dark:text-white">
                    Stop getting {state().phrase}?
                  </h1>
                }
              >
                <p
                  aria-live="polite"
                  class="mb-4 text-gray-900 dark:text-white"
                >
                  {capitalise(state().phrase)} are back on.
                </p>
              </Show>
              <div class="flex flex-wrap gap-2">
                <button
                  type="button"
                  class={primaryButton}
                  disabled={pending()}
                  onClick={() => send(false)}
                >
                  Turn off
                </button>
                <A href="/settings/emails" class={secondaryButton}>
                  All email settings
                </A>
              </div>
            </>
          }
        >
          <p aria-live="polite" class="mb-4 text-gray-900 dark:text-white">
            Done. You won't get {state().phrase} any more.
          </p>
          <div class="flex flex-wrap gap-2">
            <button
              type="button"
              class={secondaryButton}
              disabled={pending()}
              onClick={() => send(true)}
            >
              Turn back on
            </button>
            <A href="/settings/emails" class={secondaryButton}>
              All email settings
            </A>
          </div>
        </Show>
      </Show>
      <Show when={problem() === "error" && !state()}>
        <button
          type="button"
          class={secondaryButton}
          onClick={() => window.location.reload()}
        >
          Try again
        </button>
      </Show>
    </div>
  );
};

export default Unsubscribe;
