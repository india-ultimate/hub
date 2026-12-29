import { Icon } from "solid-heroicons";
import { Show } from "solid-js";

import { formatDateTime } from "../../tickets";
import { focusRing } from "../../ui";

// Focus, not only scroll, so a keyboard user carries on from the card.
const jump = (e, id) => {
  const el = document.getElementById(id);
  if (!el) return;
  e.preventDefault();
  el.tabIndex = -1;
  el.focus();
};

// One centred line in the conversation for something that happened.
const TimelineEvent = props => (
  <li
    id={`event-${props.event.id}`}
    data-event={props.event.id.split("-")[0]}
    class="flex justify-center"
  >
    {/* Inline, so a long line wraps as a sentence rather than in pieces */}
    <p class="max-w-full text-center text-sm text-gray-600 [overflow-wrap:anywhere]">
      <Icon
        path={props.event.icon}
        class="mr-1.5 inline h-4 w-4 align-[-3px]"
        aria-hidden="true"
      />
      {props.event.text}{" "}
      {/* Kept on one line, so a phone never leaves the "·" or the link alone */}
      <span class="whitespace-nowrap">
        ·{" "}
        <time datetime={props.event.at}>{formatDateTime(props.event.at)}</time>
        <Show when={props.event.target}>
          {" "}
          <a
            href={`#${props.event.target}`}
            onClick={e => jump(e, props.event.target)}
            class={`inline-flex min-h-[44px] items-center rounded px-1 align-middle font-semibold text-field-indigo-700 underline ${focusRing}`}
          >
            {props.event.link}
          </a>
        </Show>
      </span>
    </p>
  </li>
);

export default TimelineEvent;
