import { Icon } from "solid-heroicons";
import { sparkles } from "solid-heroicons/solid";
import { Show } from "solid-js";

const AISummaryPanel = props => {
  const triage = () => props.ticket.triage;
  const suggestsCategory = () =>
    triage().category && triage().category !== props.ticket.category;

  return (
    <section
      id="ai-summary"
      aria-labelledby="ai-summary-heading"
      class="rounded-2xl bg-field-indigo-50 p-4"
    >
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h2
          id="ai-summary-heading"
          class="flex items-center gap-1.5 font-display text-base font-bold text-field-indigo-700"
        >
          <Icon path={sparkles} class="h-5 w-5 shrink-0" aria-hidden="true" />
          AI summary
        </h2>
      </div>
      <p class="mt-1 break-words text-sm text-gray-700">{triage().summary}</p>
      <Show when={suggestsCategory()}>
        <div class="mt-3 flex flex-col gap-2 border-t border-field-indigo-500/15 pt-3 sm:flex-row sm:items-center sm:justify-between">
          <p class="text-sm text-gray-700">
            <span class="font-semibold">Category:</span>{" "}
            {props.ticket.category_name ?? "None"}
            <span aria-hidden="true"> → </span>
            <span class="sr-only">, </span>
            AI suggests{" "}
            <span class="font-semibold">{triage().category_name}</span>
          </p>
          <button
            type="button"
            id="apply-category"
            disabled={props.applying}
            onClick={() => props.onApply(triage().category)}
            class="inline-flex min-h-[44px] shrink-0 items-center justify-center rounded-xl border border-field-indigo-500 px-4 text-sm font-semibold text-field-indigo-700 hover:bg-field-indigo-500/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 disabled:opacity-50"
          >
            Change to {triage().category_name}
          </button>
        </div>
      </Show>
    </section>
  );
};

export default AISummaryPanel;
