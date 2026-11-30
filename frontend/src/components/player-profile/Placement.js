import { Icon } from "solid-heroicons";
import { trophy } from "solid-heroicons/solid";
import { Show } from "solid-js";

import { ordinal } from "../../dates";
import { podium } from "../../ui";

const Placement = props => (
  <Show
    when={props.t.status === "LIV"}
    fallback={
      <Show when={props.t.placement}>
        <Show
          when={podium[props.t.placement]}
          fallback={
            <span class="h-fit rounded-full bg-gray-100 px-2.5 py-1 text-xs font-bold text-gray-700">
              {ordinal(props.t.placement)}
            </span>
          }
        >
          <span
            class={`inline-flex h-fit items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold ${podium[props.t.placement]}`}
          >
            <Icon class="h-3.5 w-3.5" path={trophy} />
            {ordinal(props.t.placement)}
          </span>
        </Show>
      </Show>
    }
  >
    <span class="inline-flex h-fit items-center gap-1.5 rounded-full bg-field-marigold-50 px-2.5 py-1 text-xs font-bold text-field-marigold-700">
      <span
        aria-hidden="true"
        class="livedot h-2 w-2 rounded-full bg-field-marigold-500"
      />
      Live
    </span>
  </Show>
);

export default Placement;
