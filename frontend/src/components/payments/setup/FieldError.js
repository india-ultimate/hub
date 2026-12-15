import { Show } from "solid-js";

const FieldError = props => (
  <Show when={props.message}>
    <p
      id={props.id}
      role="alert"
      class="mt-1.5 text-sm font-semibold text-red-700"
    >
      ⚠ {props.message}
    </p>
  </Show>
);

export default FieldError;
