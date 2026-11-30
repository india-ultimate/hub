import clsx from "clsx";
import { Show } from "solid-js";

import { phaseTone } from "../../elections";
import { chip } from "../../ui";

const PhaseChip = props => (
  <span class={clsx(chip, phaseTone[props.phase])}>
    <Show when={props.phase === "Active"}>
      <span
        aria-hidden="true"
        class="livedot h-2 w-2 rounded-full bg-field-green-500"
      />
    </Show>
    {props.phase}
  </span>
);

export default PhaseChip;
