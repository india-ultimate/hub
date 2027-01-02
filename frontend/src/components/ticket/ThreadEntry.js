import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { sparkles } from "solid-heroicons/solid";
import { Show, splitProps } from "solid-js";
import { Dynamic } from "solid-js/web";

import { formatDateTime } from "../../tickets";

/** One entry in the conversation from Hub AI (`ai`) or a person (`author`):
 * avatar, name and time, then the bubble. `heading` makes the name line the
 * entry's h3, for entries without a title of their own. */
const ThreadEntry = props => {
  const [own, rest] = splitProps(props, [
    "ai",
    "author",
    "at",
    "said",
    "heading",
    "headingId",
    "badges",
    "pulse",
    "bubbleClass",
    "class",
    "children"
  ]);
  return (
    <li
      {...rest}
      class={clsx(
        // A jump lands below the page header, with a ring to show where
        "flex scroll-mt-24 items-start gap-2 rounded-2xl sm:gap-3",
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2",
        own.class
      )}
    >
      <span
        aria-hidden="true"
        class={clsx(
          "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full",
          own.ai
            ? "bg-field-indigo-500 text-white"
            : "bg-gray-200 text-sm font-bold text-gray-700"
        )}
      >
        <Show when={own.ai} fallback={own.author?.[0]?.toUpperCase()}>
          <Icon
            path={sparkles}
            class={clsx("h-4 w-4", own.pulse && "motion-safe:animate-pulse")}
          />
        </Show>
      </span>
      <div class="min-w-0 flex-1">
        <Dynamic
          component={own.heading ? "h3" : "p"}
          id={own.headingId}
          class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-600"
        >
          <span
            class={clsx(
              "font-display text-sm font-bold",
              own.ai ? "text-field-indigo-700" : "text-gray-900"
            )}
          >
            {own.ai ? "Hub AI" : own.author}
          </span>
          <Show when={own.ai}>
            <span
              aria-hidden="true"
              class="rounded-full bg-field-indigo-500 px-2 py-0.5 text-xs font-bold leading-4 text-white"
            >
              AI
            </span>
            <span class="sr-only">, AI assistant{own.said}</span>
          </Show>
          <Show when={own.at}>
            <Show when={!own.ai && own.said}>
              <span class="sr-only">{own.said}</span>
            </Show>
            <time datetime={own.at}>{formatDateTime(own.at)}</time>
          </Show>
          {own.badges}
        </Dynamic>
        <div
          class={clsx(
            "mt-1 rounded-2xl rounded-tl-sm p-3 sm:p-4",
            // Hub AI's bubble; the caller gives a person's
            own.bubbleClass ??
              "border border-field-indigo-500/20 bg-field-indigo-50"
          )}
        >
          {own.children}
        </div>
      </div>
    </li>
  );
};

export default ThreadEntry;
