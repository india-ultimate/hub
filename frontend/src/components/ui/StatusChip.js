import clsx from "clsx";
import { Match, Show, Switch } from "solid-js";

import { chip, chipTone } from "../../ui";
import { parseLocalDate, todayIST } from "../../utils";

const StatusChip = props => {
  const started = () => todayIST() >= parseLocalDate(props.startDate);
  return (
    <Switch>
      <Match when={props.status === "COM"}>
        <span class={clsx(chip, chipTone.done)}>Completed</span>
      </Match>
      <Match when={props.status === "LIV"}>
        <Show
          when={started()}
          fallback={<span class={clsx(chip, chipTone.upcoming)}>Upcoming</span>}
        >
          <span class={clsx(chip, chipTone.live)}>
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
