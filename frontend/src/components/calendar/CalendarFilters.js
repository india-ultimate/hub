import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { clock, megaphone, newspaper, trophy } from "solid-heroicons/outline";
import { check } from "solid-heroicons/solid-mini";
import { For, Show } from "solid-js";

import { ink, tint } from "../../homeTones";
import { GROUPS, KINDS } from "./calendarModel";

const CHIPS = {
  tournaments: ["Tournaments", trophy, "green"],
  deadlines: ["Deadlines", clock, "marigold"],
  matches: ["Matches", KINDS.match.icon, "peacock"],
  elections: ["Elections", megaphone, "saffron"],
  announcements: ["Announcements", newspaper, "indigo"]
};

const chip =
  "inline-flex min-h-[44px] flex-none items-center gap-1.5 whitespace-nowrap rounded-full border px-3.5 text-sm font-bold transition-colors duration-150 motion-reduce:transition-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500";
const idle = "border-gray-300 bg-white text-gray-700 hover:bg-gray-50";

const CalendarFilters = props => {
  const all = () => props.state.show.size === GROUPS.length;
  const toggle = group => {
    const show = props.state.show;
    if (all()) return props.setState({ show: new Set([group]) }, true);
    const next = new Set(show);
    if (!next.delete(group)) next.add(group);
    props.setState({ show: next.size ? next : new Set(GROUPS) }, true);
  };
  return (
    <div class="mb-4 flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-3">
      <div
        role="group"
        aria-label="Show"
        class="-mx-1 flex min-w-0 flex-1 gap-2 overflow-x-auto px-1 py-0.5 [-ms-overflow-style:none] [mask-image:linear-gradient(to_right,black_calc(100%-28px),transparent)] [scrollbar-width:none] sm:[mask-image:none] [&::-webkit-scrollbar]:hidden"
      >
        <button
          type="button"
          aria-pressed={all()}
          onClick={() => props.setState({ show: new Set(GROUPS) }, true)}
          class={clsx(
            chip,
            all() ? "border-gray-900 bg-gray-900 text-white" : idle
          )}
        >
          All
        </button>
        <For each={GROUPS}>
          {group => {
            const [label, icon, tone] = CHIPS[group];
            const on = () => !all() && props.state.show.has(group);
            return (
              <button
                type="button"
                aria-pressed={on()}
                onClick={() => toggle(group)}
                class={clsx(
                  chip,
                  on() ? `border-current ${tint[tone]} ${ink[tone]}` : idle
                )}
              >
                <Icon path={icon} aria-hidden="true" class="h-4 w-4" />
                {label}
                <Show when={on()}>
                  <Icon path={check} aria-hidden="true" class="h-4 w-4" />
                </Show>
              </button>
            );
          }}
        </For>
      </div>
      <Show when={props.signedIn}>
        <button
          type="button"
          role="switch"
          aria-checked={props.mine}
          onClick={() => props.setState({ mine: !props.mine }, true)}
          class="flex min-h-[44px] flex-none items-center gap-2.5 self-end rounded-lg text-sm font-bold text-gray-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500 sm:self-auto"
        >
          <span
            aria-hidden="true"
            class={clsx(
              "relative h-6 w-[42px] rounded-full transition-colors motion-reduce:transition-none",
              props.mine ? "bg-field-green-500" : "bg-gray-300"
            )}
          >
            <span
              class={clsx(
                "absolute left-[3px] top-[3px] h-[18px] w-[18px] rounded-full bg-white shadow transition-transform motion-reduce:transition-none",
                props.mine && "translate-x-[18px]"
              )}
            />
          </span>
          Only mine
        </button>
      </Show>
    </div>
  );
};

export default CalendarFilters;
