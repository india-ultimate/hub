import { Show } from "solid-js";

const PartnerLogo = props => (
  <Show
    when={props.partner.logo}
    fallback={
      <span class="text-center text-sm font-bold text-gray-900">
        {props.partner.name}
      </span>
    }
  >
    <img
      src={props.partner.logo}
      alt={props.partner.name}
      class={props.class}
      decoding="async"
    />
  </Show>
);

export default PartnerLogo;
