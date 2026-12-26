import clsx from "clsx";
import { Show } from "solid-js";

// "Saving…" (or `busy`) takes the label's own space, so the button keeps its size.
const BusyLabel = props => (
  <span class="grid">
    <span class={clsx("[grid-area:1/1]", props.saving && "invisible")}>
      {props.children}
    </span>
    <Show when={props.saving}>
      <span class="[grid-area:1/1]">{props.busy ?? "Saving…"}</span>
    </Show>
  </span>
);

export default BusyLabel;
