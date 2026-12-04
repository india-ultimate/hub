import { Show } from "solid-js";
import { Dynamic } from "solid-js/web";

import { RestDisc } from "../home/disc";

const EmptyState = props => (
  <div class="mx-auto flex max-w-sm flex-col items-center py-8 text-center">
    <div class={props.art ? "w-[220px] max-w-[80%]" : "w-36"}>
      {props.art ?? <RestDisc viewBox="50 0 100 90" />}
    </div>
    <Dynamic
      component={props.heading ? "h1" : "p"}
      class="mt-2 font-display text-lg font-bold text-gray-900"
    >
      {props.title}
    </Dynamic>
    <Show when={props.body}>
      <p class="mt-1 text-sm text-gray-600">{props.body}</p>
    </Show>
    <Show when={props.action}>
      <div class="mt-4">{props.action}</div>
    </Show>
  </div>
);

export default EmptyState;
