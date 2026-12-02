import { Icon } from "solid-heroicons";
import { exclamationCircle } from "solid-heroicons/solid";

import { missingTone } from "../../eligibility";
import { chip } from "../../ui";

const MissingChip = props => (
  <span class={`${chip} ${missingTone}`}>
    <Icon
      path={exclamationCircle}
      class="h-3.5 w-3.5 flex-none"
      aria-hidden="true"
    />
    <span class="sr-only">Missing: </span>
    {props.label}
  </span>
);

export default MissingChip;
