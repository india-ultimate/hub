import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { For, Show } from "solid-js";

import { actionBase, actionHover, kindOf } from "../../reasonKinds";

const button = clsx(actionBase, actionHover);

// A link when the server gave a place to go, else a button for the page.
const ActionButton = props => (
  <Show
    when={props.action.href}
    fallback={
      <button
        type="button"
        class={clsx(button, props.busy && "cursor-not-allowed opacity-[0.45]")}
        aria-disabled={props.busy ? "true" : undefined}
        onClick={() => !props.busy && props.onOp?.(props.action.op)}
      >
        <Show when={props.busy} fallback={props.action.label}>
          Working…
        </Show>
      </button>
    }
  >
    <A href={props.action.href} class={button}>
      {props.action.label}
    </A>
  </Show>
);

// A tinted strip saying what the step is waiting on, with the fix beside it.
// Only the team fee has a second button (pay part now). A callout with a
// title shows it bold over a list of lines, such as each limit passed.
const Callout = props => {
  const kind = () => kindOf(props.callout.kind);
  const actions = () =>
    [props.callout.action, props.callout.secondary_action].filter(Boolean);
  return (
    <div
      class={clsx(
        "flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3 text-sm",
        kind().strip,
        kind().tone
      )}
    >
      <div class="flex items-start gap-2">
        <Icon
          path={kind().icon}
          class="mt-0.5 h-5 w-5 flex-none"
          aria-hidden="true"
        />
        <Show
          when={props.callout.title}
          fallback={<span>{props.callout.text}</span>}
        >
          <div class="min-w-0 space-y-1.5">
            <p class="font-semibold">{props.callout.title}</p>
            <ul class="list-disc space-y-0.5 pl-5 tabular-nums">
              <For each={props.callout.lines}>{line => <li>{line}</li>}</For>
            </ul>
            <p>{props.callout.detail}</p>
          </div>
        </Show>
      </div>
      <Show when={actions().length}>
        <div class="flex flex-wrap gap-2">
          <For each={actions()}>
            {action => (
              <ActionButton
                action={action}
                onOp={props.onOp}
                busy={action.op && [props.busyOp].flat().includes(action.op)}
              />
            )}
          </For>
        </div>
      </Show>
    </div>
  );
};

export default Callout;
