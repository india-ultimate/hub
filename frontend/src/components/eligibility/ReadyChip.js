import { Icon } from "solid-heroicons";
import { check } from "solid-heroicons/solid";
import { Show } from "solid-js";

import { missingLabels } from "../../eligibility";
import { chip, chipTone } from "../../ui";
import MissingChip from "./MissingChip";

const ReadyChip = props => (
  <Show
    when={!props.person.ready}
    fallback={
      <span class={`${chip} ${chipTone.green}`}>
        <Icon path={check} class="h-3.5 w-3.5 flex-none" aria-hidden="true" />
        Ready
      </span>
    }
  >
    <MissingChip label={missingLabels(props.person).join(" · ")} />
  </Show>
);

export default ReadyChip;
