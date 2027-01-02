import { createMutation } from "@tanstack/solid-query";
import clsx from "clsx";
import { createSignal, Show } from "solid-js";

import { editTicketMessage } from "../../queries";
import { formatDateTime, fullName } from "../../tickets";
import { fieldClass, fieldLabel } from "../../ui";
import ErrorAlert from "../alerts/Error";
import Button from "../ui/Button";
import AttachmentPreview from "./AttachmentPreview";

const focusRing =
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2";
// A text button, 44px tall on touch.
const action = clsx(
  "inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded px-2 text-sm font-semibold text-gray-600 [@media(pointer:fine)]:min-h-[32px]",
  focusRing
);

// One reply in a ticket's conversation, which its sender can edit in place.
const Message = props => {
  const m = () => props.message;
  const mine = () => m().sender.id === props.me.id;
  const [editing, setEditing] = createSignal(false);
  const [text, setText] = createSignal("");
  let editButton, textarea;

  const stopEditing = () => {
    setEditing(false);
    queueMicrotask(() => editButton?.focus());
  };

  const mutation = createMutation({
    mutationFn: message => editTicketMessage(props.ticketId, m().id, message),
    onSuccess: async () => {
      await props.onChanged();
      stopEditing();
    }
  });

  const startEditing = () => {
    mutation.reset();
    setText(m().message);
    setEditing(true);
    queueMicrotask(() => {
      textarea?.focus();
      textarea?.setSelectionRange(textarea.value.length, textarea.value.length);
    });
  };

  const save = e => {
    e.preventDefault();
    if (text().trim() && !mutation.isLoading) mutation.mutate(text());
  };

  return (
    <li
      id={`message-${m().id}`}
      class={clsx("flex flex-col", mine() ? "items-end" : "items-start")}
    >
      <Show
        when={!m().is_deleted}
        fallback={
          <p class="max-w-[85%] rounded-2xl border border-dashed border-gray-300 px-4 py-2 text-sm italic text-gray-600">
            Message deleted
          </p>
        }
      >
        <Show
          when={!editing()}
          fallback={
            <form onSubmit={save} class="w-full max-w-[85%]">
              <label for={`edit-message-${m().id}`} class={fieldLabel}>
                Edit your reply
              </label>
              <textarea
                ref={textarea}
                id={`edit-message-${m().id}`}
                rows="3"
                value={text()}
                onInput={e => setText(e.currentTarget.value)}
                onKeyDown={e => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save(e);
                  else if (e.key === "Escape") {
                    e.preventDefault();
                    stopEditing();
                  }
                }}
                class={fieldClass}
              />
              <Show when={mutation.isError}>
                <div class="mt-2">
                  <ErrorAlert text={mutation.error?.message} />
                </div>
              </Show>
              <div class="mt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={stopEditing}
                  class={clsx(action, "px-3 hover:bg-gray-100")}
                >
                  Cancel
                </button>
                <Button
                  size="sm"
                  type="submit"
                  disabled={!text().trim() || mutation.isLoading}
                >
                  {mutation.isLoading ? "Saving…" : "Save"}
                </Button>
              </div>
            </form>
          }
        >
          <div
            class={clsx(
              "max-w-[85%] rounded-2xl px-4 py-3",
              mine()
                ? "rounded-br-sm bg-field-indigo-50 text-gray-900"
                : "rounded-bl-sm border border-gray-200 bg-white text-gray-900"
            )}
          >
            <p
              class={clsx(
                "text-xs",
                mine() ? "text-field-indigo-700" : "text-gray-600"
              )}
            >
              <span class="font-semibold">
                {mine() ? "You" : fullName(m().sender)}
              </span>{" "}
              ·{" "}
              <time datetime={m().created_at}>
                {formatDateTime(m().created_at)}
              </time>
              <Show when={m().edited_at}>
                {" "}
                ·{" "}
                <span
                  class="italic"
                  title={`Edited ${formatDateTime(m().edited_at)}`}
                >
                  edited
                </span>
              </Show>
              <Show when={props.isStaff && !mine()}>
                {" "}
                (
                <a
                  href={`mailto:${m().sender.username}`}
                  class="break-all underline"
                >
                  {m().sender.username}
                </a>
                )
              </Show>
            </p>
            <p class="mt-1 whitespace-pre-wrap break-words">{m().message}</p>
            <Show when={m().attachment}>
              <AttachmentPreview
                url={m().attachment}
                id={m().id}
                alt={`Attachment from ${fullName(m().sender)}`}
              />
            </Show>
          </div>
          <Show when={m().can_edit || m().can_delete}>
            <div class="mt-1 flex gap-1">
              <Show when={m().can_edit}>
                <button
                  ref={editButton}
                  type="button"
                  aria-label="Edit your reply"
                  onClick={startEditing}
                  class={clsx(action, "hover:text-field-indigo-500")}
                >
                  Edit
                </button>
              </Show>
              <Show when={m().can_delete}>
                <button
                  type="button"
                  aria-label={
                    mine()
                      ? "Delete your reply"
                      : `Delete the reply from ${fullName(m().sender)}`
                  }
                  onClick={() => props.onDelete(m())}
                  class={clsx(action, "hover:text-red-700")}
                >
                  Delete
                </button>
              </Show>
            </div>
          </Show>
        </Show>
      </Show>
    </li>
  );
};

export default Message;
