import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { chevronRight } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import Dot from "../ui/Dot";
import Avatar from "./Avatar";

const HeadToHead = props => (
  <Show when={props.rivals.length}>
    <section aria-labelledby="h2h-heading">
      <h2
        id="h2h-heading"
        class="mt-7 font-display text-xl font-extrabold text-gray-900"
      >
        Head to head
        <Dot tone="saffron" />
      </h2>
      <ul
        role="list"
        class="mt-3 divide-y divide-gray-100 overflow-hidden rounded-2xl border border-gray-200 bg-white"
      >
        <For each={props.rivals}>
          {r => (
            <li>
              <A
                href={`/team/${r.team.slug}`}
                class="block min-h-[56px] px-3 py-2 transition-colors duration-150 ease-out hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30 active:bg-gray-100 motion-reduce:transition-none"
              >
                <span class="flex min-h-[40px] items-center gap-3">
                  <Avatar
                    src={r.team.image || r.team.image_url}
                    name={r.team.name}
                    size="h-7 w-7"
                  />
                  <span class="min-w-0 flex-1 break-words text-sm font-bold text-gray-900">
                    {r.team.name}
                  </span>
                  <span class="flex-none text-xs text-gray-600">
                    {r.played} {r.played === 1 ? "game" : "games"}
                  </span>
                  <b class="w-12 flex-none text-right text-sm tabular-nums text-gray-900">
                    <span class="sr-only">Won–lost </span>
                    {r.wins}–{r.losses}
                  </b>
                  <Icon
                    class="h-4 w-4 flex-none text-gray-500"
                    path={chevronRight}
                    aria-hidden="true"
                  />
                </span>
                <span
                  class="mt-1 block h-1.5 overflow-hidden rounded-full bg-gray-100"
                  aria-hidden="true"
                >
                  <span
                    class="block h-full bg-field-green-500"
                    style={{ width: `${(r.wins / r.played) * 100}%` }}
                  />
                </span>
              </A>
            </li>
          )}
        </For>
      </ul>
    </section>
  </Show>
);

export default HeadToHead;
