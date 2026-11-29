const TONES = {
  peacock: "bg-field-peacock-500",
  green: "bg-field-green-500",
  saffron: "bg-field-saffron-500",
  marigold: "bg-field-marigold-500",
  indigo: "bg-field-indigo-500"
};

const Dot = props => (
  <span
    aria-hidden="true"
    class={`ml-[.08em] inline-block h-[.24em] w-[.24em] rounded-full align-baseline ${TONES[props.tone]}`}
  />
);

export default Dot;
