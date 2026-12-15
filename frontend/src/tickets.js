import clsx from "clsx";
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

export const REPLY_DRAFT_UNAVAILABLE = {
  minor: "AI is off for tickets from under-18 players",
  private: "AI is off for private tickets",
  limit: "You've used today's AI drafts. They reset tomorrow.",
  off: "AI drafting isn't available right now.",
  failed: "Couldn't draft a reply. Try again, or write it yourself."
};
