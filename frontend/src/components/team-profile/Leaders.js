import { For, Show } from "solid-js";

import { PlayerLink } from "../../playerLinks";
import Dot from "../ui/Dot";
import Avatar from "./Avatar";

const MEDAL = {
  1: "bg-field-marigold-500 text-field-indigo-700",
  2: "bg-gray-200 text-gray-800",
  3: "bg-field-saffron-50 text-field-saffron-700"
};

const CATEGORIES = [
  ["goals", "Goals"],
  ["assists", "Assists"],
  ["blocks", "Blocks"],
  ["mvp", "MVP"],
  ["msp", "MSP"]
];

const Leaders = props => {
  const from = () => ({ label: props.team.name });
  const shown = () => CATEGORIES.filter(([key]) => props.leaders[key].length);
  return (
    <Show when={shown().length}>
      <section
        aria-labelledby="leaders-heading"
        class="min-w-0 md:only:col-span-2"
      >
        <h2
          id="leaders-heading"
          class="font-display text-xl font-extrabold text-gray-900"
        >
          Team leaders
          <Dot tone="saffron" />
        </h2>
        <div class="mt-3 grid gap-3 sm:grid-cols-2 md:grid-cols-1">
          <For each={shown()}>
            {([key, label]) => (
              <div
                data-leaders={key}
                class="rounded-2xl border border-gray-200 bg-white p-3"
              >
                <h3 class="px-1 text-xs font-bold uppercase tracking-wider text-gray-600">
                  {label}
                </h3>
                <ol role="list" class="mt-1">
                  <For each={props.leaders[key]}>
                    {(entry, i) => (
                      <li class="flex min-h-[44px] items-center gap-2 px-1 text-sm">
                        <span
                          class={`inline-flex h-6 w-6 flex-none items-center justify-center rounded-full text-xs font-bold tabular-nums ${MEDAL[i() + 1] ?? "bg-gray-100 text-gray-700"}`}
                        >
                          {i() + 1}
                        </span>
                        <PlayerLink
                          slug={entry.player.slug}
                          from={from()}
                          class="flex min-h-[44px] min-w-0 flex-1 items-center gap-2 rounded-lg hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:bg-gray-100"
                        >
                          <Avatar
                            src={entry.player.profile_pic_url}
                            name={entry.player.full_name}
                            size="h-8 w-8"
                          />
                          <span class="min-w-0 break-words font-medium text-gray-900">
                            {entry.player.full_name}
                          </span>
                        </PlayerLink>
                        <b class="flex-none font-display tabular-nums text-gray-900">
                          {entry.value}
                        </b>
                      </li>
                    )}
                  </For>
                </ol>
              </div>
            )}
          </For>
        </div>
      </section>
    </Show>
  );
};

export default Leaders;
