import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowUpTray, checkCircle } from "solid-heroicons/outline";
import { createMemo, Show, splitProps } from "solid-js";

import { fileSize } from "../uploads";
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
    "currentLabel",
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
          "relative flex min-h-[96px] w-full flex-col items-center justify-center gap-1 rounded-xl border-2 p-6 text-center text-base transition duration-150 ease-out has-[input:focus-visible]:ring-2 has-[input:focus-visible]:ring-field-indigo-500 has-[input:focus-visible]:ring-offset-2 md:min-h-[112px]",
          getFiles().length
            ? "border-field-indigo-500 bg-field-indigo-50 text-gray-900"
            : "border-dashed border-gray-300 bg-white text-gray-900 hover:border-gray-400"
        )}
      >
        <Icon
          path={getFiles().length ? checkCircle : arrowUpTray}
          class="h-7 w-7 text-field-indigo-500"
          aria-hidden="true"
        />
        <Show
          when={getFiles().length}
          fallback={
            <span>
              <span class="font-semibold text-field-indigo-500">
                Choose a file{props.multiple && "s"}
              </span>{" "}
              or drag {props.multiple ? "them" : "it"} here
            </span>
          }
        >
          <span class="break-all font-semibold">
            {getFiles()
              .map(file =>
                typeof file === "string"
                  ? (props.currentLabel ?? "Current file")
                  : file.size >= 0
                    ? `${file.name} · ${fileSize(file.size)}`
                    : file.name
              )
              .join(", ")}
          </span>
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
