import { Icon } from "solid-heroicons";
import { mapPin } from "solid-heroicons/solid";
import { Show } from "solid-js";

import Avatar from "../ui/Avatar";
import Dot from "../ui/Dot";
import Rankings from "./Rankings";

const chip =
  "inline-flex max-w-full items-center gap-1 break-words rounded-full bg-gray-100 px-2.5 py-1 text-xs font-bold text-gray-700";

const plural = (n, word) => (n === 1 ? word : `${word}s`);

const TeamHero = props => {
  const team = () => props.team;
  const logo = () => team().image || team().image_url;
  const place = () => [team().city, team().state].filter(Boolean).join(", ");
  const games = () => team().record?.played;
  const count = () => team().tournaments.length;
  return (
    <div class="relative overflow-hidden rounded-2xl border border-gray-200 bg-white p-5 pt-6 text-center md:flex md:items-center md:gap-8 md:p-6 md:pt-7 md:text-left">
      <div
        aria-hidden="true"
        class="absolute inset-x-0 top-0 h-1.5 bg-field-saffron-500"
      />
      <Avatar
        src={logo()}
        name={team().name}
        px="128"
        class="mx-auto h-24 w-24 rounded-full text-3xl ring-2 ring-gray-200 md:mx-0 md:h-32 md:w-32 md:text-4xl"
      />
      <div class="min-w-0 md:flex-1">
        <h1 class="mt-3 font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] md:mt-0 md:text-4xl">
          {team().name}
          <Dot tone="saffron" />
        </h1>
        <div class="mt-2 flex flex-wrap justify-center gap-2 md:justify-start">
          <Show when={team().category}>
            <span class={chip}>{team().category}</span>
          </Show>
          <Show when={place()}>
            <span class={chip}>
              <Icon class="h-3 w-3" path={mapPin} />
              {place()}
            </span>
          </Show>
        </div>
        <Rankings rankings={team().rankings} team={team()} />
        <Show when={count()}>
          <p class="mt-4 text-sm text-gray-600 md:mt-3">
            <b class="text-gray-900">{count()}</b>{" "}
            {plural(count(), "tournament")}
            <Show when={games()}>
              {" "}
              · <b class="text-gray-900">{games()}</b> {plural(games(), "game")}
            </Show>
          </p>
        </Show>
        <Show when={props.isAdmin}>
          <div class="mt-4 flex flex-wrap justify-center gap-2 md:justify-start">
            {props.actions}
          </div>
        </Show>
      </div>
    </div>
  );
};

export default TeamHero;
