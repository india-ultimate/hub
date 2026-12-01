import { A } from "@solidjs/router";
import clsx from "clsx";
import { createSignal, For, onCleanup, Show } from "solid-js";

import { teamSnapshot, toggleStar, untilStart } from "../../following";
import { istWallNow, matchClock } from "../../homeTones";
import { chip, chipTone, selectClass } from "../../ui";
import FollowNote from "./FollowNote";
import StarButton from "./StarButton";

const ordinal = n => {
  const tail = n % 100;
  if (tail >= 11 && tail <= 13) return `${n}th`;
  return `${n}${["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
};

const Row = props => {
  const team = () => props.team;
  const snapshot = () => props.snapshot;
  const match = () => snapshot().match;
  const teamNo = () => (match().team_1?.id === team().id ? 1 : 2);
  const opponent = () =>
    match()[`team_${teamNo() === 1 ? 2 : 1}`]?.name ?? "TBD";
  const mine = () => match()[`score_team_${teamNo()}`];
  const theirs = () => match()[`score_team_${teamNo() === 1 ? 2 : 1}`];
  const liveScore = () => {
    const stats = match().stats;
    return stats?.score_team_1 != null && stats?.score_team_2 != null
      ? `${stats[`score_team_${teamNo()}`]}–${stats[`score_team_${teamNo() === 1 ? 2 : 1}`]}`
      : "";
  };
  const context = () =>
    [`vs ${opponent()}`, snapshot().kind !== "last" && match().field?.name]
      .filter(Boolean)
      .join(", ");
  const place = () => {
    const rank = props.rank;
    return props.complete && rank ? `${ordinal(rank)} place · ` : "";
  };

  return (
    <li
      class={clsx(
        "flex items-center gap-2 px-4 py-2",
        props.own && "border-l-4 border-field-indigo-500 bg-field-indigo-50"
      )}
    >
      <div class="min-w-0 flex-1">
        <Show when={props.own}>
          <p class="text-xs font-bold uppercase tracking-wider text-field-indigo-700">
            Your team
          </p>
        </Show>
        <A
          href={`/tournament/${props.slug}/team/${team().slug}`}
          class="inline-flex min-h-[44px] items-center font-display text-lg font-extrabold text-gray-900 [overflow-wrap:anywhere] hover:text-field-indigo-500"
        >
          {team().name}
        </A>
        <Show
          when={props.loaded}
          fallback={<p class="text-sm text-gray-500">Loading matches</p>}
        >
          <Show
            when={snapshot().kind !== "none"}
            fallback={
              <p class="text-sm font-semibold text-gray-600">No matches yet</p>
            }
          >
            <p class="flex items-center gap-2 text-sm font-semibold text-gray-600">
              <Show when={snapshot().kind === "live"}>
                <span class={clsx(chip, chipTone.red)}>
                  <span class="live-red h-2 w-2 rounded-full bg-red-600" />
                  LIVE
                </span>
                <Show when={liveScore()}>
                  <span class="text-gray-900">{liveScore()}</span>
                </Show>
              </Show>
              <Show when={snapshot().kind === "next"}>
                <span class="whitespace-nowrap text-gray-900">
                  {matchClock(match().time)} ·{" "}
                  {untilStart(match().time, props.now)}
                </span>
              </Show>
              <Show when={snapshot().kind === "awaiting"}>
                <span class={clsx(chip, chipTone.done)}>Awaiting score</span>
              </Show>
              <Show when={snapshot().kind === "last"}>
                <span class="whitespace-nowrap">
                  {place()}
                  <Show
                    when={mine() != null && theirs() != null}
                    fallback="Final"
                  >
                    {mine() > theirs()
                      ? "Won"
                      : mine() < theirs()
                        ? "Lost"
                        : "Drew"}{" "}
                    {mine()}–{theirs()}
                  </Show>
                </span>
              </Show>
            </p>
            <p
              class="truncate pb-1 text-sm font-semibold text-gray-600"
              title={context()}
            >
              {context()}
            </p>
          </Show>
        </Show>
        <Show when={props.own}>
          <A
            href={`/tournament/${props.slug}/team/${team().slug}`}
            class="inline-flex min-h-[44px] items-center text-sm font-bold text-field-indigo-700 hover:underline"
          >
            Matches and roster ›
          </A>
        </Show>
      </div>
      <Show when={!props.own}>
        <StarButton slug={props.slug} team={team()} teamIds={props.teamIds} />
      </Show>
    </li>
  );
};

const FollowingCard = props => {
  const [tick, setTick] = createSignal(0);
  const ticker = setInterval(() => setTick(t => t + 1), 60_000);
  onCleanup(() => clearInterval(ticker));
  const now = () => {
    tick();
    return istWallNow();
  };

  const teams = () => props.tournament.teams ?? [];
  const byId = id => teams().find(team => team.id === id);
  const followed = () => props.ids.map(byId).filter(Boolean);
  const rankOf = id =>
    Object.entries(props.tournament.current_seeding ?? {}).find(
      ([, teamId]) => Number(teamId) === id
    )?.[0];

  return (
    <Show
      when={followed().length}
      fallback={
        <Show when={teams().length}>
          <div class="mb-6 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm font-semibold text-gray-600">
            <label for="follow-team">
              ☆ Follow a team to see its next game here
            </label>
            <select
              id="follow-team"
              class={clsx(selectClass, "min-h-[44px] sm:w-64")}
              onChange={e => {
                const id = Number(e.currentTarget.value);
                e.currentTarget.value = "";
                if (id) toggleStar(props.slug, id);
              }}
            >
              <option value="">Choose a team</option>
              <For each={teams()}>
                {team => <option value={team.id}>{team.name}</option>}
              </For>
            </select>
          </div>
          <FollowNote slug={props.slug} teamIds={props.teamIds} />
        </Show>
      }
    >
      <section
        aria-label="Following"
        class="mb-6 overflow-hidden rounded-2xl border border-gray-200 bg-white"
      >
        <h2 class="px-4 pt-3 text-xs font-bold uppercase tracking-wider text-gray-600">
          Following
        </h2>
        <ul class="divide-y divide-gray-100">
          <For each={followed()}>
            {team => (
              <Row
                slug={props.slug}
                team={team}
                own={props.mine.includes(team.id)}
                teamIds={props.teamIds}
                loaded={props.matches.isSuccess}
                snapshot={teamSnapshot(props.matches.data, team.id, now())}
                now={now()}
                rank={rankOf(team.id)}
                complete={props.tournament.status === "COM"}
              />
            )}
          </For>
        </ul>
      </section>
      <FollowNote slug={props.slug} teamIds={props.teamIds} />
    </Show>
  );
};

export default FollowingCard;
