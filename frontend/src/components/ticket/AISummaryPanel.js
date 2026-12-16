import { createSignal, Show } from "solid-js";

import Button from "../ui/Button";

const AISummaryPanel = props => {
  const [showTranslation, setShowTranslation] = createSignal(false);
  const triage = () => props.ticket.triage;
  const suggestsCategory = () =>
    triage().category && triage().category !== props.ticket.category;

  return (
    <section
      id="ai-summary"
      aria-labelledby="ai-summary-heading"
      class="rounded-2xl bg-field-indigo-50 p-4"
    >
      <h2
        id="ai-summary-heading"
        class="font-display text-base font-bold text-field-indigo-700"
      >
        AI summary
      </h2>
      <p class="mt-1 break-words text-sm text-gray-700">{triage().summary}</p>
      <Show when={triage().translation}>
        <button
          type="button"
          aria-expanded={showTranslation()}
          aria-controls="ai-translation"
          onClick={() => setShowTranslation(!showTranslation())}
          class="mt-1 inline-flex min-h-[44px] items-center rounded-lg text-sm font-semibold text-field-indigo-700 hover:underline focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30"
        >
          {showTranslation() ? "Hide English" : "Show English"}
        </button>
        <Show when={showTranslation()}>
          <p
            id="ai-translation"
            class="whitespace-pre-line break-words text-sm text-gray-700"
          >
            {triage().translation}
          </p>
        </Show>
      </Show>
      <Show when={suggestsCategory()}>
        <div class="mt-2 flex flex-col items-start gap-1 text-sm text-gray-700">
          <span>
            Suggested category:{" "}
            <span class="font-semibold">{triage().category_name}</span>
          </span>
          <Button
            size="sm"
            class="md:min-h-[44px]"
            variant="ghost"
            id="apply-category"
            disabled={props.applying}
            onClick={() => props.onApply(triage().category)}
          >
            Apply
          </Button>
        </div>
      </Show>
    </section>
  );
};

export default AISummaryPanel;
