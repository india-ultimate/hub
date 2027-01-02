import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import {
  chatBubbleOvalLeftEllipsis,
  lockClosed
} from "solid-heroicons/outline";
import { sparkles } from "solid-heroicons/solid";
import { Show } from "solid-js";

import {
  CategoryChip,
  formatDate,
  PriorityBadge,
  StatusBadge
} from "../../tickets";
import Card from "../ui/Card";
import AssigneeStack from "./AssigneeStack";
import UpvoteButton from "./UpvoteButton";

const AI_MARKERS = {
  trial: "AI trial reply",
  replied: "AI replied",
  needs_help: "AI replied · needs help"
};

/**
 * One ticket in the list. The title's link stretches over the whole row, and
 * the vote pill sits above it, so the row opens the ticket and the pill votes.
 */
const TicketRow = props => (
  <Card as="li" interactive class="relative flex gap-4">
    <div class="relative z-10 shrink-0">
      <UpvoteButton ticket={props.ticket} userId={props.userId} />
    </div>
    <div class="min-w-0 flex-1">
      <A
        href={`/tickets/${props.ticket.id}`}
        class="break-words font-display text-base font-bold text-gray-900 after:absolute after:inset-0 after:rounded-2xl focus:outline-none focus-visible:after:ring-2 focus-visible:after:ring-field-indigo-500 focus-visible:after:ring-offset-2"
      >
        {props.ticket.title}
        <Show when={props.ticket.is_private}>
          <Icon
            path={lockClosed}
            class="ml-1.5 inline h-4 w-4 align-[-2px] text-gray-500"
            aria-hidden="true"
          />
          <span class="sr-only"> (private)</span>
        </Show>
      </A>
      <Show when={props.ticket.triage?.summary}>
        <p class="mt-1 flex items-center gap-1 text-sm text-gray-600">
          <Icon
            path={sparkles}
            class="h-4 w-4 shrink-0 text-field-indigo-700"
            aria-hidden="true"
          />
          <span class="shrink-0 font-semibold text-field-indigo-700">
            AI summary:{" "}
          </span>
          <span class="truncate">{props.ticket.triage.summary}</span>
        </p>
      </Show>
      <div class="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-gray-600">
        <StatusBadge status={props.ticket.status} />
        <Show when={props.ticket.ai_reply_state}>
          <span
            data-ai-reply
            class="inline-flex items-center gap-1 whitespace-nowrap font-semibold text-field-indigo-700"
          >
            <Icon path={sparkles} class="h-4 w-4" aria-hidden="true" />
            {AI_MARKERS[props.ticket.ai_reply_state]}
          </span>
        </Show>
        <Show when={["HIG", "URG"].includes(props.ticket.priority)}>
          <PriorityBadge priority={props.ticket.priority} />
        </Show>
        <CategoryChip category={props.ticket.category_name} />
        <span class="whitespace-nowrap">
          {props.ticket.created_by.first_name}
        </span>
        <time class="whitespace-nowrap" datetime={props.ticket.created_at}>
          {formatDate(props.ticket.created_at)}
        </time>
        <span class="inline-flex items-center gap-1 whitespace-nowrap">
          <Icon
            path={chatBubbleOvalLeftEllipsis}
            class="h-4 w-4"
            aria-hidden="true"
          />
          <span class="sr-only">Replies:</span>
          {props.ticket.message_count}
        </span>
        <AssigneeStack assignees={props.ticket.assignees} />
        <Show when={props.isStaff}>
          <span class="whitespace-nowrap">#{props.ticket.id}</span>
        </Show>
      </div>
    </div>
  </Card>
);

export default TicketRow;
