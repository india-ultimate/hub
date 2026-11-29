import clsx from "clsx";
import { Show } from "solid-js";

import { avatarTones, initials } from "../../homeTones";

const PersonAvatar = props => (
  <Show
    when={props.src}
    fallback={
      <span
        aria-hidden="true"
        class={clsx(
          "inline-flex h-10 w-10 flex-none items-center justify-center rounded-full text-sm font-bold",
          avatarTones[(props.id ?? 0) % avatarTones.length]
        )}
      >
        {initials(props.name ?? "") || "?"}
      </span>
    }
  >
    <img
      src={props.src}
      alt={props.alt ?? ""}
      width="40"
      height="40"
      class="inline-block h-10 w-10 flex-none rounded-full object-cover"
    />
  </Show>
);

export default PersonAvatar;
