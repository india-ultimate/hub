import { Show } from "solid-js";

import { HandsScene } from "../home/disc";

const VoteSuccess = props => (
  <div class="flex items-center gap-4 rounded-xl bg-field-green-50 p-4 text-field-green-700">
    <div role="alert" class="min-w-0 flex-1 font-semibold">
      {props.text}
    </div>
    <Show when={props.celebrate}>
      <div class="aspect-[152/118] w-28 shrink-0 md:w-36">
        <HandsScene />
      </div>
    </Show>
  </div>
);

export default VoteSuccess;
