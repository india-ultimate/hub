import clsx from "clsx";
import { splitProps } from "solid-js";

import InputError from "./InputError";

/**
 * Checkbox that allows users to select an option. The label next to the
 * checkbox describes the selection option.
 */
const Checkbox = props => {
  const [, inputProps] = splitProps(props, [
    "class",
    "value",
    "checked",
    "label",
    "error",
    "padding"
  ]);
  return (
    <div class={clsx(!props.padding && "px-8 lg:px-10", props.class)}>
      <label class="flex min-h-[44px] select-none items-center space-x-3 text-base font-medium text-gray-900 md:text-lg">
        <input
          {...inputProps}
          class="h-5 w-5 cursor-pointer rounded border-gray-300 text-field-indigo-500 focus:ring-2 focus:ring-field-indigo-500 focus:ring-offset-2"
          type="checkbox"
          id={props.name}
          value={props.value || false}
          checked={props.checked}
          aria-invalid={!!props.error}
          aria-errormessage={`${props.name}-error`}
        />
        <span>{props.label}</span>{" "}
        {props.required && <span class="ml-1 text-red-700">*</span>}
      </label>
      <InputError name={props.name} error={props.error} />
    </div>
  );
};

export default Checkbox;
