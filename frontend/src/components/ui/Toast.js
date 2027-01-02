import { Icon } from "solid-heroicons";
import { checkCircle, xCircle } from "solid-heroicons/solid";

const TOAST = {
  success: {
    box: "bg-field-green-50 text-field-green-700",
    icon: checkCircle,
    label: "Success"
  },
  error: { box: "bg-red-50 text-red-700", icon: xCircle, label: "Error" }
};

// A message pinned under the header. Pass `role={undefined}` where the page
// already announces it.
const Toast = props => (
  <div
    id={props.id}
    class={`fixed left-1/2 top-24 z-50 flex w-[calc(100%-2rem)] max-w-sm -translate-x-1/2 items-center gap-3 rounded-xl p-4 text-sm font-semibold shadow-lg ${TOAST[props.tone].box}`}
    role={"role" in props ? props.role : "alert"}
  >
    <Icon
      path={TOAST[props.tone].icon}
      class="h-6 w-6 shrink-0"
      aria-hidden="true"
    />
    <span class="sr-only">{TOAST[props.tone].label}</span>
    <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">{props.children}</div>
    <button
      type="button"
      class="-m-2 inline-flex h-11 w-11 items-center justify-center rounded-lg hover:bg-white/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
      onClick={() => props.onClose()}
      aria-label="Close"
    >
      <Icon path={xCircle} class="h-5 w-5" aria-hidden="true" />
    </button>
  </div>
);

export default Toast;
