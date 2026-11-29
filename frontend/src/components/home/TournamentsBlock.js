import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import {
  fetchHomeChampions,
  fetchPublicMatches,
  fetchTournamentCards
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { parseLocalDate, todayIST } from "../../utils";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";
import LatestChampions from "./LatestChampions";
import LiveCard from "./LiveCard";
import UpNextCards from "./UpNextCards";

const Eyebrow = props => (
  <div class="mb-2 text-xs font-bold uppercase tracking-wider text-gray-500">
    {props.children}
  </div>
);

const TournamentsBlock = () => {
  const cards = createQuery(
    () => ["tournament-cards", "recent"],
    () => fetchTournamentCards("?recent=1")
  );
  const matches = createQuery(() => ["public-matches"], fetchPublicMatches);

  const bucket = () => {
    const today = todayIST();
    const out = { live: [], next: [] };
    (cards.data?.tournaments ?? []).forEach(t => {
      const start = parseLocalDate(t.event.start_date);
      const end = parseLocalDate(t.event.end_date);
      if (start <= today && end >= today) out.live.push(t);
      else if (start > today) out.next.push(t);
    });
    out.live.sort(
      (a, b) =>
        parseLocalDate(a.event.end_date) - parseLocalDate(b.event.end_date)
    );
    out.next.sort(
      (a, b) =>
        parseLocalDate(a.event.start_date) - parseLocalDate(b.event.start_date)
    );
    out.next = out.next.slice(0, 3);
    return out;
  };

  const champions = createQuery(() => ["home-champions"], fetchHomeChampions, {
    get enabled() {
      return cards.isSuccess && bucket().live.length === 0;
    },
    refetchOnWindowFocus: false
  });

  const hidden = () =>
    cards.isSuccess &&
    bucket().live.length === 0 &&
    bucket().next.length === 0 &&
    (champions.data ?? []).length === 0 &&
    !champions.isFetching;

  return (
    <Show when={!hidden()}>
      <section class="mt-10 md:mt-12">
        <div class="mb-4 flex items-end justify-between gap-4">
          <h2 class="font-display text-2xl font-extrabold text-gray-900 md:text-3xl">
            Tournaments
            <Dot tone="saffron" />
          </h2>
          <A
            href="/tournaments"
            class="inline-flex min-h-[44px] items-center text-sm font-bold text-field-peacock-700"
          >
            All tournaments →
          </A>
        </div>
        <Show when={cards.isLoading}>
          <Loading label="Loading tournaments">
            <Bar class="h-[260px] w-full !rounded-2xl" />
          </Loading>
        </Show>
        <Show when={cards.isError}>
          <LoadError onRetry={() => cards.refetch()} />
        </Show>
        <Show when={cards.isSuccess}>
          <div class="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <Show
              when={bucket().live.length > 0}
              fallback={
                <Show when={(champions.data ?? []).length > 0}>
                  <div>
                    <Eyebrow>Latest champions</Eyebrow>
                    <LatestChampions champions={champions.data} />
                  </div>
                </Show>
              }
            >
              <div>
                <Eyebrow>Live now</Eyebrow>
                <div class="grid grid-cols-1 gap-3">
                  <For each={bucket().live}>
                    {t => (
                      <LiveCard
                        tournament={t}
                        matches={(matches.data ?? []).filter(
                          m => m.tournament.slug === t.event.slug
                        )}
                      />
                    )}
                  </For>
                </div>
              </div>
            </Show>
            <Show when={bucket().next.length > 0}>
              <div>
                <Eyebrow>Upcoming</Eyebrow>
                <UpNextCards tournaments={bucket().next} />
              </div>
            </Show>
          </div>
        </Show>
      </section>
    </Show>
  );
};

export default TournamentsBlock;
