import clsx from "clsx";
import { createMemo, Show, splitProps } from "solid-js";

import InputError from "./InputError";
import InputLabel from "./InputLabel";

/**
 * File input field that users can click or drag files into. Various
 * decorations can be displayed in or around the field to communicate the entry
 * requirements.
 */
const FileInput = props => {
  // Split input element props
  const [, inputProps] = splitProps(props, [
    "class",
    "value",
    "label",
    "error",
    "subLabel"
  ]);

  // Create file list
  const getFiles = createMemo(() =>
    props.value
      ? Array.isArray(props.value)
        ? props.value
        : [props.value]
      : []
  );

  return (
    <div class={clsx("px-8 lg:px-10", props.class)}>
      <InputLabel
        name={props.name}
        label={props.label}
        subLabel={props.subLabel}
        required={props.required}
      />
      <label
        class={clsx(
          "relative flex min-h-[96px] w-full items-center justify-center rounded-xl border-2 border-dashed border-gray-300 bg-white p-6 text-center text-base transition duration-150 ease-out focus-within:border-field-indigo-500 focus-within:ring-4 focus-within:ring-field-indigo-500/20 hover:border-gray-400 md:min-h-[112px] md:text-lg",
          getFiles().length ? "text-gray-900" : "text-gray-600"
        )}
      >
        <Show
          when={getFiles().length}
          fallback={<>Click or drag and drop file{props.multiple && "s"}</>}
        >
          Selected file{props.multiple && "s"}:{" "}
          {getFiles()
            .map(({ name }) => name)
            .join(", ")}
        </Show>
        <input
          {...inputProps}
          class="absolute h-full w-full cursor-pointer opacity-0"
          type="file"
          accept={props.accept}
          id={props.name}
          aria-invalid={!!props.error}
          aria-errormessage={`${props.name}-error`}
        />
      </label>
      <InputError name={props.name} error={props.error} />
    </div>
  );
};

export default FileInput;
