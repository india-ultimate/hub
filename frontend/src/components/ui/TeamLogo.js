import clsx from "clsx";
import { createSignal, Show } from "solid-js";

import { avatarTones, initials } from "../../homeTones";

const TeamLogo = props => {
  const [broken, setBroken] = createSignal(false);
  const src = () => props.team?.image ?? props.team?.image_url;
  return (
    <Show
      when={src() && !broken()}
      fallback={
        <span
          aria-hidden="true"
          class={clsx(
            "inline-flex h-8 w-8 flex-none items-center justify-center rounded-full text-xs font-bold ring-2",
            avatarTones[(props.team?.id ?? 0) % avatarTones.length],
            props.ring ?? "ring-gray-200",
            props.class
          )}
        >
          {initials(props.team?.name ?? "")}
        </span>
      }
    >
      <img
        class={clsx(
          "inline-block h-8 w-8 flex-none rounded-full p-1 ring-2",
          props.ring ?? "ring-gray-200",
          props.class
        )}
        src={src()}
        alt="Bordered avatar"
        onError={() => setBroken(true)}
      />
    </Show>
  );
};

export default TeamLogo;
