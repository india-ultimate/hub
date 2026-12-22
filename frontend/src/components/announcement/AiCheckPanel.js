import { createMutation, createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { checkCircle, sparkles } from "solid-heroicons/solid";
import { createEffect, createSignal, For, on, Show } from "solid-js";

import { ASSIST_UNAVAILABLE } from "../../announcements";
import { secondaryButton } from "../../committees";
import { fetchAiEnabled, fetchAnnouncementCheck } from "../../queries";
import DiscSpinner from "../ui/DiscSpinner";

const Sparkles = () => (
  <Icon
    path={sparkles}
    class="h-4 w-4 shrink-0 text-field-indigo-700 dark:text-indigo-300"
    aria-hidden="true"
  />
);

const card =
  "space-y-3 rounded-xl border border-dashed border-field-indigo-500/40 bg-white p-4 dark:bg-gray-900";
const heading =
  "flex items-center gap-1.5 text-sm font-bold text-field-indigo-700 dark:text-indigo-300";

// An AI check of the announcement: suggestions only, nothing is changed.
// props: title(), html().
const AiCheckPanel = props => {
  const aiEnabled = createQuery(() => ["ai-enabled"], fetchAiEnabled, {
    staleTime: Infinity
  });
  const [message, setMessage] = createSignal("");
  const [check, setCheck] = createSignal(null);

  const unchanged = sent =>
    sent.title === props.title() && sent.html === props.html();

  const checking = createMutation({
    mutationFn: fetchAnnouncementCheck,
    onSuccess: (data, sent) => {
      if (!unchanged(sent)) return;
      if (data.available) setCheck(data);
      else
        setMessage(
          ASSIST_UNAVAILABLE[data.reason] ?? ASSIST_UNAVAILABLE.failed
        );
    },
    onError: (_, sent) => {
      if (unchanged(sent)) setMessage(ASSIST_UNAVAILABLE.failed);
    }
  });

  createEffect(
    on(
      [props.title, props.html],
      () => {
        setCheck(null);
        setMessage("");
      },
      { defer: true }
    )
  );

  const run = () => {
    setCheck(null);
    if (!props.html()) return setMessage("Write the announcement first.");
    setMessage("");
    checking.mutate({ title: props.title(), html: props.html() });
  };
  const count = () => check().suggestions.length;

  return (
    <Show when={aiEnabled.data?.enabled}>
      <section
        aria-label="AI check"
        aria-busy={checking.isLoading}
        class="space-y-3 rounded-2xl bg-field-indigo-50 p-4 dark:bg-gray-800"
      >
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
          <button
            type="button"
            id="ai-check-run"
            class={`${secondaryButton} gap-2`}
            aria-busy={checking.isLoading}
            aria-describedby="ai-check-hint"
            disabled={checking.isLoading}
            onClick={run}
          >
            <Show when={checking.isLoading} fallback={<Sparkles />}>
              <DiscSpinner size={16} />
            </Show>
            {checking.isLoading ? "Checking…" : "Check with AI"}
          </button>
          <p
            id="ai-check-hint"
            class="text-sm text-gray-700 dark:text-gray-300"
          >
            Suggestions on layout, how it reads on a phone and missing details.
          </p>
        </div>
        <Show when={message()}>
          <p role="status" class="text-sm text-gray-700 dark:text-gray-300">
            {message()}
          </p>
        </Show>
        <Show when={check()}>
          <div id="ai-check" class={card}>
            <div>
              <p class={heading} role="status">
                <Sparkles />
                {count() === 0
                  ? "AI check"
                  : `AI check: ${count()} ${count() === 1 ? "suggestion" : "suggestions"}`}
              </p>
              <p class="mt-0.5 text-sm text-gray-700 dark:text-gray-300">
                Suggestions only. Your announcement isn't changed.
              </p>
            </div>
            <Show
              when={count()}
              fallback={
                <p class="flex items-center gap-2 font-semibold text-green-700 dark:text-green-400">
                  <Icon
                    path={checkCircle}
                    class="h-5 w-5 shrink-0"
                    aria-hidden="true"
                  />
                  Looks good. Nothing to fix.
                </p>
              }
            >
              <ol class="divide-y divide-gray-200 dark:divide-gray-700">
                <For each={check().suggestions}>
                  {s => (
                    <li class="space-y-1 py-3 first:pt-0 last:pb-0">
                      <Show when={s.quote}>
                        <blockquote class="break-words border-l-4 border-field-indigo-500/40 pl-3 text-sm text-gray-700 dark:border-indigo-400/60 dark:text-gray-300">
                          “{s.quote}”
                        </blockquote>
                      </Show>
                      <p class="break-words font-semibold text-gray-900 dark:text-white">
                        {s.problem}
                      </p>
                      <p class="break-words text-sm text-gray-700 dark:text-gray-300">
                        <span class="font-semibold">Fix: </span>
                        {s.fix}
                      </p>
                    </li>
                  )}
                </For>
              </ol>
            </Show>
            <div class="flex flex-wrap gap-2">
              <button
                type="button"
                id="ai-check-again"
                class={secondaryButton}
                onClick={run}
              >
                Check again
              </button>
              <button
                type="button"
                class={secondaryButton}
                onClick={() => setCheck(null)}
              >
                Close
              </button>
            </div>
          </div>
        </Show>
      </section>
    </Show>
  );
};

export default AiCheckPanel;
