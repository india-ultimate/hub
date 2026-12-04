import { Show } from "solid-js";

import { errorText, signInHref, useRetry } from "../../utils";
import { DroppedDisc } from "../home/disc";
import Button from "./Button";

const signedOut = error => error?.signedOut;
const message = (props, fallback) =>
  props.message ?? (props.error ? errorText(props.error) : fallback);

const TryAgain = props => {
  const { retrying, retry, label } = useRetry(props);
  return (
    <Show
      when={signedOut(props.error)}
      fallback={
        <Button aria-disabled={retrying() ? "true" : undefined} onClick={retry}>
          {label()}
        </Button>
      }
    >
      <Button href={signInHref()}>Sign in</Button>
    </Show>
  );
};

const Plain = props => {
  const { retrying, retry, label } = useRetry(props);
  return (
    <p
      role={props.role}
      class={`text-sm text-gray-600 dark:text-gray-400 ${props.class ?? ""}`}
    >
      {message(props, "Couldn't load this right now.")}{" "}
      <Show
        when={signedOut(props.error)}
        fallback={
          <button
            type="button"
            aria-disabled={retrying() ? "true" : undefined}
            onClick={retry}
            class="inline-flex min-h-[44px] items-center font-bold text-field-peacock-700 underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500 aria-disabled:cursor-wait aria-disabled:opacity-70"
          >
            {label()}
          </button>
        }
      >
        <a
          href={signInHref()}
          class="inline-flex min-h-[44px] items-center font-bold text-field-peacock-700 underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500"
        >
          Sign in
        </a>
      </Show>
    </p>
  );
};

const LoadError = props => (
  <Show when={props.illustrated} fallback={<Plain {...props} />}>
    <div class="mx-auto flex max-w-md flex-col items-center gap-1 py-6 text-center sm:flex-row sm:gap-3 sm:text-left">
      <div class="w-40 shrink-0">
        <DroppedDisc />
      </div>
      <div role={props.role} class={props.class}>
        <p class="break-words font-semibold text-gray-900">
          {message(props, "Couldn't load this")}
        </p>
        <Show when={props.body}>
          <p class="mt-1 text-sm text-gray-600">{props.body}</p>
        </Show>
        <div class="mt-3">
          <TryAgain {...props} />
        </div>
      </div>
    </div>
  </Show>
);

export default LoadError;
