import clsx from "clsx";
import { Match, Show, Switch } from "solid-js";

import { chip } from "../../ui";
import { parseLocalDate, todayIST } from "../../utils";

const StatusChip = props => {
  const started = () => todayIST() >= parseLocalDate(props.startDate);
  return (
    <Switch>
      <Match when={props.status === "COM"}>
        <span class={clsx(chip, "bg-gray-100 text-gray-600")}>Completed</span>
      </Match>
      <Match when={props.status === "LIV"}>
        <Show
          when={started()}
          fallback={
            <span
              class={clsx(chip, "bg-field-peacock-50 text-field-peacock-700")}
            >
              Upcoming
            </span>
          }
        >
          <span
            class={clsx(chip, "bg-field-marigold-50 text-field-marigold-700")}
          >
            <span
              aria-hidden="true"
              class="livedot h-2 w-2 rounded-full bg-field-marigold-500"
            />
            Live
          </span>
        </Show>
      </Match>
    </Switch>
  );
};

export default StatusChip;
