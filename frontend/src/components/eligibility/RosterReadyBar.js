import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { check, exclamationCircle } from "solid-heroicons/solid";
import { Show } from "solid-js";

// Above a team's roster for its admins, directors and staff: how many can
// play, and a switch to show only those who can't yet.
const RosterReadyBar = props => {
  const gaps = () => props.team.total - props.team.ready;
  const allReady = () => gaps() === 0;
  return (
    <button
      type="button"
      disabled={allReady()}
      aria-pressed={allReady() ? undefined : props.showingGaps}
      onClick={() => props.onToggle()}
      class={clsx(
        "mb-4 flex min-h-[44px] w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-sm focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30",
        allReady()
          ? "bg-field-green-50 text-field-green-700 dark:bg-field-green-700/30 dark:text-green-200"
          : "bg-field-saffron-50 text-gray-900 dark:bg-field-saffron-700/25 dark:text-white"
      )}
    >
      <Icon
        path={allReady() ? check : exclamationCircle}
        class={clsx(
          "h-5 w-5 flex-none",
          !allReady() && "text-field-saffron-700 dark:text-orange-300"
        )}
        aria-hidden="true"
      />
      <span class="flex-1">
        <b>
          {props.team.ready} of {props.team.total} ready to play
        </b>
        <Show when={!allReady()}>
          <span class="block text-xs text-gray-700 dark:text-gray-300">
            {props.showingGaps
              ? `Showing the ${gaps()} who need something · show everyone`
              : `${gaps()} need something · show only them`}
          </span>
        </Show>
      </span>
    </button>
  );
};

export default RosterReadyBar;
