import { A, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { card, focusRing, secondaryButton } from "../../committees";
import {
  chip,
  eventLine,
  linkClass,
  placingClass,
  placingText,
  retryUnlessMissing
} from "../../nationalTeams";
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
    <Show when={props.jerseys}>
      <span class="w-7 text-right text-sm tabular-nums text-gray-600 dark:text-gray-400">
        {props.member.jersey ?? ""}
      </span>
    </Show>
    <div class="min-w-0 flex-1">
      <Show
        when={props.member.player}
        fallback={
          <span class="font-medium text-gray-900 dark:text-white">
            {props.member.name}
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
        <span class="ml-2 inline-block rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-800 dark:bg-gray-700 dark:text-gray-200">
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
        {props.title} ({props.members.length})
      </h2>
      <Show when={props.legend && props.members.some(m => m.player)}>
        <p class="mb-2 text-sm text-gray-600 dark:text-gray-400">
          Names in blue have a Hub profile.
        </p>
      </Show>
      <ul class={`${card} divide-y divide-gray-200 !p-0 dark:divide-gray-700`}>
        <For each={props.members}>
          {member => <Member member={member} jerseys={props.jerseys} />}
        </For>
      </ul>
    </section>
  </Show>
);

const Squad = () => {
  const params = useParams();
  const query = createQuery(
    () => ["national-team", params.slug],
    () => fetchSquad(params.slug),
    { retry: retryUnlessMissing }
  );
  const squad = () => query.data;
  const players = () => squad().members.filter(m => PLAYING.includes(m.role));
  const jerseys = () => squad().members.some(m => m.jersey != null);
  const staff = () => squad().members.filter(m => !PLAYING.includes(m.role));

  return (
    <Show
      when={!(query.isError && !query.data)}
      fallback={
        <Show
          when={query.error?.status === 404}
          fallback={
            <div>
              <p role="alert" class="mb-3 text-red-700 dark:text-red-400">
                Couldn't load this squad. Try again later.
              </p>
              <button
                type="button"
                class={secondaryButton}
                onClick={() => query.refetch()}
              >
                Try again
              </button>
            </div>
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
            class={`inline-flex min-h-[44px] items-center gap-1 rounded text-sm text-blue-700 hover:underline dark:text-blue-300 ${focusRing}`}
          >
            <span aria-hidden="true">←</span> All squads
          </A>
          <h1 class="mb-1 text-4xl font-bold text-blue-700 dark:text-white">
            {squad().name}
          </h1>
          <p class="text-lg text-gray-600 dark:text-gray-400">
            {squad().event.name} · {eventLine(squad().event)}
          </p>
          <div class="mt-3 flex flex-wrap items-center gap-2">
            <span class={chip}>{squad().division}</span>
            <span class={chip}>{squad().age}</span>
            <span class={chip}>{squad().surface}</span>
            <Show when={squad().placing}>
              <span
                class={`inline-flex items-center rounded-full px-3 py-1 text-sm font-semibold ${squad().placing <= 3 ? placingClass(squad().placing) : "bg-blue-100 text-blue-900 dark:bg-blue-900/40 dark:text-blue-200"}`}
              >
                {placingText(squad().placing)}
              </span>
            </Show>
          </div>
          <Show when={squad().event.wfdf_url}>
            <a
              href={squad().event.wfdf_url}
              target="_blank"
              rel="noopener"
              class={`${linkClass} mt-2`}
            >
              Full results on WFDF ↗
              <span class="sr-only"> (opens in a new tab)</span>
            </a>
          </Show>
          <MemberList
            id="players"
            title="Players"
            members={players()}
            jerseys={jerseys()}
            legend
          />
          <MemberList
            id="staff"
            title="Staff"
            members={staff()}
            jerseys={jerseys()}
          />
        </div>
      </Show>
    </Show>
  );
};

export default Squad;
