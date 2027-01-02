import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { star as outline } from "solid-heroicons/outline";
import { star as solid } from "solid-heroicons/solid";
import { createUniqueId, Show } from "solid-js";

import {
  CAP_REASON,
  followedStars,
  starredAtCap,
  toggleStar
} from "../../following";

const StarButton = props => {
  const reasonId = createUniqueId();
  const on = () =>
    followedStars(props.slug, props.teamIds).includes(props.team.id);
  const blocked = () => !on() && starredAtCap(props.slug, props.teamIds);
  return (
    <>
      <button
        type="button"
        aria-pressed={on()}
        aria-label={`Follow ${props.team.name}`}
        aria-disabled={blocked() ? "true" : undefined}
        aria-describedby={blocked() ? reasonId : undefined}
        title={
          blocked()
            ? CAP_REASON
            : on()
              ? `Unfollow ${props.team.name}`
              : undefined
        }
        onClick={() => !blocked() && toggleStar(props.slug, props.team.id)}
        class={clsx(
          "inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-field-marigold-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2",
          blocked()
            ? "cursor-not-allowed opacity-[0.45]"
            : "hover:bg-field-marigold-50",
          props.class
        )}
      >
        <Icon
          path={on() ? solid : outline}
          class="h-6 w-6"
          aria-hidden="true"
        />
      </button>
      <Show when={blocked()}>
        <span id={reasonId} class="sr-only">
          {CAP_REASON}
        </span>
      </Show>
    </>
  );
};

export default StarButton;
