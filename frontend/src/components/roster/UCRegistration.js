import { Show } from "solid-js";

import PersonAvatar from "./PersonAvatar";
import CaptainBadge from "./role-badges/Captain";
import SpiritCaptainBadge from "./role-badges/SpiritCaptain";

const isCaptain = registration => {
  return (
    registration?.roles?.includes("captain") ||
    registration?.roles?.includes("Captain")
  );
};

const isSpiritCaptain = registration => {
  return (
    registration?.roles?.includes("spirit captain") ||
    registration?.roles?.includes("Spirit Captain")
  );
};

const UCRegistration = props => (
  <div class="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-2 py-3">
    <PersonAvatar
      id={props.registration.person.id}
      name={`${props.registration.person.first_name} ${props.registration.person.last_name}`}
      src={props.registration.person.image_url}
    />
    <div class="min-w-0 font-semibold text-gray-900 [overflow-wrap:anywhere]">
      <div>
        {props.registration.person.first_name +
          " " +
          props.registration.person.last_name}
        <Show
          when={props.registration.person?.player?.gender}
        >{` (${props.registration.person?.player?.gender})`}</Show>
      </div>
    </div>
    <Show when={isCaptain(props.registration)}>
      <CaptainBadge />
    </Show>
    <Show when={isSpiritCaptain(props.registration)}>
      <SpiritCaptainBadge />
    </Show>
  </div>
);

export default UCRegistration;
