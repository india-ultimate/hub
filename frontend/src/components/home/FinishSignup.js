import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { check } from "solid-heroicons/solid";
import { For } from "solid-js";

import { HandsScene } from "./disc";

const perks = [
  "Get added to your team roster",
  "Register for tournaments",
  "Track your goals, assists and blocks"
];

const FinishSignup = () => (
  <section class="my-6 grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2 rounded-3xl bg-white p-6 dark:bg-gray-800 md:grid-cols-[1fr_220px] md:gap-x-6 md:p-12">
    <div>
      <span class="text-[11px] font-bold uppercase tracking-wider text-field-saffron-700 md:text-xs">
        One step left
      </span>
      <h1 class="mt-1 font-display text-3xl font-extrabold leading-tight text-gray-900 dark:text-white md:mt-2 md:text-5xl">
        Finish signing up
      </h1>
    </div>
    <div class="w-24 rounded-xl bg-field-green-50 md:col-start-2 md:row-span-2 md:row-start-1 md:w-auto md:rounded-2xl">
      <HandsScene green={false} viewBox="60 34 150 130" dur={2.6} plays={2} />
    </div>
    <div class="col-span-2 md:col-span-1">
      <p class="mt-1 font-semibold md:mt-2">Takes 2 minutes. Then you can:</p>
      <ul class="mt-2 space-y-1.5 text-sm font-semibold text-gray-900 dark:text-white md:space-y-2 md:text-base">
        <For each={perks}>
          {perk => (
            <li class="flex items-center gap-2.5">
              <Icon
                path={check}
                class="h-5 w-5 shrink-0 text-field-green-700"
                aria-hidden="true"
              />
              {perk}
            </li>
          )}
        </For>
      </ul>
      <A
        href="/registration/me"
        class="lift mt-5 block rounded-xl bg-field-indigo-500 py-3.5 text-center font-bold text-white md:mt-6 md:inline-block md:px-7 md:py-4"
      >
        Complete my profile
      </A>
    </div>
  </section>
);

export default FinishSignup;
