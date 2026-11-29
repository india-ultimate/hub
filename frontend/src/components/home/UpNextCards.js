import { A } from "@solidjs/router";
import { For } from "solid-js";

import { formatDates } from "../../dates";
import { ink, plural, shortDate, tint } from "../../homeTones";
import { parseLocalDate, todayIST, tournamentLink } from "../../utils";

const badge = event => {
  const today = todayIST();
  const opens = event.team_registration_start_date;
  const closes = event.team_registration_end_date;
  if (opens && parseLocalDate(opens) > today)
    return { text: `Opens ${shortDate(opens)}`, tone: "gray" };
  if (closes && parseLocalDate(closes) >= today) {
    const days = (parseLocalDate(closes) - today) / 864e5;
    if (days <= 6)
      return {
        text: `Register by ${parseLocalDate(closes).toLocaleDateString("en-IN", { weekday: "short" })}`,
        tone: "saffron"
      };
    return { text: `Closes ${shortDate(closes)}`, tone: "green" };
  }
  return null;
};

const UpNextCards = props => (
  <div class="grid grid-cols-1 gap-2 md:gap-3">
    <For each={props.tournaments}>
      {tournament => {
        const event = tournament.event;
        const b = badge(event);
        return (
          <A
            href={tournamentLink(tournament)}
            class="lift block min-h-[44px] rounded-2xl border border-gray-200 p-3 md:p-4"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="text-sm font-bold text-gray-900 md:text-base">
                {event.title}
              </div>
              {b && (
                <span
                  class={`shrink-0 rounded-full px-2 py-0.5 text-xs font-bold ${tint[b.tone]} ${ink[b.tone]}`}
                >
                  {b.text}
                </span>
              )}
            </div>
            <div class="text-xs md:text-sm">
              {event.location} · {formatDates(event.start_date, event.end_date)}
              {tournament.team_count > 0 &&
                ` · ${tournament.team_count} ${plural(tournament.team_count, "team", "teams")} in`}
            </div>
          </A>
        );
      }}
    </For>
  </div>
);

export default UpNextCards;
