import { A } from "@solidjs/router";
import clsx from "clsx";
import { For, Match, Show, Switch } from "solid-js";

import { formatDates } from "../../dates";
import {
  awaitingTooLong,
  isMatchToday,
  matchState,
  matchWhen
} from "../../homeTones";
import { chip, chipTone } from "../../ui";
import { parseLocalDate, todayIST } from "../../utils";

const initials = title =>
  title
    .split(/\s+/)
    .filter(w => /^[A-Za-z]/.test(w))
    .slice(0, 2)
    .map(w => w[0].toUpperCase())
    .join("");

const RANK = { live: 0, awaiting: 1, scheduled: 2, final: 3 };
const rank = m => RANK[matchState(m)];

const Status = props => {
  const state = () => matchState(props.match);
  return (
    <span class="flex justify-end text-right text-xs font-semibold">
      <Switch
        fallback={
          <span class="text-gray-600">{matchWhen(props.match.time)}</span>
        }
      >
        <Match when={state() === "final"}>Final</Match>
        <Match when={state() === "live"}>
          <span class={clsx(chip, chipTone.red)}>
            <span class="live-red h-2 w-2 rounded-full bg-red-600" />
            LIVE
          </span>
        </Match>
        <Match when={state() === "awaiting"}>
          <span class="whitespace-nowrap leading-tight text-gray-600">
            Awaiting score
          </span>
        </Match>
      </Switch>
    </span>
  );
};

const LiveCard = props => {
  const event = () => props.tournament.event;
  const link = () => `/tournament/${event().slug}`;
  const rows = () =>
    props.matches
      .filter(m => matchState(m) !== "unscheduled" && !awaitingTooLong(m))
      .sort(
        (a, b) =>
          rank(a) - rank(b) ||
          (rank(a) === RANK.final
            ? new Date(b.time) - new Date(a.time)
            : new Date(a.time) - new Date(b.time))
      );
  const day = () =>
    Math.round((todayIST() - parseLocalDate(event().start_date)) / 864e5) + 1;
  const liveCount = () => rows().filter(m => matchState(m) === "live").length;
  const todayCount = () => rows().filter(m => isMatchToday(m.time)).length;

  return (
    <div class="overflow-hidden rounded-2xl border border-gray-200">
      <A href={link()} class="flex items-center gap-3 p-3 md:p-4">
        <Show
          when={props.tournament.logo_light}
          fallback={
            <div class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-field-indigo-50 font-display text-sm font-bold text-field-indigo-700 md:h-14 md:w-14 md:text-base">
              {initials(event().title)}
            </div>
          }
        >
          <img
            src={props.tournament.logo_light}
            alt=""
            class="h-11 w-11 shrink-0 rounded-xl object-contain md:h-14 md:w-14"
          />
        </Show>
        <div class="min-w-0 flex-1">
          <div class="truncate text-sm font-bold text-gray-900 md:text-base">
            {event().title}
          </div>
          <div class="truncate text-xs md:text-sm">
            {event().location} ·{" "}
            {formatDates(event().start_date, event().end_date)} · Day {day()}
          </div>
        </div>
        <span class="flex items-center gap-1.5 rounded-full bg-field-marigold-50 px-2.5 py-1 text-xs font-bold text-field-marigold-700">
          <span class="h-2 w-2 shrink-0 rounded-full bg-field-marigold-700" />
          Live
        </span>
      </A>
      <Show when={rows().length > 0}>
        <ul class="divide-y divide-gray-200 border-t border-gray-200 text-sm">
          <For each={rows().slice(0, 4)}>
            {(m, i) => (
              <li class={i() === 3 ? "hidden md:block" : ""}>
                <A
                  href={`/tournament/${event().slug}/match/${m.id}/live`}
                  class="grid min-h-[44px] grid-cols-[1fr_auto_1fr_88px] items-center gap-2 px-4 py-2.5"
                >
                  <span class="truncate text-right font-semibold text-gray-900">
                    {m.team_1.name}
                  </span>
                  <span
                    class={`min-w-[56px] text-center font-display font-extrabold md:text-lg ${matchState(m) === "live" ? "text-field-indigo-500" : "text-gray-900"}`}
                  >
                    {["final", "live"].includes(matchState(m))
                      ? `${m.score_team_1 ?? 0} – ${m.score_team_2 ?? 0}`
                      : "vs"}
                  </span>
                  <span class="truncate font-semibold text-gray-900">
                    {m.team_2.name}
                  </span>
                  <Status match={m} />
                </A>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <A
        href={`/tournament/${event().slug}/schedule`}
        class="flex min-h-[44px] items-center justify-between border-t border-gray-200 bg-gray-50 px-4 py-2.5 text-xs font-bold text-field-peacock-700"
      >
        <span>
          {liveCount()} {liveCount() === 1 ? "game" : "games"} live ·{" "}
          {todayCount()} today
          <Show when={rows().length > 3}>
            <span class="md:hidden"> · +{rows().length - 3} more</span>
          </Show>
          <Show when={rows().length > 4}>
            <span class="hidden md:inline"> · +{rows().length - 4} more</span>
          </Show>
        </span>
        <span>Full schedule →</span>
      </A>
    </div>
  );
};

export default LiveCard;
