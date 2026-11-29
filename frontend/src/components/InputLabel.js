import clsx from "clsx";
import { Show } from "solid-js";

/**
 * Input label for a form field.
 */
const InputLabel = props => {
  return (
    <Show when={props.label}>
      <label
        class={clsx(
          "inline-block text-sm font-semibold text-gray-900",
          !props.margin && "mb-2"
        )}
        for={props.name}
      >
        <span>
          {props.label}{" "}
          {props.required && <span class="ml-1 text-red-700">*</span>}
        </span>
        <Show when={props.subLabel}>
          <span
            class={clsx(
              "mt-1 block text-sm font-normal text-gray-600",
              !props.margin && "mb-2"
            )}
          >
            {props.subLabel}
          </span>
        </Show>
      </label>
    </Show>
  );
};

export default InputLabel;
