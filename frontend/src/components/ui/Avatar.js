import clsx from "clsx";
import { createEffect, createSignal, on, Show } from "solid-js";

import { avatarTones, initials } from "../../homeTones";

const Avatar = props => {
  const [broken, setBroken] = createSignal(false);
  createEffect(
    on(
      () => props.src,
      () => setBroken(false),
      { defer: true }
    )
  );
  const tone = () =>
    avatarTones[
      [...(props.name || "")].reduce((sum, c) => sum + c.charCodeAt(0), 0) %
        avatarTones.length
    ];
  return (
    <Show
      when={props.src && !broken()}
      fallback={
        <span
          class={clsx(
            "flex flex-none items-center justify-center font-bold",
            props.tone ?? tone(),
            props.class
          )}
        >
          {initials(props.name || "?")}
        </span>
      }
    >
      <img
        src={props.src}
        alt=""
        width={props.px}
        height={props.px}
        loading={props.lazy ? "lazy" : undefined}
        onError={() => setBroken(true)}
        class={clsx("flex-none object-cover", props.class)}
      />
    </Show>
  );
};

export default Avatar;
