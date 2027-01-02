import { createMutation } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { pencilSquare } from "solid-heroicons/outline";
import { createSignal, Show } from "solid-js";

import { updateTicket } from "../../queries";
import { formatDateTime } from "../../tickets";
import { fieldClass, fieldLabel } from "../../ui";
import ErrorAlert from "../alerts/Error";
import Button from "../ui/Button";

const TITLE_MAX_LENGTH = 200;
const textButton =
  "inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl px-4 text-sm font-bold focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2";

// The ticket's description, which whoever opened it (and staff) can fix,
// together with its title.
const Description = props => {
  const [editing, setEditing] = createSignal(false);
  const [title, setTitle] = createSignal("");
  const [description, setDescription] = createSignal("");
  let editButton, titleInput;

  const stopEditing = () => {
    setEditing(false);
    queueMicrotask(() => editButton?.focus());
  };

  const mutation = createMutation({
    mutationFn: data => updateTicket(props.ticket.id, data),
    onSuccess: async () => {
      await props.onSaved();
      stopEditing();
    }
  });

  const startEditing = () => {
    mutation.reset();
    setTitle(props.ticket.title);
    setDescription(props.ticket.description);
    setEditing(true);
    queueMicrotask(() => titleInput?.focus());
  };

  const blank = () => !title().trim() || !description().trim();
  const save = e => {
    e.preventDefault();
    if (blank() || mutation.isLoading) return;
    mutation.mutate({ title: title(), description: description() });
  };

  return (
    <section
      class={props.class}
      aria-labelledby="description-heading"
      onKeyDown={e => editing() && e.key === "Escape" && stopEditing()}
    >
      <div class="flex items-center justify-between gap-2">
        <h2
          id="description-heading"
          class="font-display text-lg font-bold text-gray-900"
        >
          {editing() ? "Edit ticket" : "Description"}
        </h2>
        <Show when={props.ticket.can_edit && !editing()}>
          <button
            ref={editButton}
            type="button"
            id="edit-ticket"
            aria-label="Edit the title and description"
            onClick={startEditing}
            class={`${textButton} -my-2 -mr-2 px-3 text-field-indigo-500 hover:bg-field-indigo-50`}
          >
            <Icon path={pencilSquare} class="h-4 w-4" aria-hidden="true" />
            Edit
          </button>
        </Show>
      </div>
      <Show
        when={editing()}
        fallback={
          <>
            <p class="mt-2 whitespace-pre-wrap break-words text-gray-800">
              {props.ticket.description}
            </p>
            <Show when={props.ticket.edited_at}>
              <p class="mt-2 text-xs italic text-gray-600">
                Edited {formatDateTime(props.ticket.edited_at)}
              </p>
            </Show>
          </>
        }
      >
        <form onSubmit={save} class="mt-3 space-y-3">
          <div>
            <label for="edit-title" class={fieldLabel}>
              Title
            </label>
            <input
              ref={titleInput}
              id="edit-title"
              maxLength={TITLE_MAX_LENGTH}
              value={title()}
              onInput={e => setTitle(e.currentTarget.value)}
              class={fieldClass}
            />
          </div>
          <div>
            <label for="edit-description" class={fieldLabel}>
              Description
            </label>
            <textarea
              id="edit-description"
              rows="5"
              value={description()}
              onInput={e => setDescription(e.currentTarget.value)}
              onKeyDown={e => {
                if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save(e);
              }}
              class={fieldClass}
            />
          </div>
          <Show when={mutation.isError}>
            <ErrorAlert text={mutation.error?.message} />
          </Show>
          <div class="flex justify-end gap-2">
            <Button variant="ghost" onClick={stopEditing}>
              Cancel
            </Button>
            <Button type="submit" disabled={blank() || mutation.isLoading}>
              {mutation.isLoading ? "Saving…" : "Save"}
            </Button>
          </div>
        </form>
      </Show>
    </section>
  );
};

export default Description;
