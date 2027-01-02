const Switch = props => (
  <button
    type="button"
    role="switch"
    id={props.id}
    aria-checked={props.on ? "true" : "false"}
    aria-labelledby={props.labelledby}
    disabled={props.disabled}
    onClick={() => props.onChange(!props.on)}
    class="group inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-lg focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 disabled:opacity-50 dark:focus-visible:ring-blue-800"
  >
    <span
      class={`relative inline-block h-6 w-11 rounded-full transition-colors ${
        props.on
          ? "bg-blue-700"
          : "bg-gray-500 ring-1 ring-inset ring-gray-600 dark:bg-gray-500 dark:ring-gray-400"
      }`}
    >
      <span
        class={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white transition-transform ${
          props.on ? "translate-x-5" : ""
        }`}
      />
    </span>
  </button>
);

export default Switch;
