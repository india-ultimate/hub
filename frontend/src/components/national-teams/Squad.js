import { A, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { card, focusRing, secondaryButton } from "../../committees";
import { chip, eventLine, placingLabel } from "../../nationalTeams";
import { fetchSquad } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Error404 from "../Error404";

const PLAYING = ["Player", "Captain", "Spirit Captain"];

const stats = member =>
  [member.games, member.goals, member.assists].every(n => !n)
    ? ""
    : [
        [member.games, "games"],
        [member.goals, "goals"],
        [member.assists, "assists"]
      ]
        .filter(([n]) => n != null)
        .map(([n, label]) => `${n} ${label}`)
        .join(" · ");

const Member = props => (
  <li class="flex min-h-[44px] items-center gap-3 px-4 py-2">
    <span class="w-7 text-right text-sm tabular-nums text-gray-600 dark:text-gray-400">
      {props.member.jersey ?? ""}
    </span>
    <div class="min-w-0 flex-1">
      <Show
        when={props.member.player}
        fallback={
          <span class="font-medium text-gray-900 dark:text-white">
            {props.member.name}
            <span class="text-sm font-normal text-gray-600 dark:text-gray-400">
              {" "}
              (not on Hub yet)
            </span>
          </span>
        }
      >
        <A
          href={`/player/${props.member.player.slug}`}
          class={`rounded font-medium text-blue-700 hover:underline dark:text-blue-300 ${focusRing}`}
        >
          {props.member.name}
        </A>
      </Show>
      <Show when={props.member.role !== "Player"}>
        <span class="ml-2 text-sm text-gray-600 dark:text-gray-400">
          {props.member.role}
        </span>
      </Show>
      <Show when={stats(props.member)}>
        <p class="text-xs text-gray-600 dark:text-gray-400">
          {stats(props.member)}
        </p>
      </Show>
    </div>
  </li>
);

const MemberList = props => (
  <Show when={props.members.length}>
    <section class="mt-8" aria-labelledby={props.id}>
      <h2
        id={props.id}
        class="mb-3 text-xl font-semibold text-blue-700 dark:text-white"
      >
        {props.title}
      </h2>
      <ul class={`${card} divide-y divide-gray-200 !p-0 dark:divide-gray-700`}>
        <For each={props.members}>{member => <Member member={member} />}</For>
      </ul>
    </section>
  </Show>
);

const Squad = () => {
  const params = useParams();
  const query = createQuery(
    () => ["national-team", params.slug],
    () => fetchSquad(params.slug)
  );
  const squad = () => query.data;
  const players = () => squad().members.filter(m => PLAYING.includes(m.role));
  const staff = () => squad().members.filter(m => !PLAYING.includes(m.role));

  return (
    <Show
      when={!query.isError}
      fallback={
        <Show
          when={query.error?.status === 404}
          fallback={
            <p role="alert" class="text-red-700 dark:text-red-400">
              Couldn't load this squad. Try again later.
            </p>
          }
        >
          <Error404 />
        </Show>
      }
    >
      <Show when={query.isLoading}>
        <Loading label="Loading squad" class="mx-auto max-w-3xl">
          <Bar class="h-5 w-28" />
          <Bar class="mb-2 mt-2 h-10 w-72 max-w-full" />
          <Bar class="h-6 w-96 max-w-full" />
          <Bar class="mt-6 h-64 w-full !rounded-xl" />
        </Loading>
      </Show>
      <Show when={squad()}>
        <div class="mx-auto max-w-3xl">
          <A
            href="/national-teams"
            class={`inline-flex min-h-[44px] items-center rounded text-sm text-blue-700 hover:underline dark:text-blue-300 ${focusRing}`}
          >
            All squads
          </A>
          <h1 class="mb-1 text-4xl font-bold text-blue-700 dark:text-white">
            {squad().name}
          </h1>
          <p class="text-lg text-gray-600 dark:text-gray-400">
            {squad().event.name} · {eventLine(squad().event)}
          </p>
          <div class="mt-3 flex flex-wrap gap-2">
            <span class={chip}>{squad().division}</span>
            <span class={chip}>{squad().age}</span>
            <span class={chip}>{squad().surface}</span>
          </div>
          <div class="mt-4 flex flex-wrap items-center gap-4">
            <Show when={squad().placing}>
              <p class="text-lg font-semibold text-gray-900 dark:text-white">
                Finished {placingLabel(squad().placing)}
              </p>
            </Show>
            <Show when={squad().event.wfdf_url}>
              <a
                href={squad().event.wfdf_url}
                target="_blank"
                rel="noopener"
                class={secondaryButton}
              >
                Full results on WFDF ↗
              </a>
            </Show>
          </div>
          <MemberList id="players" title="Players" members={players()} />
          <MemberList id="staff" title="Staff" members={staff()} />
        </div>
      </Show>
    </Show>
  );
};

export default Squad;
