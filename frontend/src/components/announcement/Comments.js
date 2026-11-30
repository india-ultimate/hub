import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { checkBadge } from "solid-heroicons/solid";
import {
  createEffect,
  createSignal,
  createUniqueId,
  For,
  onMount,
  Show
} from "solid-js";
import { createStore, reconcile } from "solid-js/store";

import { saveReaction, toggled } from "../../reactions";
import { getCookie, timeAgo } from "../../utils";
import Modal from "../Modal";
import Button from "../ui/Button";
import Reactions from "./Reactions";

const MAX_LENGTH = 2000;

const request = async (url, options = {}) => {
  const response = await fetch(url, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    }
  });
  if (response.status === 429)
    throw new Error("You're posting too fast. Wait a minute and try again.");
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      data.message || data.detail || "Something went wrong. Try again."
    );
  }
  return response.status === 204 ? null : response.json();
};

const focusRing =
  "focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30";
// A text button, 44px tall on touch.
const action = clsx(
  "inline-flex min-h-[44px] items-center rounded px-2 text-sm font-semibold text-gray-600 [@media(pointer:fine)]:min-h-[32px]",
  focusRing
);
// The comments, with one comment's or reply's reactions changed.
const changeReactions = (comments, id, change) => {
  const update = c =>
    c.id === id ? { ...c, reactions: change(c.reactions) } : c;
  return comments.map(comment => ({
    ...update(comment),
    replies: comment.replies.map(update)
  }));
};

// reconcile matches items by `id`; a reaction's is its kind, so a pill keeps
// its place (and focus) when another one is removed.
const withReactionIds = comments =>
  comments.map(comment => ({
    ...comment,
    reactions: comment.reactions.map(r => ({ id: r.kind, ...r })),
    replies: withReactionIds(comment.replies)
  }));

const fullDate = iso =>
  new Date(iso).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short"
  });

// A textarea for a comment or a reply, with its Post/Reply button; given
// `save`, it edits one instead.
const Composer = props => {
  const queryClient = useQueryClient();
  const [text, setText] = createSignal(props.initial ?? "");
  let textarea, form;

  const grow = () => {
    textarea.style.height = "auto";
    textarea.style.height = `${textarea.scrollHeight}px`;
  };

  const mutation = createMutation({
    mutationFn: body =>
      props.save
        ? props.save(body)
        : request(`/api/announcements/${props.slug}/comments`, {
            method: "POST",
            body: JSON.stringify({ body, parent_id: props.parentId ?? null })
          }),
    onSuccess: async comment => {
      // An edit box closes instead, once the saved text is shown.
      if (!props.save) {
        setText("");
        grow();
      }
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["announcement-comments", props.slug]
        }),
        queryClient.invalidateQueries({
          queryKey: ["announcement", props.slug]
        }),
        queryClient.invalidateQueries({ queryKey: ["announcements"] })
      ]);
      props.onPosted?.(comment.id);
    }
  });

  const empty = () => !text().trim();
  const submit = e => {
    e.preventDefault();
    if (!empty() && !mutation.isLoading) mutation.mutate(text().trim());
  };
  const left = () => MAX_LENGTH - text().length;

  onMount(() => {
    grow();
    if (props.autofocus) {
      textarea.focus();
      textarea.setSelectionRange(text().length, text().length);
    }
  });

  return (
    <form ref={form} onSubmit={submit} class="mt-3">
      <label for={props.id} class="sr-only">
        {props.label}
      </label>
      <textarea
        ref={textarea}
        id={props.id}
        rows={2}
        maxLength={MAX_LENGTH}
        value={text()}
        placeholder={props.label}
        onInput={e => {
          setText(e.currentTarget.value);
          grow();
        }}
        onKeyDown={e => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            form.requestSubmit();
          } else if (e.key === "Escape" && props.onCancel) {
            e.preventDefault();
            props.onCancel();
          }
        }}
        class="block max-h-48 w-full resize-none overflow-y-auto rounded-xl border border-gray-300 bg-white p-3 text-base text-gray-900 placeholder:text-gray-500 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/30 sm:text-sm"
      />
      <Show when={mutation.isError}>
        <p role="alert" class="mt-2 text-sm text-red-700">
          {mutation.error?.message}
        </p>
      </Show>
      <div class="mt-2 flex flex-wrap items-center justify-end gap-2">
        <Show when={left() < 200}>
          <span class="mr-auto text-xs text-gray-600">{left()} left</span>
        </Show>
        <Show when={props.onCancel}>
          <button
            type="button"
            onClick={() => props.onCancel()}
            class={clsx(action, "px-3 hover:bg-gray-100")}
          >
            Cancel
          </button>
        </Show>
        <Button
          type="submit"
          size="sm"
          disabled={empty() || mutation.isLoading}
        >
          {mutation.isLoading
            ? props.save
              ? "Saving…"
              : "Posting…"
            : props.submitLabel}
        </Button>
      </div>
    </form>
  );
};

const Avatar = props => (
  <Show
    when={props.comment.author_profile_pic_url}
    fallback={
      <div
        aria-hidden="true"
        class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-field-indigo-50 text-xs font-bold text-field-indigo-500"
      >
        {props.comment.author.first_name?.[0]}
        {props.comment.author.last_name?.[0]}
      </div>
    }
  >
    <img
      src={props.comment.author_profile_pic_url}
      alt=""
      class="h-8 w-8 shrink-0 rounded-full object-cover"
      loading="lazy"
    />
  </Show>
);

// One comment: who, when, what, and what you can do with it.
const Row = props => {
  const c = () => props.comment;
  const [editing, setEditing] = createSignal(false);
  let editButton;
  const stopEditing = () => {
    setEditing(false);
    queueMicrotask(() => editButton?.focus());
  };
  return (
    <div
      class={clsx(
        "flex gap-3 rounded-2xl border border-gray-200 bg-white p-3 motion-safe:transition-colors motion-safe:duration-700",
        props.highlighted && "!bg-field-indigo-50"
      )}
    >
      <Show
        when={!c().is_deleted}
        fallback={<div class="h-8 w-8 shrink-0 rounded-full bg-gray-100" />}
      >
        <Avatar comment={c()} />
      </Show>
      <div class="min-w-0 flex-1">
        <Show
          when={!c().is_deleted}
          fallback={
            <p class="py-1.5 text-sm italic text-gray-500">Comment deleted</p>
          }
        >
          <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span class="text-sm font-bold text-gray-900">
              {c().author.first_name} {c().author.last_name}
            </span>
            <Show when={c().author_is_staff}>
              <span class="inline-flex items-center gap-1 rounded-full bg-field-indigo-50 px-2 py-0.5 text-xs font-bold text-field-indigo-500">
                <Icon
                  path={checkBadge}
                  aria-hidden="true"
                  class="h-4 w-4 text-field-indigo-500"
                />
                India Ultimate
              </span>
            </Show>
            <time
              datetime={c().created_at}
              title={fullDate(c().created_at)}
              class="text-xs text-gray-600"
            >
              {timeAgo(c().created_at)}
            </time>
            <Show when={c().edited_at}>
              <span
                title={`Edited ${fullDate(c().edited_at)}`}
                class="text-xs italic text-gray-600"
              >
                · edited
              </span>
            </Show>
          </div>
          <Show
            when={!editing()}
            fallback={
              <Composer
                id={`edit-${c().id}`}
                label="Edit your comment"
                submitLabel="Save"
                initial={c().body}
                save={body =>
                  request(`/api/announcements/comments/${c().id}`, {
                    method: "PATCH",
                    body: JSON.stringify({ body })
                  })
                }
                slug={props.slug}
                autofocus
                onPosted={stopEditing}
                onCancel={stopEditing}
              />
            }
          >
            <p class="mt-1 whitespace-pre-line break-words text-sm text-gray-800">
              {c().body}
            </p>
            <div class="mt-1">
              <Reactions
                compact
                testId={`comment-reactions-${c().id}`}
                reactions={c().reactions}
                onToggle={(kind, on) => props.onReact(c(), kind, on)}
                failed={props.reactionFailed}
              >
                <Show when={props.onReply}>
                  <button
                    type="button"
                    onClick={() => props.onReply()}
                    class={clsx(action, "hover:text-field-indigo-500")}
                  >
                    Reply
                  </button>
                </Show>
                <Show when={c().can_edit && props.allowComments}>
                  <button
                    ref={editButton}
                    type="button"
                    aria-label="Edit your comment"
                    onClick={() => setEditing(true)}
                    class={clsx(action, "hover:text-field-indigo-500")}
                  >
                    Edit
                  </button>
                </Show>
                <Show when={c().can_delete}>
                  <button
                    type="button"
                    onClick={() => props.onDelete(c())}
                    class={clsx(action, "hover:text-red-700")}
                  >
                    Delete
                  </button>
                </Show>
              </Reactions>
            </div>
          </Show>
        </Show>
      </div>
    </div>
  );
};

const Comments = props => {
  const queryClient = useQueryClient();
  const headingId = createUniqueId();
  const [replyingTo, setReplyingTo] = createSignal(null);
  const [highlighted, setHighlighted] = createSignal(null);
  const [deleting, setDeleting] = createSignal(null);
  const [reactionFailed, setReactionFailed] = createSignal(null);
  let deleteDialog;

  const query = createQuery(
    () => ["announcement-comments", props.slug],
    () => request(`/api/announcements/${props.slug}/comments`)
  );

  const invalidate = () =>
    Promise.all([
      queryClient.invalidateQueries({
        queryKey: ["announcement-comments", props.slug]
      }),
      queryClient.invalidateQueries({ queryKey: ["announcement", props.slug] }),
      queryClient.invalidateQueries({ queryKey: ["announcements"] })
    ]);

  const key = () => ["announcement-comments", props.slug];
  const reactionMutation = createMutation({
    mutationFn: ({ comment, kind, on }) =>
      saveReaction(
        `/api/announcements/comments/${comment.id}/reactions/${kind}`,
        on
      ),
    onMutate: async ({ comment, kind, on }) => {
      setReactionFailed(null);
      await queryClient.cancelQueries({ queryKey: key() });
      const previous = queryClient.getQueryData(key());
      queryClient.setQueryData(key(), old =>
        old
          ? changeReactions(old, comment.id, list => toggled(list, kind, on))
          : old
      );
      return { previous };
    },
    onError: (_error, { comment }, context) => {
      queryClient.setQueryData(key(), context?.previous);
      setReactionFailed(comment.id);
    },
    // Toggles can overlap and land out of order: settle on the server's state.
    onSettled: () => queryClient.invalidateQueries({ queryKey: key() })
  });
  const react = (comment, kind, on) =>
    reactionMutation.mutate({ comment, kind, on });

  const deleteMutation = createMutation({
    mutationFn: id =>
      request(`/api/announcements/comments/${id}`, { method: "DELETE" }),
    onSuccess: async () => {
      await invalidate();
      deleteDialog.close();
    }
  });

  const posted = id => {
    setReplyingTo(null);
    setHighlighted(id);
    document
      .getElementById(`comment-${id}`)
      ?.scrollIntoView({ block: "nearest" });
    setTimeout(() => setHighlighted(h => (h === id ? null : h)), 1500);
  };

  const askDelete = comment => {
    deleteMutation.reset();
    setDeleting(comment);
    deleteDialog.showModal();
  };

  // Kept in place by id, so a change to one comment (a reaction, a refetch)
  // updates its row rather than drawing it again, which would drop focus and
  // an open reply box.
  const [comments, setComments] = createStore([]);
  createEffect(() =>
    setComments(reconcile(withReactionIds(query.data || []), { key: "id" }))
  );

  return (
    <section id="comments" aria-labelledby={headingId} class="mt-8">
      <h2 id={headingId} class="font-display text-xl font-bold text-gray-900">
        Comments · {props.count ?? 0}
      </h2>

      <Show
        when={!query.isLoading}
        fallback={
          <div aria-hidden="true" class="mt-4 space-y-4">
            <For each={[1, 2]}>
              {() => (
                <div class="flex gap-3">
                  <div class="h-8 w-8 rounded-full bg-gray-200 motion-safe:animate-pulse" />
                  <div class="flex-1 space-y-2">
                    <div class="h-4 w-1/3 rounded bg-gray-200 motion-safe:animate-pulse" />
                    <div class="h-4 w-3/4 rounded bg-gray-200 motion-safe:animate-pulse" />
                  </div>
                </div>
              )}
            </For>
          </div>
        }
      >
        <Show when={query.isError}>
          <p role="alert" class="mt-4 text-sm text-red-700">
            Couldn't load the comments. Try again later.
          </p>
        </Show>
        <Show when={!comments.length && props.allowComments && !query.isError}>
          <p class="mt-4 text-sm text-gray-600">
            No comments yet. Ask a question or share your thoughts.
          </p>
        </Show>
        <ul class="mt-4 space-y-3">
          <For each={comments}>
            {comment => (
              <li id={`comment-${comment.id}`}>
                <Row
                  comment={comment}
                  slug={props.slug}
                  allowComments={props.allowComments}
                  highlighted={highlighted() === comment.id}
                  onReply={
                    props.allowComments && !comment.is_deleted
                      ? () => setReplyingTo(comment.id)
                      : undefined
                  }
                  onDelete={askDelete}
                  onReact={react}
                  reactionFailed={reactionFailed() === comment.id}
                />
                <Show
                  when={comment.replies.length || replyingTo() === comment.id}
                >
                  <div class="ml-4 border-l-2 border-gray-200 pl-3 sm:ml-12 sm:pl-4">
                    <ul class="mt-2 space-y-2">
                      <For each={comment.replies}>
                        {reply => (
                          <li id={`comment-${reply.id}`}>
                            <Row
                              comment={reply}
                              slug={props.slug}
                              allowComments={props.allowComments}
                              highlighted={highlighted() === reply.id}
                              onDelete={askDelete}
                              onReact={react}
                              reactionFailed={reactionFailed() === reply.id}
                            />
                          </li>
                        )}
                      </For>
                    </ul>
                    <Show
                      when={props.allowComments && replyingTo() === comment.id}
                    >
                      <Composer
                        slug={props.slug}
                        parentId={comment.id}
                        id={`reply-${comment.id}`}
                        label={`Reply to ${comment.author.first_name}`}
                        submitLabel="Reply"
                        autofocus
                        onPosted={posted}
                        onCancel={() => setReplyingTo(null)}
                      />
                    </Show>
                  </div>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </Show>

      <Show
        when={props.allowComments}
        fallback={
          <p class="mt-4 rounded-xl bg-gray-50 p-3 text-sm text-gray-600">
            Comments are turned off for this announcement.
          </p>
        }
      >
        <Composer
          slug={props.slug}
          id="new-comment"
          label="Add a comment"
          submitLabel="Post"
          onPosted={posted}
        />
      </Show>

      <Modal
        ref={el => (deleteDialog = el)}
        title={
          <span class="font-display font-bold text-gray-900">
            Delete this comment?
          </span>
        }
        close={() => deleteDialog.close()}
      >
        <p class="text-sm">This can't be undone.</p>
        <Show when={deleteMutation.isError}>
          <p role="alert" class="mt-2 text-sm text-red-700">
            {deleteMutation.error?.message}
          </p>
        </Show>
        <div class="mt-4 flex flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => deleteDialog.close()}
          >
            Cancel
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={deleteMutation.isLoading}
            onClick={() => deleteMutation.mutate(deleting().id)}
          >
            Delete
          </Button>
        </div>
      </Modal>
    </section>
  );
};

export default Comments;
