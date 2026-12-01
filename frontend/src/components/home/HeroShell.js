import { createQuery } from "@tanstack/solid-query";
import { Show } from "solid-js";

import { shortDate } from "../../homeTones";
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
    const when = shortDate(next.start_date);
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

const HeroShell = props => {
  const badge = useBadge();
  return (
    <section class="grid grid-cols-1 gap-6 py-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] md:items-start md:gap-8 md:pb-12 md:pt-2 lg:pt-0">
      <div>
        <div class="min-h-[28px]">
          <Badge badge={badge} />
        </div>
        <div class={`mx-auto mt-2 md:hidden ${props.handsClass}`}>
          <HandsScene plays={props.plays} />
        </div>
        {props.children}
      </div>
      <div class="hidden md:block">
        <ForehandScene plays={props.plays} />
      </div>
    </section>
  );
};

export default HeroShell;
