import { A, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { arrowLeft } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import {
  eventLine,
  placingClass,
  placingText,
  retryUnlessMissing
} from "../../nationalTeams";
import { fetchSquad } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { chip } from "../../ui";
import Error404 from "../Error404";
import Avatar from "../ui/Avatar";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";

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
  <li class="flex min-h-[56px] items-center gap-3 px-4 py-2">
    <Show when={props.jerseys}>
      <span class="w-7 text-right font-display text-sm font-bold tabular-nums text-gray-600">
        {props.member.jersey ?? ""}
      </span>
    </Show>
    <Avatar
      name={props.member.name}
      class="h-10 w-10 rounded-full text-sm"
      px="40"
      lazy
    />
    <div class="min-w-0 flex-1">
      <Show
        when={props.member.player}
        fallback={
          <span class="font-semibold text-gray-900 [overflow-wrap:anywhere]">
            {props.member.name}
          </span>
        }
      >
        <A
          href={`/player/${props.member.player.slug}`}
          class="inline-flex min-h-[44px] items-center rounded font-semibold text-field-indigo-500 [overflow-wrap:anywhere] hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
        >
          {props.member.name}
        </A>
      </Show>
      <Show when={props.member.role !== "Player"}>
        <span class="ml-2 inline-block rounded-full bg-gray-100 px-2 py-0.5 text-xs font-bold text-gray-700">
          {props.member.role}
        </span>
      </Show>
      <Show when={stats(props.member)}>
        <p class="text-xs text-gray-600">{stats(props.member)}</p>
      </Show>
    </div>
  </li>
);

const MemberList = props => (
  <Show when={props.members.length}>
    <section class="mt-8" aria-labelledby={props.id}>
      <h2
        id={props.id}
        class="mb-3 font-display text-xl font-extrabold text-gray-900"
      >
        {props.title} ({props.members.length})
        <Dot tone="saffron" />
      </h2>
      <Show when={props.legend && props.members.some(m => m.player)}>
        <p class="mb-2 text-sm text-gray-600">
          Names in blue have a Hub profile.
        </p>
      </Show>
      <Card as="ul" class="divide-y divide-gray-100 !p-1">
        <For each={props.members}>
          {member => <Member member={member} jerseys={props.jerseys} />}
        </For>
      </Card>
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
            <LoadError
              illustrated
              role="alert"
              message="Couldn't load this squad. Try again later."
              onRetry={() => query.refetch()}
            />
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
            class="mb-4 inline-flex min-h-[44px] items-center gap-2 rounded-full bg-field-indigo-50 px-3 py-1.5 text-sm font-bold text-field-indigo-700 transition duration-150 ease-out hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:scale-[.98]"
          >
            <Icon class="h-4 w-4 flex-none" path={arrowLeft} />
            All squads
          </A>
          <Card class="relative overflow-hidden !pt-6">
            <div
              aria-hidden="true"
              class="absolute inset-x-0 top-0 h-1.5 bg-field-indigo-500"
            />
            <h1 class="font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
              {squad().name}
              <Dot tone="indigo" />
            </h1>
            <p class="mt-1 text-gray-600">
              {squad().event.name} · {eventLine(squad().event)}
            </p>
            <div class="mt-3 flex flex-wrap items-center gap-2">
              <span class={`${chip} bg-gray-100 text-gray-700`}>
                {squad().division}
              </span>
              <span class={`${chip} bg-gray-100 text-gray-700`}>
                {squad().age}
              </span>
              <span class={`${chip} bg-gray-100 text-gray-700`}>
                {squad().surface}
              </span>
              <Show when={squad().placing}>
                <span class={`${chip} ${placingClass(squad().placing)}`}>
                  {placingText(squad().placing)}
                </span>
              </Show>
            </div>
            <Show when={squad().event.wfdf_url}>
              <Button
                as="a"
                variant="ghost"
                size="sm"
                href={squad().event.wfdf_url}
                target="_blank"
                rel="noopener"
                class="mt-4"
              >
                Full results on WFDF ↗
                <span class="sr-only"> (opens in a new tab)</span>
              </Button>
            </Show>
          </Card>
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
