import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import {
  calendar,
  chevronDown,
  chevronRight,
  play
} from "solid-heroicons/solid";
import { createSignal, For, Show } from "solid-js";

import { formatDates } from "../../dates";
import { parseLocalDate, todayIST } from "../../utils";
import Placement from "../player-profile/Placement";
import VideoCard from "../videos/VideoCard";

const chip = "rounded-full bg-gray-100 px-2.5 py-1 font-semibold text-gray-700";

const result = m => {
  if (m.score_for == null) return null;
  const won = m.score_for > m.score_against;
  const word = won ? "Won" : m.score_for < m.score_against ? "Lost" : "Drew";
  return `${word} ${m.score_for}–${m.score_against}`;
};

const line = m => [result(m), m.stage].filter(Boolean).join(" · ");

const TeamTournamentCard = props => {
  const t = () => props.tournament;
  const videos = () => props.videos ?? [];
  const [watching, setWatching] = createSignal(false);
  const panel = () => `videos-${t().slug}-${t().division}`;
  const logo = (src, theme, hide) => (
    <img
      src={src}
      alt=""
      data-logo={theme}
      width="44"
      height="44"
      loading="lazy"
      class={`h-11 w-11 flex-none rounded-lg object-contain ${hide}`}
    />
  );
  const upcoming = () =>
    t().status === "SCH" && parseLocalDate(t().start_date) > todayIST();
  const record = () =>
    `${t().record.wins}–${t().record.losses}${t().record.draws ? `–${t().record.draws}` : ""}`;
  return (
    <article
      data-first-new={props.firstNew ? "" : undefined}
      class="rounded-2xl border border-gray-200 bg-white p-4"
    >
      <div class="flex items-start gap-3">
        <Show when={t().logo_light || t().logo_dark}>
          {logo(t().logo_light ?? t().logo_dark, "light", "dark:hidden")}
          {logo(t().logo_dark ?? t().logo_light, "dark", "hidden dark:block")}
        </Show>
        <div class="min-w-0 flex-1">
          <h4 class="contents">
            <A
              href={`/tournament/${t().slug}`}
              class="inline-flex min-h-[44px] items-center font-display font-bold text-gray-900 hover:text-field-indigo-500 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
            >
              {t().title}
            </A>
          </h4>
          <div class="mt-0.5 flex items-start gap-1 text-xs text-gray-600">
            <Icon
              class="mt-0.5 h-3.5 w-3.5 flex-none"
              path={calendar}
              aria-hidden="true"
            />
            <span class="min-w-0 break-words">
              {formatDates(t().start_date, t().end_date)}
              {t().location ? ` · ${t().location}` : ""}
            </span>
          </div>
        </div>
        <Placement t={t()} />
      </div>
      <div class="mt-2 flex flex-wrap gap-1.5 text-xs">
        <span class={chip}>{t().division}</span>
        <Show when={t().record}>
          <span class="rounded-full bg-gray-100 px-2.5 py-1 font-semibold text-gray-700">
            <span class="text-gray-600">W–L </span>
            <b class="font-display text-gray-900">{record()}</b>
          </span>
        </Show>
        <Show when={upcoming()}>
          <span class="rounded-full bg-field-peacock-50 px-2.5 py-1 font-bold text-field-peacock-700">
            Upcoming
          </span>
        </Show>
        <Show when={t().spirit_rank}>
          <span class="rounded-full bg-field-green-50 px-2.5 py-1 font-bold text-field-green-700">
            Spirit #{t().spirit_rank}
          </span>
        </Show>
      </div>
      <Show when={videos().length}>
        <button
          type="button"
          aria-expanded={watching()}
          aria-controls={panel()}
          onClick={() => setWatching(!watching())}
          class="active:bg-field-indigo-100 mt-2 flex min-h-[44px] w-full items-center gap-2 rounded-lg px-1 py-2 text-left text-sm font-bold text-field-indigo-700 hover:bg-field-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
        >
          <Icon class="h-4 w-4" path={play} aria-hidden="true" />
          Watch {videos().length} {videos().length === 1 ? "video" : "videos"}
          <Icon
            class={`ml-auto h-4 w-4 transition-transform motion-reduce:transition-none ${watching() ? "rotate-180" : ""}`}
            path={chevronDown}
            aria-hidden="true"
          />
        </button>
        <div
          id={panel()}
          hidden={!watching()}
          class={watching() ? "mt-1 grid gap-2" : "hidden"}
        >
          <Show when={watching()}>
            <For each={videos()}>
              {m => (
                <VideoCard
                  row
                  video={m.videos[0]}
                  parts={m.videos.slice(1)}
                  title={m.title ?? `v ${m.opponent.name}`}
                  line={line(m)}
                />
              )}
            </For>
          </Show>
        </div>
      </Show>
      <A
        href={`/tournament/${t().slug}/team/${props.team.slug}`}
        class="mt-2 flex min-h-[44px] items-center gap-2 rounded-lg px-1 py-2 text-sm font-bold text-gray-900 hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:bg-gray-100"
      >
        Matches &amp; roster
        <Icon
          class="ml-auto h-4 w-4 text-gray-600"
          path={chevronRight}
          aria-hidden="true"
        />
      </A>
    </article>
  );
};

export default TeamTournamentCard;
