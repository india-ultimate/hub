import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Show } from "solid-js";

import { formatDay } from "../../dates";
import { fetchTournamentCards } from "../../queries";
import { parseLocalDate, todayIST } from "../../utils";
import { ForehandScene, HandsScene } from "./disc";

const useBadge = () => {
  const query = createQuery(
    () => ["tournament-cards", "recent"],
    () => fetchTournamentCards("?recent=1")
  );
  return () => {
    const today = todayIST();
    const events = (query.data?.tournaments ?? []).map(t => t.event);
    const live = events.find(
      e =>
        parseLocalDate(e.start_date) <= today &&
        parseLocalDate(e.end_date) >= today
    );
    if (live) return { live: true, text: `Live now · ${live.title}` };
    const next = events
      .filter(e => parseLocalDate(e.start_date) > today)
      .sort(
        (a, b) => parseLocalDate(a.start_date) - parseLocalDate(b.start_date)
      )[0];
    if (!next) return null;
    const when = formatDay(next.start_date, "en-IN", {
      day: "numeric",
      month: "short"
    });
    return { live: false, text: `Upcoming: ${next.title} · ${when}` };
  };
};

const Badge = props => (
  <Show when={props.badge()}>
    {badge => (
      <span
        class={`inline-flex max-w-full items-center gap-2 rounded-full px-3 py-1 text-xs font-bold md:text-sm ${
          badge().live
            ? "bg-field-marigold-50 text-field-marigold-700"
            : "bg-field-peacock-50 text-field-peacock-700"
        }`}
      >
        <Show when={badge().live}>
          <span class="livedot h-2 w-2 shrink-0 rounded-full bg-field-marigold-500" />
        </Show>
        <span class="truncate">{badge().text}</span>
      </span>
    )}
  </Show>
);

const Hero = () => {
  const badge = useBadge();
  return (
    <section class="grid grid-cols-1 gap-6 py-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] md:items-start md:gap-8 md:pb-12 md:pt-2 lg:pt-0">
      <div>
        <div class="min-h-[28px]">
          <Badge badge={badge} />
        </div>
        <div class="mx-auto mt-2 max-w-[280px] md:hidden">
          <HandsScene />
        </div>
        <h1 class="mt-2 font-display text-[2.35rem] font-extrabold leading-none text-gray-900 dark:text-white md:mt-4 md:text-[3.4rem] md:leading-[.98]">
          Your home for <br class="hidden md:block" />
          <span class="bg-gradient-to-r from-field-saffron-500 via-field-peacock-500 to-field-green-500 bg-clip-text text-transparent">
            Ultimate in India.
          </span>
        </h1>
        <p class="mt-2 text-sm font-semibold md:mt-4 md:text-lg">
          Tournaments, teams, scores and stats.
        </p>
        <div class="mt-4 grid grid-cols-2 gap-2 md:mt-6 md:flex md:gap-3">
          <A
            href="/dashboard"
            class="lift rounded-xl bg-field-indigo-500 px-6 py-3.5 text-center text-sm font-bold text-white"
          >
            Register
          </A>
          <A
            href="/teams"
            class="lift rounded-xl bg-field-marigold-500 px-6 py-3.5 text-center text-sm font-bold text-field-indigo-500"
          >
            Find a team
          </A>
        </div>
      </div>
      <div class="hidden md:block">
        <ForehandScene />
      </div>
    </section>
  );
};

export default Hero;
