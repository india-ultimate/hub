import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowTrendingUp, chevronRight } from "solid-heroicons/solid";
import { Show } from "solid-js";

const ViewStatsButton = props => {
  return (
    // A span: it always sits inside the link to the live stats, which takes the focus.
    <span
      class={clsx(
        "group relative inline-flex items-center justify-center overflow-hidden rounded-full p-0.5 text-xs font-medium",
        "text-gray-900 dark:text-white",
        "transition-all duration-75 ease-in hover:scale-105"
      )}
    >
      <span
        class={clsx(
          "relative inline-flex items-center rounded-full px-2 py-1.5 transition-all duration-75 ease-in group-hover:shadow-lg dark:bg-gray-700",
          props.bgColor
        )}
      >
        <Show
          when={props.match?.status !== "COM"}
          fallback={
            <>
              <span
                class={clsx(
                  "me-2 rounded-full px-2.5 py-0.5 text-white",
                  props.badgeColor
                )}
              >
                <Icon path={arrowTrendingUp} class="w-4" />
              </span>
              Timeline
              <Icon path={chevronRight} class="ml-1.5 w-4" />
            </>
          }
        >
          <span
            class={clsx(
              "me-2 inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-white",
              props.badgeColor
            )}
          >
            <span
              aria-hidden="true"
              class="livedot h-2 w-2 rounded-full bg-field-marigold-500"
            />
            Live
          </span>
          {props.match?.stats[`score_team_${props.currTeamNo}`] +
            " - " +
            props.match?.stats[`score_team_${props.oppTeamNo}`]}
          <Icon path={chevronRight} class="ml-1.5 w-4" />
        </Show>
      </span>
    </span>
  );
};

export default ViewStatsButton;
