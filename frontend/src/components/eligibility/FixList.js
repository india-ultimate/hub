import { A } from "@solidjs/router";
import { For, Show } from "solid-js";

import MissingChip from "./MissingChip";

const button =
  "inline-flex min-h-[44px] items-center rounded-xl bg-field-indigo-500 px-3 text-sm font-semibold text-white hover:bg-field-indigo-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2";

// Each thing a person still has to do, and the page that does it when the
// viewer may do it for them; otherwise who can.
const FixList = props => (
  <ul class="space-y-2">
    <For each={props.person.missing}>
      {item => (
        <li class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <Show
            when={item.state === "missing"}
            fallback={
              <span class="text-xs text-gray-600 dark:text-gray-400">
                {item.label}: needs membership first
              </span>
            }
          >
            <MissingChip label={item.label} />
            <Show
              when={item.action}
              fallback={
                <span class="text-sm text-gray-700 dark:text-gray-300">
                  Only {props.person.name} or a guardian can add this
                </span>
              }
            >
              <A href={item.action.href} class={`${button} ml-auto`}>
                {item.action.label}
              </A>
            </Show>
          </Show>
        </li>
      )}
    </For>
  </ul>
);

export default FixList;
