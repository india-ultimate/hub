import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { gift } from "solid-heroicons/solid";
import { Show } from "solid-js";

import { useStore } from "../../store";

const WrappedBanner = props => {
  const [store, { authPending }] = useStore();
  const year = () => props.stats?.wrapped_year;
  const mode = () => {
    if (!year() || authPending()) return null;
    if (!store.loggedIn) return "out";
    return store.data.player ? "in" : null;
  };

  return (
    <Show when={mode()}>
      <A
        href={mode() === "in" ? "/wrapped" : "/login"}
        class="lift my-4 flex flex-col items-start gap-4 rounded-2xl bg-gradient-to-r from-field-indigo-500 via-field-peacock-700 to-field-green-500 p-5 text-white md:flex-row md:items-center"
      >
        <span class="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-white/15">
          <Icon
            path={gift}
            class="h-7 w-7 text-field-marigold-500"
            aria-hidden="true"
          />
        </span>
        <span class="flex-1">
          <span class="block font-display text-xl font-extrabold md:text-2xl">
            {mode() === "in"
              ? `Your ${year()} Wrapped is here`
              : `Hub Wrapped ${year()} is out`}
          </span>
          <Show when={mode() === "in"}>
            <span class="block text-sm font-semibold text-white/85">
              Goals, assists, your favourite target and more.
            </span>
          </Show>
        </span>
        <span class="w-full rounded-xl bg-field-marigold-500 px-5 py-3 text-center text-sm font-bold text-field-indigo-500 md:w-auto">
          {mode() === "in" ? "See my Wrapped" : "Sign in to see yours"}
        </span>
      </A>
    </Show>
  );
};

export default WrappedBanner;
