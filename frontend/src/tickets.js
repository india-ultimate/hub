import clsx from "clsx";
import {
  checkCircle,
  clipboardDocumentList,
  noSymbol,
  questionMarkCircle
} from "solid-heroicons/outline";
import { Show } from "solid-js";

import { dayTime, dayYear, istDay, shortDate } from "./homeTones";
import { chip, chipTone } from "./ui";

export const STATUSES = {
  OPN: {
    label: "Open",
    badge: "bg-field-peacock-50 text-field-peacock-700",
    dot: "bg-field-peacock-500"
  },
  PRG: {
    label: "In progress",
    badge: "bg-field-marigold-50 text-field-marigold-700",
    dot: "bg-field-marigold-500"
  },
  RES: {
    label: "Resolved",
    badge: "bg-field-green-50 text-field-green-700",
    dot: "bg-field-green-500"
  }
};

export const PRIORITIES = {
  LOW: { label: "Low priority", badge: "bg-gray-100 text-gray-700" },
  MED: { label: "Medium priority", badge: "bg-gray-100 text-gray-700" },
  HIG: {
    label: "High priority",
    badge: "bg-field-saffron-50 text-field-saffron-700"
  },
  URG: { label: "Urgent", badge: "bg-red-100 text-red-800" }
};

export const StatusBadge = props => {
  const status = () => STATUSES[props.status];
  return (
    <span class={clsx(chip, status()?.badge ?? chipTone.done)}>
      <span
        class={clsx("h-1.5 w-1.5 rounded-full", status()?.dot ?? "bg-gray-500")}
        aria-hidden="true"
      />
      {status()?.label ?? props.status}
    </span>
  );
};

export const PriorityBadge = props => (
  <span class={clsx(chip, PRIORITIES[props.priority]?.badge)}>
    {PRIORITIES[props.priority]?.label ?? props.priority}
  </span>
);

export const CategoryChip = props => (
  <Show when={props.category}>
    <span class={clsx(chip, "border border-gray-200 bg-white text-gray-700")}>
      {props.category}
    </span>
  </Show>
);

export const fullName = user => `${user.first_name} ${user.last_name}`.trim();

// "3 Oct", or "3 Oct 2025" for another year
export const formatDate = iso =>
  istDay(iso).slice(0, 4) === istDay(new Date()).slice(0, 4)
    ? shortDate(iso)
    : dayYear(iso);

export const formatDateTime = dayTime;

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** What Hub AI and staff did on `ticket`, as one-line events. Built only from
 * what the server already sent this viewer, so it shows no one more. */
export const ticketEvents = (ticket, me) => {
  const asker =
    me?.id === ticket.created_by.id ? "You" : ticket.created_by.first_name;
  const events = [];
  for (const q of ticket.questions) {
    const shown = q.status !== "withdrawn";
    events.push({
      id: `asked-${q.id}`,
      at: q.created_at,
      icon: questionMarkCircle,
      text: `Hub AI asked ${plural(q.fields.length, "question")}`,
      target: shown && `question-${q.id}`,
      link:
        q.status === "pending" && asker === "You" ? "Answer them" : "See them"
    });
    if (q.answered_at)
      events.push({
        id: `answered-${q.id}`,
        at: q.answered_at,
        icon: checkCircle,
        text: `${asker} answered Hub AI's questions`,
        target: shown && `question-${q.id}`,
        link: "See the answers"
      });
  }
  for (const a of ticket.actions) {
    // A run already says so in the conversation: its "Done: …" reply
    if (a.source === "ai")
      events.push({
        id: `card-${a.id}`,
        at: a.created_at,
        icon: clipboardDocumentList,
        text:
          asker === "You"
            ? `Hub AI got a change ready for the team to check: ${a.title}`
            : `Hub AI prepared a card for staff: ${a.title}`,
        target: `action-${a.id}`,
        link: "See it"
      });
    // Only handlers are sent when a card was dismissed
    if (a.dismissed_at)
      events.push({
        id: `dismissed-${a.id}`,
        at: a.dismissed_at,
        icon: noSymbol,
        text: "A card was dismissed",
        target: `action-${a.id}`,
        link: "See it"
      });
  }
  return events;
};
