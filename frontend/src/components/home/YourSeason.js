import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { ink, plural, tint } from "../../homeTones";
import { fetchHomeSeason } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { todayIST } from "../../utils";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";

const NUMBERS = [
  ["goals", "Goals", "peacock"],
  ["assists", "Assists", "green"],
  ["blocks", "Blocks", "saffron"],
  ["mvp", "MVP", "marigold"],
  ["msp", "MSP", "indigo"]
];

const YourSeason = () => {
  const [store] = useStore();
  const season = createQuery(() => ["home-season"], fetchHomeSeason, {
    refetchOnWindowFocus: false
  });

  const rows = () => {
    const s = season.data;
    return [
      s.favourite_target && [
        "Favourite target",
        `${s.favourite_target.name} · ${s.favourite_target.assists} ${s.favourite_target.assists === 1 ? "assist" : "assists"}`
      ],
      s.best_tournament && [
        "Best tournament",
        `${s.best_tournament.title} · ${s.best_tournament.goals} ${s.best_tournament.goals === 1 ? "goal" : "goals"}`
      ],
      s.streak > 0 && [
        "Streak",
        `${s.streak} ${plural(s.streak, "game", "games")} in a row with a goal or assist`
      ]
    ].filter(Boolean);
  };

  return (
    <section class="border-t border-gray-200 pt-6 dark:border-gray-700 md:pt-10">
      <div class="flex items-end justify-between gap-4">
        <h2 class="font-display text-2xl font-extrabold text-gray-900 dark:text-white md:text-3xl">
          Your {season.data?.year ?? todayIST().getFullYear()} season
          <Dot tone="peacock" />
        </h2>
        <Show when={store.data.player?.slug}>
          <A
            href={`/player/${store.data.player.slug}`}
            class="inline-flex min-h-[44px] items-center text-xs font-bold text-field-peacock-700 md:text-sm"
          >
            Your page →
          </A>
        </Show>
      </div>
      <Show
        when={season.data}
        fallback={
          <>
            <Show when={season.isLoading}>
              <Loading label="Loading your season" class="mt-4">
                <Bar class="h-[76px] w-full !rounded-2xl md:h-[116px]" />
              </Loading>
            </Show>
            <Show when={season.isError}>
              <LoadError class="mt-4" onRetry={() => season.refetch()} />
            </Show>
          </>
        }
      >
        <div class="mt-4 grid grid-cols-1 gap-2 md:gap-3 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
          <div class="grid grid-cols-5 gap-1.5 md:gap-2">
            <For each={NUMBERS}>
              {([key, label, tone]) => (
                <div
                  class={`rounded-xl py-2 text-center md:rounded-2xl md:p-4 ${tint[tone]}`}
                >
                  <div
                    class={`font-display text-2xl font-extrabold md:text-4xl ${ink[tone]}`}
                  >
                    {season.data[key]}
                  </div>
                  <div
                    class={`text-[10px] font-bold uppercase tracking-wider md:text-xs ${ink[tone]}`}
                  >
                    {label}
                  </div>
                </div>
              )}
            </For>
          </div>
          <Show when={rows().length > 0}>
            <div class="divide-y divide-gray-200 rounded-xl border border-gray-200 dark:divide-gray-700 dark:border-gray-700 md:rounded-2xl">
              <For each={rows()}>
                {([key, value]) => (
                  <div class="flex items-center justify-between gap-3 px-3 py-2 text-xs md:px-4 md:py-2.5 md:text-sm">
                    <span class="font-semibold">{key}</span>
                    <span class="text-right font-bold text-gray-900 dark:text-white">
                      {value}
                    </span>
                  </div>
                )}
              </For>
            </div>
          </Show>
        </div>
      </Show>
    </section>
  );
};

export default YourSeason;
