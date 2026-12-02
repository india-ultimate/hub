import { A, useSearchParams } from "@solidjs/router";
import { createSignal, Show } from "solid-js";

import { primaryButton, secondaryButton } from "../../committees";
import { unsubscribeReminders } from "../../queries";

const LABELS = {
  team_admin: "Team admin to-dos",
  playing: "Getting ready to play",
  match_day: "Scores and spirit on match days",
  director: "Tournament director updates",
  staff: "Staff daily to-do"
};

// Display only: the server checks the signature before it acts on the token.
const labelFromToken = token => {
  try {
    const payload = token.split(":")[0].replace(/-/g, "+").replace(/_/g, "/");
    return LABELS[JSON.parse(atob(payload))[1]] || "these";
  } catch {
    return "these";
  }
};

const Unsubscribe = () => {
  const [params] = useSearchParams();
  const [result, setResult] = createSignal(null);
  const [bad, setBad] = createSignal(false);
  const [pending, setPending] = createSignal(false);
  const label = () => result()?.label || labelFromToken(params.t || "");

  const send = async on => {
    setPending(true);
    try {
      const data = await unsubscribeReminders({ token: params.t || "", on });
      setResult(data);
    } catch {
      setBad(true);
    }
    setPending(false);
  };

  return (
    <div class="mx-auto max-w-xl rounded-lg border border-gray-200 p-4 dark:border-gray-700">
      <Show
        when={!bad() && params.t}
        fallback={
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
        }
      >
        <Show
          when={result()}
          fallback={
            <>
              <h1 class="mb-4 text-xl font-bold text-gray-900 dark:text-white">
                Turn off {label()} emails?
              </h1>
              <button
                type="button"
                class={primaryButton}
                disabled={pending()}
                onClick={() => send(false)}
              >
                Turn off
              </button>
            </>
          }
        >
          <p aria-live="polite" class="mb-4 text-gray-900 dark:text-white">
            {result().on
              ? `${label()} emails are back on.`
              : `Done. You won't get ${label()} emails.`}
          </p>
          <div class="flex flex-wrap gap-2">
            <Show when={!result().on}>
              <button
                type="button"
                class={secondaryButton}
                disabled={pending()}
                onClick={() => send(true)}
              >
                Turn back on
              </button>
            </Show>
            <A href="/settings/emails" class={secondaryButton}>
              All email settings
            </A>
          </div>
        </Show>
      </Show>
    </div>
  );
};

export default Unsubscribe;
