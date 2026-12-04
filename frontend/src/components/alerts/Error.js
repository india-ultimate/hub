import { onMount, Show } from "solid-js";

import { errorText, signInHref, useRetry } from "../../utils";

// A dropped disc, tilted where it landed: the turnover mark for "that didn't work".
const DroppedMark = () => (
  <svg
    class="mt-0.5 h-5 w-6 shrink-0 -rotate-12 animate-disc-land motion-reduce:animate-none"
    viewBox="0 0 30 18"
    aria-hidden="true"
  >
    <ellipse cx="15" cy="10.5" rx="13" ry="5" fill="#A45A06" />
    <ellipse cx="15" cy="8.5" rx="13" ry="5" fill="#F7941D" />
    <ellipse
      cx="15"
      cy="8.5"
      rx="7.5"
      ry="2.6"
      fill="none"
      stroke="#FFC20E"
      stroke-width="1.2"
    />
  </svg>
);

const ACTION =
  "inline-flex min-h-[44px] min-w-[44px] items-center font-bold text-red-900 underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-700";

// Shows `text`, or what went wrong in `error`. When `error` says the person
// was signed out, offers to sign in and come back; `onRetry` adds Try again,
// `onDismiss` a way to close it. `pinned` keeps it in view at the bottom of
// the screen, for pages where the button that failed can scroll away.
const Error = props => {
  let box;
  const { retrying, retry, label } = useRetry(props);
  // On a phone the reason for a refused button can land below the fold. A
  // failed load (it offers Try again) can come from a background refetch, and
  // shouldn't pull the page away from what the person is reading.
  onMount(
    () =>
      props.pinned ||
      props.onRetry ||
      box?.scrollIntoView?.({ block: "nearest" })
  );
  const text = () => props.text ?? errorText(props.error);
  const signedOut = () => props.error?.signedOut;

  const alert = (
    <div
      ref={box}
      class={`${props.pinned ? "pointer-events-auto shadow-lg" : "my-4"} flex w-full animate-dialog-in gap-3 rounded-xl border border-l-4 border-red-200 border-l-red-600 bg-red-50 p-4 text-sm text-red-800 motion-reduce:animate-none`}
      role="alert"
    >
      <DroppedMark />
      <div class="min-w-0 flex-1">
        <p class="whitespace-pre-wrap break-words font-medium">{text()}</p>
        <Show when={signedOut() || props.onRetry || props.onDismiss}>
          <div class="mt-1 flex flex-wrap gap-x-4">
            <Show when={signedOut()}>
              <a href={signInHref()} class={ACTION}>
                Sign in
              </a>
            </Show>
            <Show when={props.onRetry}>
              <button
                type="button"
                aria-disabled={retrying() ? "true" : undefined}
                onClick={retry}
                class={`${ACTION} aria-disabled:cursor-wait aria-disabled:opacity-70`}
              >
                {label()}
              </button>
            </Show>
            <Show when={props.onDismiss}>
              <button
                type="button"
                onClick={() => props.onDismiss()}
                class={ACTION}
              >
                Dismiss
              </button>
            </Show>
          </div>
        </Show>
      </div>
    </div>
  );

  return (
    <Show when={props.pinned} fallback={alert}>
      <div class="pointer-events-none sticky bottom-0 z-50 max-w-xl pb-[max(1rem,env(safe-area-inset-bottom))] pt-4">
        {alert}
      </div>
    </Show>
  );
};

export default Error;
