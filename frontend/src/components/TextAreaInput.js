import clsx from "clsx";
import { createMemo, splitProps } from "solid-js";

import InputError from "./InputError";
import InputLabel from "./InputLabel";

/**
 * Textarea input field that users can type into. Various decorations can be
 * displayed in or around the field to communicate the entry requirements.
 */
const TextAreaInput = props => {
  // Split textarea element props
  const [, textAreaProps] = splitProps(props, [
    "class",
    "value",
    "label",
    "error",
    "padding"
  ]);

  // Create memoized value
  const getValue = createMemo(
    prevValue =>
      props.value === undefined
        ? ""
        : !Number.isNaN(props.value)
          ? props.value
          : prevValue,
    ""
  );

  return (
    <div class={clsx(!props.padding && "px-8 lg:px-10", props.class)}>
      <InputLabel
        name={props.name}
        label={props.label}
        required={props.required}
      />
      <textarea
        {...textAreaProps}
        class={clsx(
          "h-28 w-full rounded-xl border bg-white p-4 text-base text-gray-900 outline-none transition duration-150 ease-out placeholder:text-gray-500 md:h-36 md:text-lg",
          props.error
            ? "border-red-700 focus:border-red-700 focus:ring-4 focus:ring-red-700/20"
            : "border-gray-300 hover:border-gray-400 focus:border-field-indigo-500 focus:ring-4 focus:ring-field-indigo-500/20"
        )}
        id={props.name}
        value={getValue()}
        aria-invalid={!!props.error}
        aria-errormessage={`${props.name}-error`}
      />
      <InputError name={props.name} error={props.error} />
    </div>
  );
};

export default TextAreaInput;
