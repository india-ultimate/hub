import { Show } from "solid-js";

import { displayFirstName } from "../../names";

const Greeting = props => {
  const name = () => displayFirstName(props.name);
  const size = () => {
    const long = name()?.length > 12;
    if (props.hero)
      return long ? "text-[1.75rem] md:text-4xl" : "text-3xl md:text-5xl";
    return long ? "text-[1.75rem] md:text-3xl" : "text-3xl md:text-4xl";
  };

  return (
    <h1
      class={`font-display font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] dark:text-white ${size()} ${props.class ?? ""}`}
    >
      <Show when={name()} fallback="Welcome back">
        Hey <span class="text-field-indigo-500">{name()}</span>
      </Show>
      <span class="text-field-saffron-500">!</span>
    </h1>
  );
};

export default Greeting;
