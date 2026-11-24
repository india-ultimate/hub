import { createQuery } from "@tanstack/solid-query";
import { createEffect, createSignal, For, onCleanup, Show } from "solid-js";

import { focusRing, input, secondaryButton } from "./committees";
import { searchManagePlayers } from "./queries";

const MEDALS = { 1: "Gold", 2: "Silver", 3: "Bronze" };

export const placingLabel = placing => {
  if (!placing) return "";
  if (MEDALS[placing]) return MEDALS[placing];
  const lastTwo = placing % 100;
  const suffix =
    lastTwo >= 11 && lastTwo <= 13
      ? "th"
      : ({ 1: "st", 2: "nd", 3: "rd" }[placing % 10] ?? "th");
  return `${placing}${suffix}`;
};

// Don't wait out retries on a squad that is not there.
export const retryUnlessMissing = (count, error) =>
  error?.status !== 404 && count < 3;

// "Gold medal", "Finished 14th"
export const placingText = placing =>
  !placing
    ? ""
    : placing <= 3
      ? `${MEDALS[placing]} medal`
      : `Finished ${placingLabel(placing)}`;

export const linkClass = `inline-flex min-h-[44px] items-center rounded text-sm font-medium text-blue-700 underline dark:text-blue-300 ${focusRing}`;

export const dangerOutline = `${secondaryButton} !border-red-300 !text-red-700 hover:!bg-red-50 dark:!border-red-700 dark:!text-red-300 dark:hover:!bg-red-900/20`;

// Move focus to an element once the page has drawn it.
export const focusSoon = id =>
  setTimeout(() => document.getElementById(id)?.focus());

export const monthYear = date =>
  new Date(`${date}T00:00:00`).toLocaleDateString("en-IN", {
    month: "short",
    year: "numeric"
  });

export const eventLine = event =>
  [event.location, monthYear(event.start_date)].filter(Boolean).join(" · ");

export const chip =
  "inline-flex items-center rounded-full bg-gray-100 px-2.5 py-1 text-xs font-medium text-gray-800 dark:bg-gray-700 dark:text-gray-200";

export const placingClass = placing =>
  ({
    1: "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200",
    2: "bg-slate-200 text-slate-900 dark:bg-slate-600/50 dark:text-slate-100",
    3: "bg-orange-100 text-orange-900 dark:bg-orange-900/40 dark:text-orange-200"
  })[placing] ??
  "bg-gray-100 text-gray-800 dark:bg-gray-700 dark:text-gray-200";

export const ROLES = [
  "Player",
  "Captain",
  "Spirit Captain",
  "Coach",
  "Assistant Coach",
  "Manager",
  "Physio"
];
export const DIVISIONS = ["Mixed", "Open", "Women's"];
export const AGES = [
  "Open",
  "U17",
  "U20",
  "U24",
  "Masters",
  "Grand Masters",
  "Great Grand Masters"
];
export const SURFACES = ["Grass", "Beach", "Indoor"];

// A linked member whose player is gone, or a suggestion with nobody to
// suggest, needs a player.
export const memberState = member => {
  if (member.status === "linked" && !member.player) return "none";
  if (["confirm", "pick"].includes(member.status) && !member.candidates.length)
    return "none";
  return member.status;
};

export const needsWork = member =>
  ["confirm", "pick", "none"].includes(memberState(member));

const plural = (n, one, many) => (n === 1 ? one : many);

export const DOT = {
  linked: "bg-green-600",
  confirm: "bg-amber-500",
  pick: "bg-amber-500",
  none: "bg-red-600",
  name_only: "bg-gray-500"
};

// One words-and-colour entry per state that has people:
// [{ state: "confirm", text: "1 to confirm" }]
export const stateCounts = counts =>
  [
    ["linked", n => `${n} linked`],
    ["confirm", n => `${n} to confirm`],
    ["pick", n => `${n} to pick`],
    ["none", n => `${n} no match`],
    ["name_only", n => `${n} name only`]
  ]
    .filter(([state]) => counts[state] > 0)
    .map(([state, text]) => ({ state, text: text(counts[state]) }));

export const countStates = members => {
  const counts = {};
  members.forEach(m => {
    counts[memberState(m)] = (counts[memberState(m)] ?? 0) + 1;
  });
  return counts;
};

export const peopleText = n => `${n} ${plural(n, "person", "people")}`;

export const playerLine = player =>
  [
    player.full_name,
    [player.city, player.state].filter(Boolean).join(", "),
    `born ${player.birth_year}`
  ]
    .filter(Boolean)
    .join(" · ");

export const Select = props => (
  <select
    id={props.id}
    class={input}
    onChange={e => props.onChange(e.currentTarget.value)}
  >
    <Show when={props.all}>
      <option value="">{props.all}</option>
    </Show>
    <For each={props.options}>
      {option => (
        <option value={option} selected={String(option) === props.value}>
          {option}
        </option>
      )}
    </For>
  </select>
);

// Runs `props.save(values())` and shows what went wrong beside the buttons.
export const useSubmit = (props, values) => {
  const [error, setError] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const run = async e => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await props.save(values());
      props.done?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return { error, busy, run };
};

// Hub players matching what is typed, from 3 letters, after a short pause.
export const usePlayerSearch = text => {
  const [typed, setTyped] = createSignal("");
  createEffect(() => {
    const value = text().trim();
    const timer = setTimeout(() => setTyped(value), 250);
    onCleanup(() => clearTimeout(timer));
  });
  return createQuery(
    () => ["manage-players", typed()],
    () => searchManagePlayers(typed()),
    {
      get enabled() {
        return typed().length >= 3;
      },
      keepPreviousData: true
    }
  );
};

// The hint, error and empty message under a player search box.
export const PlayerSearchStatus = props => {
  const length = () => props.text().trim().length;
  const settled = () =>
    length() >= 3 && props.results.isSuccess && !props.results.isFetching;
  return (
    <>
      <Show when={length() > 0 && length() < 3}>
        <p class="text-xs text-gray-700 dark:text-gray-300">
          Keep typing (3 letters)
        </p>
      </Show>
      <Show when={length() >= 3 && props.results.isError}>
        <p role="alert" class="text-sm text-red-700 dark:text-red-400">
          Couldn't search players. Please try again.
        </p>
      </Show>
      <p role="status" class="text-xs text-gray-700 dark:text-gray-300">
        <Show when={settled()}>
          {props.results.data.length
            ? `${props.results.data.length} Hub ${plural(props.results.data.length, "player", "players")} found`
            : "No Hub players match."}
        </Show>
      </p>
    </>
  );
};
