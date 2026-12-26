import { Show } from "solid-js";

import { fieldLabel } from "../../ui";

// A visible label, the control, its help, and its error under it.
const FormField = props => (
  <div class="min-w-0">
    <label for={props.id} class={fieldLabel}>
      {props.label}
      <Show when={props.optional}>
        <span class="font-normal text-gray-600"> (optional)</span>
      </Show>
    </label>
    {props.children}
    <Show when={props.help}>
      <p id={`${props.id}-help`} class="mt-1 text-xs text-gray-600">
        {props.help}
      </p>
    </Show>
    <Show when={props.error}>
      <p
        id={`${props.id}-error`}
        class="mt-1 text-sm font-semibold text-red-700"
      >
        {props.error}
      </p>
    </Show>
  </div>
);

export default FormField;
