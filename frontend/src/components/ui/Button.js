import { A } from "@solidjs/router";
import clsx from "clsx";
import { splitProps } from "solid-js";
import { Dynamic } from "solid-js/web";

const VARIANTS = {
  primary:
    "bg-field-indigo-500 text-white [&:not(:disabled):not([aria-disabled])]:hover:bg-field-indigo-700",
  secondary:
    "bg-field-marigold-500 text-field-indigo-500 [&:not(:disabled):not([aria-disabled])]:hover:bg-field-marigold-500/90",
  ghost:
    "border border-gray-200 bg-white text-gray-900 [&:not(:disabled):not([aria-disabled])]:hover:bg-gray-50",
  danger:
    "bg-red-700 text-white [&:not(:disabled):not([aria-disabled])]:hover:bg-red-800"
};

const SIZES = {
  md: "min-h-[44px] px-5 text-base",
  sm: "min-h-[44px] px-4 text-sm md:min-h-[36px]"
};

const Button = props => {
  const [own, rest] = splitProps(props, ["variant", "size", "as", "class"]);
  const component = () =>
    props.href && own.as !== "a" ? A : (own.as ?? "button");
  const blocked = () => props.href && props.disabled;
  return (
    <Dynamic
      component={component()}
      type={component() === "button" ? "button" : undefined}
      {...rest}
      aria-disabled={blocked() ? "true" : rest["aria-disabled"]}
      tabIndex={blocked() ? -1 : rest.tabIndex}
      onClick={e => {
        if (blocked()) return e.preventDefault();
        rest.onClick?.(e);
      }}
      class={clsx(
        "inline-flex items-center justify-center gap-2 rounded-xl font-bold transition duration-150 ease-out hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 motion-safe:hover:-translate-y-0.5 motion-safe:active:scale-[.98]",
        "disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-y-0 disabled:hover:shadow-none disabled:active:scale-100 aria-disabled:cursor-not-allowed aria-disabled:opacity-50 aria-disabled:hover:translate-y-0 aria-disabled:hover:shadow-none aria-disabled:active:scale-100",
        VARIANTS[own.variant ?? "primary"],
        SIZES[own.size ?? "md"],
        own.class
      )}
    />
  );
};

export default Button;
