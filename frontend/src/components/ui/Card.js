import clsx from "clsx";
import { splitProps } from "solid-js";
import { Dynamic } from "solid-js/web";

const Card = props => {
  const [own, rest] = splitProps(props, [
    "interactive",
    "as",
    "class",
    "children"
  ]);
  return (
    <Dynamic
      component={own.as ?? "div"}
      {...rest}
      class={clsx(
        "rounded-2xl border border-gray-200 bg-white p-4 md:p-5",
        own.interactive &&
          "transition duration-150 ease-out hover:shadow-lg motion-safe:hover:-translate-y-0.5",
        own.class
      )}
    >
      {own.children}
    </Dynamic>
  );
};

export default Card;
