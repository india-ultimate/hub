import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { check } from "solid-heroicons/solid";
import { For } from "solid-js";

const perks = [
  "Get added to your team roster",
  "Register for tournaments",
  "Track your goals, assists and blocks"
];

const FinishSignup = () => (
  <section class="mt-4 md:mt-5">
    <span class="text-[11px] font-bold uppercase tracking-wider text-field-saffron-700 md:text-xs">
      One step left
    </span>
    <h2 class="mt-1 font-display text-2xl font-extrabold leading-tight text-gray-900 dark:text-white md:text-3xl">
      Finish signing up
    </h2>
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
  </section>
);

export default FinishSignup;
