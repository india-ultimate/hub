import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { chevronRight, mapPin } from "solid-heroicons/solid";
import { Show } from "solid-js";

import Avatar from "../ui/Avatar";
import Dot from "../ui/Dot";

const chip =
  "inline-flex max-w-full items-center gap-1 break-words rounded-full bg-gray-100 px-2.5 py-1 text-xs font-bold text-gray-700";

const FLAG =
  "bg-[linear-gradient(#F7941D_33%,#fff_33%_66%,#0A8A4E_66%)] ring-1 ring-gray-300";

const TeamCard = props => (
  <A
    href={`/team/${props.team.slug}`}
    data-season-card
    class="mx-auto mt-4 flex min-h-[44px] w-full max-w-[260px] touch-manipulation items-center gap-3 rounded-xl border border-gray-200 bg-white px-3 py-2 text-left transition duration-150 ease-out hover:border-field-indigo-500 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:scale-[.98] md:mx-0 md:mt-0 md:w-auto md:max-w-sm md:px-4 md:py-3"
  >
    <Avatar
      src={props.team.image || props.team.image_url}
      name={props.team.name}
      px="40"
      class="h-9 w-9 rounded-full text-xs md:h-10 md:w-10"
    />
    <span class="min-w-0 flex-1">
      <span class="block text-xs text-gray-600">{props.season} team</span>
      <span class="block break-words font-semibold text-gray-900">
        {props.team.name}
      </span>
    </span>
    <Icon class="h-5 w-5 text-gray-400" path={chevronRight} />
  </A>
);

const stateHref = represented =>
  `/tournament/${represented.tournament_slug}/team/${represented.team.slug}`;

const Ribbon = props => (
  <A
    href={props.href}
    data-ribbon
    class={`relative mt-2 inline-flex touch-manipulation items-start gap-2 rounded-3xl px-3 py-2 text-left text-sm font-bold leading-5 transition duration-150 ease-out before:absolute before:-inset-y-1 before:inset-x-0 before:content-[''] hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:scale-[.98] ${props.tone}`}
  >
    <span
      aria-hidden="true"
      class={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${props.dot}`}
    />
    <span>
      {props.children}
      <span class="sr-only"> {props.hint}</span>
    </span>
    <Icon
      class="-mr-1 mt-0.5 h-4 w-4 shrink-0"
      path={chevronRight}
      aria-hidden="true"
    />
  </A>
);

const INDIA = "bg-field-indigo-50 text-field-indigo-700";
const STATE = "bg-field-peacock-50 text-field-peacock-700";

const Hero = props => {
  const teams = () => new Set(props.profile.tournaments.map(t => t.team.id));
  const count = (n, word) => `${n === 1 ? word : word + "s"}`;
  return (
    <div class="relative overflow-hidden rounded-2xl border border-gray-200 bg-white p-5 pt-6 text-center md:flex md:items-center md:gap-8 md:p-6 md:pt-7 md:text-left">
      <div
        aria-hidden="true"
        class="absolute inset-x-0 top-0 h-1.5 bg-field-indigo-500"
      />
      <Avatar
        src={props.profile.profile_pic_url}
        name={props.profile.full_name}
        px="128"
        class="mx-auto h-24 w-24 rounded-full text-3xl ring-2 ring-gray-200 md:mx-0 md:h-32 md:w-32 md:text-4xl"
      />
      <div class="md:flex-1">
        <h1 class="mt-3 font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] md:mt-0 md:text-4xl">
          {props.profile.full_name}
          <Dot tone="indigo" />
        </h1>
        <Show
          when={props.profile.represented_india}
          fallback={
            <Show when={props.profile.represented}>
              <Ribbon
                href={stateHref(props.profile.represented)}
                hint="team roster"
                tone={STATE}
                dot="bg-field-peacock-500"
              >
                Represented {props.profile.represented.state}{" "}
                <span class="whitespace-nowrap">
                  · {props.profile.represented.year}
                </span>
              </Ribbon>
            </Show>
          }
        >
          <Ribbon
            href={`/national-teams/${props.profile.represented_india.squad_slug}`}
            hint="squad"
            tone={INDIA}
            dot={FLAG}
          >
            Represented India · {props.profile.represented_india.label}
          </Ribbon>
          <Show when={props.profile.represented}>
            <A
              href={stateHref(props.profile.represented)}
              data-also-state
              class="mx-auto flex min-h-[44px] w-fit max-w-full touch-manipulation items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 md:mx-0"
            >
              <span class="max-w-full break-words rounded-full bg-field-peacock-50 px-2.5 py-1 text-xs font-bold text-field-peacock-700">
                also {props.profile.represented.state} ·{" "}
                {props.profile.represented.year}
              </span>
            </A>
          </Show>
        </Show>
        <div class="mt-2 flex flex-wrap justify-center gap-2 md:justify-start">
          <span class={chip}>
            {props.profile.match_up === "F"
              ? "Female matching"
              : "Male matching"}
          </span>
          <Show
            when={
              props.profile.state &&
              props.profile.state !== props.profile.represented?.state
            }
          >
            <span class={chip} data-state-chip>
              <Icon class="h-3 w-3" path={mapPin} />
              {props.profile.state}
            </span>
          </Show>
          <Show when={props.profile.jersey_number != null}>
            <span class={chip}>#{props.profile.jersey_number}</span>
          </Show>
        </div>
        <Show when={props.profile.tournaments.length}>
          <p class="mt-4 text-sm text-gray-600 md:mt-3">
            <b class="text-gray-900">{props.profile.tournaments.length}</b>{" "}
            {count(props.profile.tournaments.length, "tournament")} ·{" "}
            <b class="text-gray-900">{teams().size}</b>{" "}
            {count(teams().size, "team")}
          </p>
        </Show>
      </div>
      <Show when={props.profile.season_team}>
        <TeamCard
          team={props.profile.season_team.team}
          season={props.profile.season_team.season}
        />
      </Show>
    </div>
  );
};

export default Hero;
