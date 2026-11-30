import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { chevronRight } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import { dayYear } from "../../homeTones";
import Dot from "../ui/Dot";
import Avatar from "./Avatar";

const RESULT = {
  W: "bg-field-green-50 text-field-green-700",
  L: "bg-red-50 text-red-700",
  D: "bg-gray-100 text-gray-700"
};
const WORD = { W: "Win", L: "Loss", D: "Draw" };

const RecentForm = props => (
  <Show when={props.form.length}>
    <section aria-labelledby="form-heading">
      <h2
        id="form-heading"
        class="mt-7 font-display text-xl font-extrabold text-gray-900"
      >
        Recent matches
        <Dot tone="saffron" />
      </h2>
      <ol
        role="list"
        class="mt-3 divide-y divide-gray-100 overflow-hidden rounded-2xl border border-gray-200 bg-white"
      >
        <For each={props.form}>
          {f => (
            <li>
              <A
                href={`/team/${f.opponent.slug}`}
                class="flex min-h-[56px] items-center gap-3 px-3 py-2 transition-colors duration-150 ease-out hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30 active:bg-gray-100 motion-reduce:transition-none"
              >
                <span
                  aria-hidden="true"
                  class={`inline-flex h-7 w-7 flex-none items-center justify-center rounded-lg font-display text-sm font-extrabold ${RESULT[f.result]}`}
                >
                  {f.result}
                </span>
                <span class="sr-only">{WORD[f.result]}</span>
                <span class="w-14 flex-none font-display text-sm font-bold tabular-nums text-gray-900">
                  {f.score_for}–{f.score_against}
                </span>
                <Avatar
                  src={f.opponent.image || f.opponent.image_url}
                  name={f.opponent.name}
                  size="h-7 w-7"
                />
                <span class="min-w-0 flex-1">
                  <span class="block break-words text-sm font-bold text-gray-900">
                    {f.opponent.name}
                  </span>
                  <span class="block text-xs text-gray-600">
                    {f.tournament_title} · {dayYear(f.date)}
                  </span>
                </span>
                <Icon
                  class="h-4 w-4 flex-none text-gray-500"
                  path={chevronRight}
                  aria-hidden="true"
                />
              </A>
            </li>
          )}
        </For>
      </ol>
    </section>
  </Show>
);

export default RecentForm;
