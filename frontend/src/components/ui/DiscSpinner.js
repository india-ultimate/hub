import { Show } from "solid-js";

const Disc = props => (
  <svg
    class={`disc-spin animate-spin ${props.standalone ? "text-field-saffron-500" : ""} ${props.class ?? ""}`}
    style={{
      "animation-duration": ".9s",
      "animation-timing-function": "linear"
    }}
    width={props.size ?? 20}
    height={props.size ?? 20}
    viewBox="0 0 20 20"
    aria-hidden="true"
  >
    <circle
      cx="10"
      cy="10"
      r="8.2"
      fill="none"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-dasharray="40 11.5"
    />
    <circle cx="10" cy="10" r="4.4" fill="currentColor" opacity=".3" />
    <path
      d="M6.4 8 H13.6"
      stroke="currentColor"
      stroke-width="1.5"
      stroke-linecap="round"
    />
  </svg>
);

const DiscSpinner = props => (
  <Show when={props.standalone} fallback={<Disc {...props} />}>
    <span role="status" class="inline-flex items-center">
      <Disc {...props} />
      <span class="sr-only">{props.label ?? "Loading"}</span>
    </span>
  </Show>
);

export default DiscSpinner;
