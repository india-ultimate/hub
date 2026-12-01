import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import {
  awaitingTooLong,
  ink,
  matchState,
  matchWhen,
  shortDate,
  tint
} from "../../homeTones";
import {
  fetchElections,
  fetchPublicMatches,
  fetchTickets,
  fetchTournamentCards,
  fetchUserRegistrations
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { parseLocalDate, todayIST } from "../../utils";
import { MiniDisc } from "./disc";
import Greeting from "./Greeting";

const OPEN_STATUSES = ["OPN", "PRG"];
const OPTIONAL_FIELDS = ["profile_pic_url", "state_ut", "occupation"];

const HeyTiles = () => {
  const [store] = useStore();
  const player = () => store.data.player;
  const wards = () => store.data.wards ?? [];
  const enabled = () => !!player();

  const regs = createQuery(() => ["me-registrations"], fetchUserRegistrations, {
    get enabled() {
      return enabled();
    }
  });
  const matches = createQuery(() => ["public-matches"], fetchPublicMatches, {
    get enabled() {
      return enabled();
    },
    refetchOnWindowFocus: false
  });
  const cards = createQuery(
    () => ["tournament-cards", "recent"],
    () => fetchTournamentCards("?recent=1"),
    {
      get enabled() {
        return enabled();
      }
    }
  );
  const elections = createQuery(() => ["elections"], fetchElections);
  const tickets = createQuery(
    () => ["home-open-tickets"],
    () => fetchTickets({ mine: true, status: OPEN_STATUSES })
  );

  const loading = () =>
    elections.isLoading ||
    tickets.isLoading ||
    (enabled() && (regs.isLoading || matches.isLoading || cards.isLoading));

  const memberTile = () => {
    const sub = player().subscription;
    const active = sub?.is_active && parseLocalDate(sub.end_date) >= todayIST();
    return active
      ? {
          label: "Member",
          value: "Active",
          sub: `Until ${shortDate(sub.end_date)}`,
          tone: "green",
          href: `/subscription/${player().id}`
        }
      : {
          label: "Member",
          value: "Get membership",
          tone: "green",
          href: `/subscription/${player().id}`
        };
  };

  const matchTile = () => {
    const mine = new Set(
      (regs.data ?? []).map(r => `${r.event_id}:${r.team.id}`)
    );
    const isMine = (m, team) =>
      !!team && mine.has(`${m.tournament?.event_id}:${team.id}`);
    const next = (matches.data ?? [])
      .filter(
        m =>
          ["live", "awaiting", "scheduled"].includes(matchState(m)) &&
          !awaitingTooLong(m) &&
          (isMine(m, m.team_1) || isMine(m, m.team_2))
      )
      .sort((a, b) => new Date(a.time) - new Date(b.time))[0];
    if (!next) return null;
    const opponent = isMine(next, next.team_1) ? next.team_2 : next.team_1;
    const state = matchState(next);
    return {
      label:
        {
          live: "Live now",
          awaiting: "Awaiting score"
        }[state] ?? "Next match",
      value: matchWhen(next.time),
      sub: opponent && `vs ${opponent.name.trim()}`,
      tone: "marigold",
      live: state === "live",
      href: `/tournament/${next.tournament.slug}`
    };
  };

  const teamTile = () => {
    const list = regs.data ?? [];
    if (list.length === 0) return null;
    const today = todayIST();
    const ends = new Map(
      (cards.data?.tournaments ?? []).map(t => [t.event.id, t.event.end_date])
    );
    const current =
      list.find(
        r =>
          ends.has(r.event_id) && parseLocalDate(ends.get(r.event_id)) >= today
      ) ?? list[0];
    return {
      label: "Your team",
      value: current.team.name.trim(),
      sub: current.event_name,
      tone: "peacock",
      href: `/team/${current.team.slug}`
    };
  };

  const voteTile = () => {
    const now = new Date();
    const open = (elections.data ?? []).filter(
      e =>
        e.is_active &&
        new Date(e.start_date) <= now &&
        new Date(e.end_date) >= now
    );
    if (open.length === 0) return null;
    return {
      label: "Vote",
      value: "Open",
      sub: `Closes ${shortDate(open[0].end_date)}`,
      tone: "saffron",
      href: open.length === 1 ? `/election/${open[0].id}` : "/elections"
    };
  };

  const helpTile = () => {
    const count = tickets.data?.count ?? 0;
    return count > 0
      ? {
          label: "Help",
          value: `${count} open`,
          tone: "indigo",
          href: "/tickets"
        }
      : null;
  };

  const pageTile = () => {
    if (!player().slug) return null;
    const missing = OPTIONAL_FIELDS.filter(f => !player()[f]).length;
    return {
      label: "Your page",
      value: "Share",
      sub:
        missing > 0
          ? `Add ${missing} ${missing === 1 ? "detail" : "details"}`
          : "",
      tone: "gray",
      href: `/player/${player().slug}`
    };
  };

  const playersTile = () => ({
    label: "Your players",
    value: wards()
      .map(w => w.first_name)
      .join(", "),
    tone: "peacock",
    href: "/dashboard"
  });

  const tiles = () =>
    (player()
      ? [
          memberTile(),
          matchTile(),
          teamTile(),
          voteTile(),
          helpTile(),
          pageTile()
        ]
      : [playersTile(), voteTile(), helpTile()]
    ).filter(Boolean);

  const firstName = () => store.data.first_name || player()?.first_name;

  return (
    <section class="py-6 md:py-10">
      <Greeting name={firstName()} />
      <div class="mt-4 grid min-h-[84px] grid-cols-2 gap-2 sm:grid-cols-2 md:mt-5 md:min-h-[104px] md:gap-3 lg:grid-cols-3">
        <Show
          when={!loading()}
          fallback={
            <Loading label="Loading your tiles" quiet={false} class="contents">
              <For each={[0, 1, 2, 3, 4, 5]}>
                {() => <Bar class="h-[84px] !rounded-2xl md:h-[104px]" />}
              </For>
            </Loading>
          }
        >
          <For each={tiles()}>
            {tile => (
              <A
                href={tile.href}
                class={`lift min-w-0 rounded-2xl p-3 md:p-4 ${tint[tile.tone]}`}
              >
                <div
                  class={`flex items-center justify-between text-[11px] font-bold uppercase tracking-wider md:text-xs ${ink[tile.tone]}`}
                >
                  <span class="flex items-center gap-1.5">
                    <Show when={tile.live}>
                      <span class="live-red h-2 w-2 rounded-full bg-red-600" />
                    </Show>
                    {tile.label}
                  </span>
                  <Show when={tile.live}>
                    <MiniDisc />
                  </Show>
                </div>
                <div class="line-clamp-2 break-words font-display text-xl font-extrabold leading-tight text-gray-900 md:mt-1 md:text-2xl">
                  {tile.value}
                </div>
                <Show when={tile.sub}>
                  <div
                    class={`truncate text-[11px] font-semibold md:text-xs ${ink[tile.tone]}`}
                  >
                    {tile.sub}
                  </div>
                </Show>
              </A>
            )}
          </For>
        </Show>
      </div>
    </section>
  );
};

export default HeyTiles;
