import clsx from "clsx";
import { createMemo, For, splitProps } from "solid-js";

import InputError from "./InputError";
import InputLabel from "./InputLabel";

/**
 * Select field that allows users to select predefined values. Various
 * decorations can be displayed in or around the field to communicate the
 * entry requirements.
 */

const Select = props => {
  // Split select element props
  const [, selectProps] = splitProps(props, [
    "class",
    "value",
    "options",
    "label",
    "error",
    "padding"
  ]);

  // Create values list
  const getValues = createMemo(() =>
    Array.isArray(props.value)
      ? props.value
      : typeof props.value === "string"
        ? [props.value]
        : []
  );

  return (
    <div class={clsx(!props.padding && "px-8 lg:px-10", props.class)}>
      <InputLabel
        name={props.name}
        label={props.label}
        required={props.required}
      />
      <div class="relative flex items-center">
        <select
          {...selectProps}
          class={clsx(
            "w-full appearance-none rounded-xl border bg-white px-4 text-base text-gray-900 outline-none transition duration-150 ease-out md:text-lg",
            props.error
              ? "border-red-700 focus:border-red-700 focus:ring-4 focus:ring-red-700/20"
              : "border-gray-300 hover:border-gray-400 focus:border-field-indigo-500 focus:ring-4 focus:ring-field-indigo-500/20",
            props.multiple ? "py-4" : "h-12 md:h-14",
            props.placeholder && !props.value?.length && "text-gray-500"
          )}
          id={props.name}
          aria-invalid={!!props.error}
          aria-errormessage={`${props.name}-error`}
        >
          <option value="" hidden selected disabled>
            {props.placeholder}
          </option>
          <For each={props.options}>
            {({ label, value }) => (
              <option value={value} selected={getValues().includes(value)}>
                {label}
              </option>
            )}
          </For>
        </select>
      </div>
      <InputError name={props.name} error={props.error} />
    </div>
  );
};

export default Select;
