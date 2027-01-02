import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chevronRight } from "solid-heroicons/solid";
import { Show } from "solid-js";

import { PlayerLink } from "../../playerLinks";
import ReadyChip from "../eligibility/ReadyChip";
import EditRosteredPlayer from "./EditRosteredPlayer";
import PersonAvatar from "./PersonAvatar";
import RemoveFromRoster from "./RemoveFromRoster";
import CaptainBadge from "./role-badges/Captain";
import CoachBadge from "./role-badges/Coach";
import ManagerBadge from "./role-badges/Manager";
import SpiritCaptainBadge from "./role-badges/SpiritCaptain";

const isCaptain = registration => registration?.role === "CAP";

const isSpiritCaptain = registration => registration?.role === "SCAP";

const isCoach = registration =>
  registration?.role === "COACH" || registration?.role === "ACOACH";

const isManager = registration => registration?.role === "MNGR";

const Registration = props => (
  <div class={clsx("px-2", props.isTeamAdmin ? "py-3" : "py-2")}>
    <div class={clsx("flex w-full items-center justify-between gap-x-4")}>
      <PlayerLink
        slug={props.registration?.player?.slug}
        from={props.from}
        class="flex min-h-[52px] min-w-0 flex-1 touch-manipulation items-center gap-x-3 rounded-xl px-1 font-semibold text-gray-900 transition-colors hover:bg-gray-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:bg-gray-100"
      >
        <PersonAvatar
          id={props.registration?.player?.id}
          name={props.registration?.player?.full_name}
          src={props.registration?.player?.profile_pic_url}
          alt={props.registration?.player?.full_name}
        />

        <div class="flex min-w-0 flex-col gap-y-1">
          <span class="flex flex-wrap items-center gap-x-2 [overflow-wrap:anywhere]">
            {props.registration?.player?.full_name}
            <Show
              when={props.registration.player?.gender}
            >{` (${props.registration.player?.gender})`}</Show>
            <Show
              when={props.registration.player?.commentary_info?.jersey_number}
            >
              <span class="text-sm font-normal text-gray-600">
                {` #${props.registration.player?.commentary_info?.jersey_number}`}
              </span>
            </Show>
          </span>
          <div class="flex flex-wrap gap-1">
            <Show when={isCaptain(props.registration)}>
              <CaptainBadge />
            </Show>
            <Show when={isSpiritCaptain(props.registration)}>
              <SpiritCaptainBadge />
            </Show>
            <Show when={isManager(props.registration)}>
              <ManagerBadge />
            </Show>
            <Show when={isCoach(props.registration)}>
              <CoachBadge />
            </Show>
            <Show when={props.readiness}>
              <ReadyChip person={props.readiness} />
            </Show>
          </div>
        </div>
        <Show when={props.registration?.player?.slug}>
          <Icon
            path={chevronRight}
            class="ml-auto h-5 w-5 flex-none text-gray-400"
            aria-hidden="true"
          />
        </Show>
      </PlayerLink>
      <div class="flex gap-x-3 justify-self-end">
        <Show when={props.canRemovePlayer}>
          <RemoveFromRoster
            regId={props.registration.id}
            eventId={props.registration.event_id}
            teamId={props.registration.team?.id}
            playerName={props.registration.player?.full_name}
            removeMutation={props.removeMutation}
          />
        </Show>
        <Show when={props.canEditPlayer}>
          <EditRosteredPlayer
            registration={props.registration}
            eventId={props.registration.event_id}
            teamId={props.registration.team?.id}
            playerName={props.registration.player?.full_name}
            updateRegistrationMutation={props.updateMutation}
          />
        </Show>
      </div>
    </div>
  </div>
);

export default Registration;
