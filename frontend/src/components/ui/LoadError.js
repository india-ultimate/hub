const LoadError = props => (
  <p
    role={props.role}
    class={`text-sm text-gray-600 dark:text-gray-400 ${props.class ?? ""}`}
  >
    {props.message ?? "Couldn't load this right now."}{" "}
    <button
      type="button"
      onClick={() => props.onRetry()}
      class="inline-flex min-h-[44px] items-center font-bold text-field-peacock-700 underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500"
    >
      Try again
    </button>
  </p>
);

export default LoadError;
