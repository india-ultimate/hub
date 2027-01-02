import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { calendar, chevronRight, star } from "solid-heroicons/solid";
import { Show } from "solid-js";

import { formatDates } from "../../dates";
import RoleBadge from "../roster/role-badges/RoleBadge";
import Avatar from "../ui/Avatar";
import Placement from "./Placement";

const NON_PLAYING = new Set(["COACH", "ACOACH", "MNGR"]);

const StatChip = props => (
  <span class="rounded-full bg-gray-100 px-2.5 py-1 font-semibold text-gray-700">
    <b class="font-display text-gray-900">{props.value}</b>{" "}
    {props.value === 1 ? props.label : `${props.label}s`}
  </span>
);

const AwardChip = props => (
  <span
    class={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-bold ${props.class}`}
  >
    <Icon class="h-3 w-3" path={star} />
    {props.label} ×{props.count}
  </span>
);

const Note = props => (
  <p class="mt-1 text-xs italic text-gray-600">{props.children}</p>
);

const TournamentCard = props => {
  const t = () => props.tournament;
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
  const noPlayingStats = () =>
    t().role === "MNGR"
      ? "Managed, so no playing stats"
      : "Coached, so no playing stats";

  return (
    <article
      class={`rounded-2xl border border-gray-200 bg-white p-4 ${props.pinned ? "ring-2 ring-field-indigo-500" : ""}`}
    >
      <div class="flex items-start gap-3">
        <Show when={t().logo_light || t().logo_dark}>
          {logo(t().logo_light ?? t().logo_dark, "light", "dark:hidden")}
          {logo(t().logo_dark ?? t().logo_light, "dark", "hidden dark:block")}
        </Show>
        <div class="min-w-0 flex-1">
          <A
            href={`/tournament/${t().slug}`}
            class="inline-flex min-h-[44px] items-center font-display font-bold text-gray-900 hover:text-field-indigo-500 focus-visible:rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            {t().title}
          </A>
          <div class="mt-0.5 flex items-center gap-1 text-xs text-gray-600">
            <Icon class="h-3.5 w-3.5 flex-none" path={calendar} />
            <span class="truncate">
              {formatDates(t().start_date, t().end_date)}
              {t().location ? ` · ${t().location}` : ""}
            </span>
          </div>
        </div>
        <Placement t={t()} />
      </div>
      <A
        href={`/tournament/${t().slug}/team/${t().team.slug}`}
        class="mt-3 flex min-h-[44px] items-center gap-2 rounded-lg px-1 py-2 text-sm hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
      >
        <Avatar
          src={t().team.image || t().team.image_url}
          name={t().team.name}
          px="28"
          lazy
          class="h-7 w-7 rounded-full text-xs"
        />
        <span class="font-medium text-gray-800">{t().team.name}</span>
        <RoleBadge role={t().role} />
        <Icon class="ml-auto h-4 w-4 text-gray-400" path={chevronRight} />
      </A>
      <Show
        when={t().is_playing && !NON_PLAYING.has(t().role)}
        fallback={<Note>{noPlayingStats()}</Note>}
      >
        <div class="mt-2 flex flex-wrap gap-1.5 text-xs text-gray-600">
          <Show
            when={t().stats}
            fallback={<Note>Stats not tracked at this tournament</Note>}
          >
            <StatChip value={t().stats.goals} label="goal" />
            <StatChip value={t().stats.assists} label="assist" />
            <StatChip value={t().stats.blocks} label="block" />
            <StatChip value={t().stats.games} label="game" />
          </Show>
          <Show when={t().mvp}>
            <AwardChip
              label="MVP"
              count={t().mvp}
              class="bg-field-marigold-50 text-field-marigold-700"
            />
          </Show>
          <Show when={t().msp}>
            <AwardChip
              label="MSP"
              count={t().msp}
              class="bg-field-green-50 text-field-green-700"
            />
          </Show>
        </div>
      </Show>
    </article>
  );
};

export default TournamentCard;
