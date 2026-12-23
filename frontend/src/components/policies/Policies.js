import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { chevronRight } from "solid-heroicons/solid";
import { For } from "solid-js";

import PageTitle from "../ui/PageTitle";
import { GROUPS } from "./data";

const Policies = () => (
  <div class="mx-auto max-w-3xl pb-8">
    <PageTitle title="Policies" />
    <p class="mt-1 text-base text-gray-600 dark:text-gray-400">
      The policies everyone who plays, coaches or volunteers with India Ultimate
      agrees to follow.
    </p>
    <For each={GROUPS}>
      {group => (
        <section class="mt-8" aria-labelledby={`policies-${group.name}`}>
          <h2
            id={`policies-${group.name}`}
            class="text-sm font-semibold text-gray-500 dark:text-gray-400"
          >
            {group.name}
          </h2>
          <ul class="mt-2 divide-y divide-gray-200 overflow-hidden rounded-xl border border-gray-200 bg-white dark:divide-gray-700 dark:border-gray-700 dark:bg-gray-800">
            <For each={group.policies}>
              {policy => (
                <li>
                  <A
                    href={`/policy/${policy.slug}`}
                    class="flex min-h-[44px] items-center gap-3 px-4 py-3 transition-colors duration-150 hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30 dark:hover:bg-gray-700"
                  >
                    <span class="min-w-0 flex-1">
                      <span class="block font-semibold text-gray-900 dark:text-white">
                        {policy.title}
                      </span>
                      <span class="mt-0.5 block text-sm text-gray-600 dark:text-gray-400">
                        {policy.summary}
                      </span>
                    </span>
                    <Icon
                      path={chevronRight}
                      class="h-5 w-5 shrink-0 text-gray-400"
                      aria-hidden="true"
                    />
                  </A>
                </li>
              )}
            </For>
          </ul>
        </section>
      )}
    </For>
  </div>
);

export default Policies;
