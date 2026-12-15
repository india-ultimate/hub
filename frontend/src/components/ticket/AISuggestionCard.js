import { A } from "@solidjs/router";
import { Show } from "solid-js";

const action =
  "inline-flex min-h-[44px] items-center rounded-lg font-semibold text-gray-700 hover:underline focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30";

const AISuggestionCard = props => (
  <section
    id="ai-suggestion"
    aria-labelledby="ai-suggestion-heading"
    class="rounded-2xl bg-field-indigo-50 p-4"
  >
    <h2
      id="ai-suggestion-heading"
      class="font-display text-base font-bold text-field-indigo-700"
    >
      AI suggestion
    </h2>
    <p class="mt-1 whitespace-pre-line break-words text-sm text-gray-700">
      {props.suggestion.answer}
    </p>
    <div class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
      <Show when={props.suggestion.source_ticket_id}>
        <A
          href={`/tickets/${props.suggestion.source_ticket_id}`}
          class="inline-flex min-h-[44px] items-center font-semibold text-field-indigo-700 hover:underline focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30"
        >
          From ticket #{props.suggestion.source_ticket_id}
        </A>
      </Show>
      <Show when={props.suggestion.source_ticket_id}>
        <button
          type="button"
          id="ai-solved"
          onClick={() => props.onSolved()}
          class={action}
        >
          This solved it
        </button>
      </Show>
      <button type="button" onClick={() => props.onDismiss()} class={action}>
        Not quite
      </button>
    </div>
  </section>
);

export default AISuggestionCard;
