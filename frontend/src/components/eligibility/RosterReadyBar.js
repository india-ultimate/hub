import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { check, exclamationCircle, funnel } from "solid-heroicons/solid";
import { Show } from "solid-js";

const pill =
  "inline-flex flex-none items-center gap-1 rounded-full px-2.5 py-1 text-xs font-semibold";

// Above a team's roster for its admins, directors and staff: how many can
// play, and a switch to show only those who can't yet.
const RosterReadyBar = props => {
  const gaps = () => props.team.total - props.team.ready;
  return (
    <Show
      when={gaps() > 0}
      fallback={
        <p
          role="status"
          class="mb-4 flex min-h-[44px] items-center gap-2 rounded-xl bg-field-green-50 px-3 py-2 text-sm font-bold text-field-green-700 dark:bg-field-green-700/30 dark:text-green-200"
        >
          <Icon path={check} class="h-5 w-5 flex-none" aria-hidden="true" />
          {props.team.ready} of {props.team.total} ready to play
        </p>
      }
    >
      <button
        type="button"
        onClick={() => props.onToggle()}
        class="mb-4 flex min-h-[44px] w-full items-center gap-2 rounded-xl bg-field-saffron-50 px-3 py-2 text-left text-sm text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 dark:bg-field-saffron-700/25 dark:text-white"
      >
        <Icon
          path={exclamationCircle}
          class="h-5 w-5 flex-none text-field-saffron-700 dark:text-orange-300"
          aria-hidden="true"
        />
        <span class="min-w-0 flex-1">
          <b>
            {props.team.ready} of {props.team.total} ready to play
          </b>
          <span class="block text-xs text-gray-700 dark:text-gray-300">
            {gaps()} {gaps() === 1 ? "needs" : "need"} something
          </span>
        </span>
        <span
          class={clsx(
            pill,
            props.showingGaps
              ? "bg-field-indigo-500 text-white"
              : "bg-white text-field-indigo-700 dark:bg-gray-800 dark:text-white"
          )}
        >
          <Icon path={funnel} class="h-3.5 w-3.5" aria-hidden="true" />
          {props.showingGaps ? "Show everyone" : "Show only them"}
        </span>
      </button>
    </Show>
  );
};

export default RosterReadyBar;
