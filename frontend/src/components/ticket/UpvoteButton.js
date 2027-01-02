import { createMutation, useQueryClient } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chevronUp } from "solid-heroicons/solid";
import { createEffect, createSignal, on, Show } from "solid-js";

import { setTicketUpvote } from "../../queries";

// Tickets with a vote on its way. Kept outside the component: the optimistic
// update puts a new ticket object in the cache, a list row keyed on it is
// recreated, and a flag inside the old button would be lost with it. The
// mutation's own loading state is no help either; it changes a tick later.
const saving = new Set();

const withVote = (ticket, upvoted) => ({
  ...ticket,
  has_upvoted: upvoted,
  upvote_count: ticket.upvote_count + (upvoted ? 1 : -1)
});

/**
 * The vote pill: the count, filled indigo once you've upvoted. It updates every
 * cached copy of the ticket straight away and puts them back if the server
 * refuses. In a list row it sits above the row's link, so a click votes
 * rather than opening the ticket.
 */
const UpvoteButton = props => {
  const queryClient = useQueryClient();
  const [error, setError] = createSignal("");

  const blocked = () =>
    props.ticket.created_by.id === props.userId
      ? "You can't upvote your own ticket"
      : props.ticket.is_private
        ? "Private tickets can't be upvoted"
        : "";

  // A list row keeps its button when paging shows another ticket in it
  createEffect(
    on(
      () => props.ticket.id,
      () => setError(""),
      { defer: true }
    )
  );

  // Every list, suggestion and detail copy of this ticket, so all agree
  const apply = (id, upvoted) => {
    queryClient.setQueriesData(
      ["tickets"],
      page =>
        page && {
          ...page,
          items: page.items.map(t => (t.id === id ? withVote(t, upvoted) : t))
        }
    );
    queryClient.setQueryData(
      ["ticket", String(id)],
      ticket => ticket && withVote(ticket, upvoted)
    );
  };

  const mutation = createMutation({
    // The id travels with the vote: by the time it settles, this button may
    // be showing another ticket
    mutationFn: ({ id, upvoted }) => setTicketUpvote(id, upvoted),
    onMutate: ({ id, upvoted }) => {
      setError("");
      apply(id, upvoted);
    },
    onError: (err, { id, upvoted }) => {
      apply(id, !upvoted);
      setError(err.message || "Couldn't save your upvote");
    },
    onSettled: (data, err, { id }) => {
      saving.delete(id);
      queryClient.invalidateQueries(["tickets"]);
      queryClient.invalidateQueries(["ticket", String(id)]);
    }
  });

  const vote = e => {
    e.preventDefault();
    e.stopPropagation();
    if (blocked() || saving.has(props.ticket.id)) return;
    saving.add(props.ticket.id);
    mutation.mutate({
      id: props.ticket.id,
      upvoted: !props.ticket.has_upvoted
    });
  };

  return (
    <div class="flex flex-col items-center">
      <button
        type="button"
        id={`ticket-upvote-${props.ticket.id}`}
        onClick={vote}
        disabled={Boolean(blocked())}
        title={
          blocked() ||
          (props.ticket.has_upvoted
            ? "Remove your upvote"
            : "Upvote if this affects you too. You'll get email updates.")
        }
        aria-pressed={props.ticket.has_upvoted}
        aria-label={`Upvote: ${props.ticket.upvote_count} ${
          props.ticket.upvote_count === 1 ? "upvote" : "upvotes"
        }`}
        class={clsx(
          "flex flex-col items-center justify-center rounded-xl border font-bold transition duration-150 ease-out focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:scale-[.98] disabled:cursor-not-allowed motion-reduce:transition-none",
          props.size === "lg" ? "h-16 w-16 text-lg" : "h-14 w-12 text-sm",
          props.ticket.has_upvoted
            ? "border-field-indigo-500 bg-field-indigo-500 text-white hover:bg-field-indigo-700"
            : "border-gray-200 bg-white text-gray-700 hover:border-field-indigo-500 hover:text-field-indigo-500",
          blocked() && "opacity-60 hover:border-gray-200 hover:text-gray-700"
        )}
      >
        <Icon path={chevronUp} class="h-5 w-5" aria-hidden="true" />
        <span data-testid="upvote-count">{props.ticket.upvote_count}</span>
      </button>
      <Show when={error()}>
        <p role="alert" class="mt-1 w-24 text-center text-xs text-red-700">
          {error()}
        </p>
      </Show>
    </div>
  );
};

export default UpvoteButton;
