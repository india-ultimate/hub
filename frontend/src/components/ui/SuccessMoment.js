import { Show } from "solid-js";

import { HandsScene } from "../home/disc";

const SuccessMoment = props => (
  <div class="flex flex-col-reverse items-start gap-3 rounded-xl bg-field-green-50 p-4 text-field-green-700 sm:flex-row sm:items-center sm:gap-4">
    <div role="alert" class="min-w-0 flex-1 font-semibold">
      {props.text}
    </div>
    <Show when={props.celebrate}>
      <div class="aspect-[152/118] w-28 shrink-0 md:w-36">
        <HandsScene plays={props.plays ?? 2} />
      </div>
    </Show>
  </div>
);

export default SuccessMoment;
