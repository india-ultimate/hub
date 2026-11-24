import { A } from "@solidjs/router";
import { For, Show } from "solid-js";

import { plural, shortDate } from "../../homeTones";

const TROPHY =
  "M6 3h8v4a4 4 0 01-8 0zM6 5H3.5a2.5 2.5 0 002.8 3M14 5h2.5a2.5 2.5 0 01-2.8 3M10 11v3M7 17h6M8 14h4v3H8z";

const Trophy = props => (
  <svg
    class={props.class}
    viewBox="0 0 20 20"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path d={TROPHY} />
  </svg>
);

const Team = props => (
  <Show when={props.team?.slug} fallback={props.team?.name}>
    <A
      href={`/team/${props.team.slug}`}
      class="hover:underline focus-visible:underline"
    >
      {props.team.name}
    </A>
  </Show>
);

const Tournament = props => (
  <Show when={props.c.slug} fallback={props.fallback}>
    <A
      href={`/tournament/${props.c.slug}`}
      class={`${props.class} hover:underline focus-visible:underline`}
    >
      {props.children}
    </A>
  </Show>
);

const LatestChampions = props => (
  <div class="overflow-hidden rounded-2xl border border-gray-200">
    <Show when={props.champions[0]}>
      {c => (
        <div class="bg-field-indigo-500 p-4 text-white md:p-5">
          <Show
            when={c().slug}
            fallback={
              <div class="flex min-h-[44px] items-center gap-2 text-xs font-bold uppercase tracking-wider text-field-marigold-500">
                <Trophy class="h-4 w-4 shrink-0 text-field-marigold-500" />
                <span class="truncate">Champions · {c().title}</span>
              </div>
            }
          >
            <A
              href={`/tournament/${c().slug}`}
              class="flex min-h-[44px] items-center gap-2 text-xs font-bold uppercase tracking-wider text-field-marigold-500 hover:underline focus-visible:underline"
            >
              <Trophy class="h-4 w-4 shrink-0 text-field-marigold-500" />
              <span class="truncate">Champions · {c().title}</span>
            </A>
          </Show>
          <div class="mt-1 font-display text-3xl font-extrabold md:text-4xl">
            <Team team={c().first} />
          </div>
          <Show when={c().final}>
            <div class="mt-3 grid grid-cols-[1fr_auto_1fr] items-center gap-3 rounded-xl bg-white/10 px-3 py-2 text-sm font-semibold">
              <span class="truncate">
                <Team team={c().first} />
              </span>
              <span class="font-display text-xl font-extrabold text-field-marigold-500">
                {c().final[0]}–{c().final[1]}
              </span>
              <span class="truncate text-right">
                <Team team={c().second} />
              </span>
            </div>
          </Show>
          <div class="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-semibold text-white/80">
            <span>{c().city}</span>
            <span>{shortDate(c().end_date)}</span>
            <span>
              {c().team_count} {plural(c().team_count, "team", "teams")}
            </span>
            <Show when={c().third}>
              <span>
                3rd · <Team team={c().third} />
              </span>
            </Show>
            <Show when={c().spirit}>
              <span>
                Spirit · <Team team={c().spirit} />
              </span>
            </Show>
          </div>
        </div>
      )}
    </Show>
    <ul class="divide-y divide-gray-200">
      <For each={props.champions.slice(1, 3)}>
        {c => (
          <li class="flex min-h-[44px] items-center gap-3 px-4 py-2.5">
            <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-field-marigold-50">
              <Trophy class="h-4 w-4 text-field-marigold-700" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm font-bold text-gray-900">
                <Team team={c.first} />
              </span>
              <Tournament
                c={c}
                class="block truncate text-xs"
                fallback={<span class="block truncate text-xs">{c.title}</span>}
              >
                {c.title}
              </Tournament>
            </span>
            <Show when={c.final}>
              <span class="text-xs font-semibold">
                {c.final[0]}–{c.final[1]}
              </span>
            </Show>
          </li>
        )}
      </For>
    </ul>
  </div>
);

export default LatestChampions;
