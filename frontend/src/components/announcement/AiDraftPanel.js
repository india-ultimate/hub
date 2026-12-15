import { createMutation, createQuery } from "@tanstack/solid-query";
import { createSignal, Show } from "solid-js";

import { ASSIST_UNAVAILABLE, postProse } from "../../announcements";
import { input, primaryButton, secondaryButton } from "../../committees";
import {
  fetchAiEnabled,
  fetchAnnouncementDraft,
  fetchHindiVersion
} from "../../queries";
import DiscSpinner from "../ui/DiscSpinner";

const LABELS = {
  draft: "AI draft — check before publishing",
  hindi: "AI translation — check before publishing"
};

// Notes to a draft, and a Hindi version, each previewed here before the editor
// changes. props: type(), html(), onUse(kind, result, done).
const AiDraftPanel = props => {
  const aiEnabled = createQuery(() => ["ai-enabled"], fetchAiEnabled, {
    staleTime: Infinity
  });
  const [notesOpen, setNotesOpen] = createSignal(false);
  const [notes, setNotes] = createSignal("");
  const [message, setMessage] = createSignal("");
  const [preview, setPreview] = createSignal(null);

  const ask = kind =>
    createMutation({
      mutationFn: kind === "draft" ? fetchAnnouncementDraft : fetchHindiVersion,
      onSuccess: data => {
        if (data.available) {
          setMessage("");
          setPreview({ kind, ...data });
        } else {
          setMessage(
            ASSIST_UNAVAILABLE[data.reason] ?? ASSIST_UNAVAILABLE.failed
          );
        }
      },
      onError: () => setMessage(ASSIST_UNAVAILABLE.failed)
    });
  const draft = ask("draft");
  const hindi = ask("hindi");
  const busy = () => draft.isLoading || hindi.isLoading;

  const writeDraft = () => {
    setPreview(null);
    setMessage("");
    draft.mutate({ notes: notes().trim(), type: props.type() });
  };
  const addHindi = () => {
    setPreview(null);
    if (!props.html()) return setMessage("Write the English text first.");
    setMessage("");
    hindi.mutate({ html: props.html() });
  };
  const use = () => {
    props.onUse(preview().kind, preview(), () => {
      setPreview(null);
      setNotesOpen(false);
      setNotes("");
    });
  };

  return (
    <Show when={aiEnabled.data?.enabled}>
      <section
        aria-label="AI helpers"
        aria-busy={busy()}
        class="space-y-3 rounded-2xl bg-field-indigo-50 p-4 dark:bg-gray-800"
      >
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            id="ai-draft-open"
            class={secondaryButton}
            aria-expanded={notesOpen()}
            aria-busy={draft.isLoading}
            disabled={busy()}
            onClick={() => {
              setMessage("");
              setNotesOpen(!notesOpen());
            }}
          >
            Draft with AI
          </button>
          <button
            type="button"
            id="ai-hindi"
            class={secondaryButton}
            aria-busy={hindi.isLoading}
            disabled={busy()}
            onClick={addHindi}
          >
            <Show when={hindi.isLoading}>
              <DiscSpinner size={16} />
            </Show>
            {hindi.isLoading ? "Translating…" : "Add Hindi version"}
          </button>
        </div>
        <Show when={notesOpen()}>
          <div>
            <label
              for="ai-notes"
              class="mb-1 block text-sm font-bold text-field-indigo-700 dark:text-indigo-300"
            >
              Your notes
            </label>
            <textarea
              id="ai-notes"
              rows="4"
              maxlength="2000"
              aria-describedby="ai-notes-hint"
              value={notes()}
              onInput={e => setNotes(e.currentTarget.value)}
              class={`${input} py-2`}
            />
            <p
              id="ai-notes-hint"
              class="mt-1 text-sm text-gray-700 dark:text-gray-300"
            >
              A few lines: what, when, where, link. Don't paste anyone's
              personal details.
            </p>
            <button
              type="button"
              id="ai-write"
              class={`${primaryButton} mt-2`}
              disabled={busy() || notes().trim().length < 10}
              onClick={writeDraft}
            >
              <Show when={draft.isLoading}>
                <DiscSpinner size={16} />
              </Show>
              {draft.isLoading ? "Writing…" : "Write draft"}
            </button>
          </div>
        </Show>
        <Show when={message()}>
          <p role="status" class="text-sm text-gray-700 dark:text-gray-300">
            {message()}
          </p>
        </Show>
        <Show when={preview()}>
          {p => (
            <div
              id="ai-preview"
              class="space-y-3 rounded-xl border border-dashed border-field-indigo-500/40 bg-white p-4 dark:bg-gray-900"
            >
              <p class="text-sm font-bold text-field-indigo-700 dark:text-indigo-300">
                {LABELS[p().kind]}
              </p>
              <Show when={p().title}>
                <p class="break-words font-display text-lg font-bold text-gray-900 dark:text-white">
                  {p().title}
                </p>
              </Show>
              {/* eslint-disable-next-line solid/no-innerhtml -- cleaned by the server */}
              <div class={postProse} innerHTML={p().html} />
              <div class="flex flex-wrap gap-2">
                <button
                  type="button"
                  id="ai-use"
                  class={primaryButton}
                  onClick={use}
                >
                  Use this
                </button>
                <button
                  type="button"
                  class={secondaryButton}
                  onClick={() => {
                    setPreview(null);
                    setMessage("");
                  }}
                >
                  Discard
                </button>
              </div>
            </div>
          )}
        </Show>
      </section>
    </Show>
  );
};

export default AiDraftPanel;
