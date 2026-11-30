import { Show } from "solid-js";

import { RestDisc } from "../home/disc";

const NotFound = props => (
  <div class="mx-auto flex max-w-md flex-col items-center py-10 text-center">
    <div class="rSlow w-[200px] md:w-[280px]">
      <RestDisc viewBox="69 14 62 70" />
    </div>
    <Show when={props.eyebrow}>
      <p class="mt-4 text-sm font-bold uppercase tracking-wider text-field-saffron-700">
        {props.eyebrow}
      </p>
    </Show>
    <h1
      class={`mt-1 font-display font-extrabold text-gray-900 ${props.eyebrow ? "text-3xl md:text-4xl" : "text-2xl md:text-3xl"}`}
    >
      {props.title}
    </h1>
    <Show when={props.body}>
      <p class="mt-2 text-gray-600">{props.body}</p>
    </Show>
    <Show when={props.action}>
      <div class="mt-6">{props.action}</div>
    </Show>
  </div>
);

export default NotFound;
