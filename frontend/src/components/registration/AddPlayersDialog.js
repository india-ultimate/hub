import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { createSignal, For, onCleanup, Show, Suspense } from "solid-js";

import { inr } from "../../money";
import {
  addRosterEntry,
  fetchRosterCandidates,
  removeRosterEntry
} from "../../queries";
import Error from "../alerts/Error";
import Avatar from "./Avatar";

const ROLE_NAMES = {
  DFLT: "Player",
  CAP: "Captain",
  SCAP: "Spirit captain",
  COACH: "Coach",
  ACOACH: "Assistant coach",
  MNGR: "Manager"
};

const NON_PLAYING = new Set(["COACH", "ACOACH", "MNGR"]);

const HINT_TONE = {
  ready: "text-green-800 dark:text-green-300",
  action: "text-amber-800 dark:text-amber-300",
  waiting: "text-amber-800 dark:text-amber-300",
  blocked: "text-gray-600 dark:text-gray-400",
  limit: "text-gray-600 dark:text-gray-400",
  timing: "text-gray-600 dark:text-gray-400"
};
const btn =
  "inline-flex min-h-[44px] flex-none items-center rounded-xl px-3 text-sm font-bold focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30";

// Yourself, your series roster and past teammates first; search finds
// anyone. Adding takes effect at once, with an undo. Everyone goes on as a
// player; roles are set on the roster before paying. On a series event,
// anyone already on the series roster keeps their series role.
const AddPlayersDialog = props => {
  const [text, setText] = createSignal("");
  const [query, setQuery] = createSignal("");
  const [page, setPage] = createSignal(1);
  const [added, setAdded] = createSignal({}); // id -> the role added in
  const [busy, setBusy] = createSignal(null);
  const [errors, setErrors] = createSignal({}); // id -> message
  let dialog;
  let timer;
  onCleanup(() => clearTimeout(timer));

  const results = createQuery(
    () => ["roster-candidates", props.args, query(), page()],
    () => fetchRosterCandidates({ ...props.args, text: query(), page: page() }),
    {
      keepPreviousData: true,
      // Fresh on each open: the roster may have changed since.
      staleTime: 0,
      get enabled() {
        return props.open;
      }
    }
  );
  const count = () =>
    (results.data?.groups || []).reduce((n, g) => n + g.players.length, 0);

  const act = async (player, undo, mine, role = "DFLT") => {
    setBusy(player.id);
    setErrors(e => ({ ...e, [player.id]: null }));
    try {
      if (undo) await removeRosterEntry({ ...props.args, playerId: player.id });
      else
        await addRosterEntry({
          ...props.args,
          playerId: player.id,
          // No role for a plain Add: it's set on the roster before paying.
          role: player.series_role || role === "DFLT" ? undefined : role
        });
      const placed = player.series_role || role;
      setAdded(a => ({ ...a, [player.id]: !undo && placed }));
      // The control just used is gone; keep keyboard users on this row.
      requestAnimationFrame(() =>
        dialog
          .querySelector(
            `[data-player-id="${player.id}"] ${
              undo ? "[data-add]" : "[data-undo]"
            }`
          )
          ?.focus()
      );
      props.announce(
        !undo
          ? `Added ${player.name}${
              placed !== "DFLT" ? ` as ${ROLE_NAMES[placed].toLowerCase()}` : ""
            }`
          : mine && props.series
            ? "Removed. You're still on the series roster."
            : `Removed ${player.name}`
      );
      props.onChanged();
    } catch (e) {
      const message =
        undo && e.status === 409 ? "Already paid, can't undo" : e.message;
      setErrors(x => ({ ...x, [player.id]: message }));
      requestAnimationFrame(() =>
        dialog
          .querySelector(
            `[data-player-id="${player.id}"] :is([data-add], [data-undo])`
          )
          ?.focus()
      );
    } finally {
      setBusy(null);
    }
  };

  const staffFee = () =>
    props.fees?.nonPlayer ? inr(props.fees.nonPlayer) : "Free";

  const Row = rowProps => {
    const p = () => rowProps.player;
    // Added as a player, the role set on the roster later; as staff only
    // when they can't be added as a player but can be as staff (a Community
    // subscriber adding themselves to a series).
    const role = () => (!p().button && p().staff_button ? "COACH" : "DFLT");
    const button = () => p().button || p().staff_button;
    const verb = () => (button() === "invite" ? "Invite" : "Add");
    const placed = () => p().series_role || role();
    return (
      <li
        data-player-id={p().id}
        class={clsx(
          "flex items-center gap-3 border-t border-gray-100 px-4 py-2 dark:border-gray-700",
          rowProps.class
        )}
      >
        <Avatar name={p().name} photo={p().photo} />
        <div class="min-w-0 flex-1">
          <p class="font-medium text-gray-900 dark:text-white">
            {rowProps.title || p().name}
          </p>
          <Show when={p().email}>
            <p class="truncate text-xs text-gray-600 dark:text-gray-400">
              {p().email}
            </p>
          </Show>
          <p class="text-xs text-gray-600 dark:text-gray-400">
            {p().last_event
              ? `Last: ${p().last_event}${
                  p().events > 1 ? ` · ${p().events} events` : ""
                }`
              : p().city}
          </p>
          <Show when={p().series_role}>
            <p class="text-xs text-gray-600 dark:text-gray-400">
              Series role:{" "}
              <span class="font-semibold text-gray-900 dark:text-white">
                {ROLE_NAMES[p().series_role]}
              </span>
              <Show when={NON_PLAYING.has(p().series_role)}>
                {" · "}
                <span class="whitespace-nowrap">
                  No player spot · {staffFee()}
                </span>
              </Show>
            </p>
          </Show>
          <Show when={p().hint && !added()[p().id]}>
            <p class={clsx("text-xs", HINT_TONE[p().hint.kind])}>
              {p().staff_hint && p().staff_button ? "As player: " : ""}
              {p().hint.text}
            </p>
          </Show>
          <Show when={p().staff_hint && p().staff_button && !added()[p().id]}>
            <p class={clsx("text-xs", HINT_TONE[p().staff_hint.kind])}>
              As coach or manager: {p().staff_hint.text}
            </p>
          </Show>
          <Show when={errors()[p().id]}>
            <p role="alert" class="text-xs text-red-700 dark:text-red-400">
              {errors()[p().id]}
            </p>
          </Show>
        </div>
        <Show
          when={!added()[p().id]}
          fallback={
            <span class="flex flex-none items-center gap-1">
              <span class="rounded-xl bg-green-100 px-2 py-1 text-xs font-semibold text-green-800 dark:bg-green-900 dark:text-green-200">
                ✓ Added
                {added()[p().id] !== "DFLT"
                  ? ` as ${ROLE_NAMES[added()[p().id]]}`
                  : ""}
              </span>
              <button
                type="button"
                class={clsx(btn, "text-field-indigo-700 underline")}
                data-undo
                aria-label={`Undo adding ${p().name}`}
                onClick={() =>
                  busy() !== p().id && act(p(), true, rowProps.mine)
                }
              >
                Undo
              </button>
            </span>
          }
        >
          <Show
            when={p().button || p().staff_button}
            fallback={
              <span class="flex-none rounded-xl bg-gray-100 px-2 py-1 text-xs font-medium text-gray-600 dark:bg-gray-700 dark:text-gray-300">
                {p().on_list ? "On the list" : "Unavailable"}
              </span>
            }
          >
            <button
              type="button"
              class={clsx(
                btn,
                "min-w-[5rem] justify-center bg-field-indigo-500 text-white hover:bg-field-indigo-700",
                busy() === p().id && "cursor-not-allowed opacity-[0.45]"
              )}
              data-add
              aria-disabled={busy() === p().id ? "true" : undefined}
              aria-label={`${verb()} ${p().name}${
                placed() !== "DFLT"
                  ? ` as ${ROLE_NAMES[placed()].toLowerCase()}`
                  : ""
              }`}
              onClick={() =>
                busy() !== p().id && act(p(), false, rowProps.mine, role())
              }
            >
              {busy() === p().id ? "Adding…" : verb()}
            </button>
          </Show>
        </Show>
      </li>
    );
  };

  const addedCount = () => Object.values(added()).filter(Boolean).length;

  return (
    <dialog
      ref={el => {
        dialog = el;
        props.setRef(el);
      }}
      aria-label="Add to roster"
      class="m-0 h-full max-h-none w-full max-w-none p-0 backdrop:bg-gray-900/60 sm:m-auto sm:h-auto sm:max-h-[85vh] sm:max-w-lg sm:rounded-xl"
      onClose={() => {
        clearTimeout(timer);
        setText("");
        setQuery("");
        setPage(1);
        setAdded({});
        setErrors({});
      }}
    >
      <div class="flex h-full flex-col bg-white text-gray-900 dark:bg-gray-800 dark:text-white">
        <div class="flex items-center justify-between px-4 pt-4">
          <h2 class="text-lg font-bold">Add to roster · {props.teamName}</h2>
          <button
            type="button"
            class="inline-flex h-11 w-11 items-center justify-center rounded-xl text-gray-500 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 dark:text-gray-400 dark:hover:bg-gray-700"
            aria-label="Close"
            onClick={() => dialog.close()}
          >
            ✕
          </button>
        </div>
        <p class="px-4 pt-1 text-sm text-gray-700 dark:text-gray-300">
          Add everyone coming: players, coaches and managers. You'll set each
          person's role on the roster before paying.
        </p>
        <Show when={props.meter?.max_total}>
          <p class="mb-1 px-4 text-xs text-gray-600 dark:text-gray-400">
            {props.meter.total} of {props.meter.max_total} spots
          </p>
        </Show>
        <div class="px-4 py-2">
          <label for="add-players-search" class="sr-only">
            Search anyone by name or email
          </label>
          <input
            id="add-players-search"
            type="search"
            autocomplete="off"
            autofocus
            placeholder="Search anyone by name or email"
            class="block min-h-[44px] w-full rounded-xl border border-gray-300 bg-gray-50 px-3 text-sm text-gray-900 focus:border-field-indigo-500 focus:ring-field-indigo-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400"
            value={text()}
            onInput={e => {
              setText(e.currentTarget.value);
              clearTimeout(timer);
              timer = setTimeout(() => {
                setPage(1);
                setQuery(text().trim());
              }, 250);
            }}
          />
          <p class="sr-only" aria-live="polite">
            <Suspense>
              {results.isSuccess
                ? `${count()} result${count() === 1 ? "" : "s"}`
                : ""}
            </Suspense>
          </p>
        </div>
        <div class="flex-1 overflow-y-auto">
          {/* A first fetch suspends here, never the page around the dialog:
              that would drop the dialog out of the top layer. */}
          <Suspense
            fallback={
              <p class="px-4 py-3 text-sm text-gray-600 dark:text-gray-400">
                Loading…
              </p>
            }
          >
            <Show when={results.data?.me && query().length < 2}>
              <ul
                aria-label="Add myself"
                class="mx-4 mb-2 overflow-hidden rounded-xl border border-field-indigo-500/30 bg-field-indigo-50"
              >
                <Row
                  player={results.data.me}
                  title="Add myself"
                  mine
                  class="border-t-0"
                />
              </ul>
            </Show>
            <For each={results.data?.groups || []}>
              {group => (
                <Show when={group.players.length}>
                  <div class="flex items-center justify-between gap-2 px-4">
                    <h3 class="pb-1 pt-2 text-xs font-bold uppercase tracking-wide text-gray-600 dark:text-gray-400">
                      {group.title} · {group.players.length}
                    </h3>
                    <Show when={group.key === "series"}>
                      <A
                        href={`/series/${props.seriesSlug}/team/${props.args.teamSlug}`}
                        class="inline-flex min-h-[44px] flex-none items-center text-xs font-semibold text-field-indigo-700 underline focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500"
                      >
                        Edit series roster
                      </A>
                    </Show>
                  </div>
                  <Show when={group.key === "series"}>
                    <p class="-mt-2 px-4 pb-1 text-xs text-gray-600 dark:text-gray-400">
                      Roles come from the series roster.
                    </p>
                  </Show>
                  <ul aria-label={group.title}>
                    <For each={group.players}>{p => <Row player={p} />}</For>
                  </ul>
                </Show>
              )}
            </For>
            <Show when={results.isError}>
              <div class="px-4">
                <Error
                  error={results.error}
                  onRetry={() => results.refetch()}
                />
              </div>
            </Show>
            <Show
              when={
                results.isSuccess &&
                !count() &&
                !(results.data?.me && query().length < 2)
              }
            >
              <p class="px-4 py-3 text-sm text-gray-600 dark:text-gray-400">
                {query().length < 2
                  ? "No past teammates. Search by name or email."
                  : "No one found. They need a Hub account before you can add them."}
              </p>
            </Show>
            <Show when={results.data?.has_more}>
              <button
                type="button"
                class={clsx(btn, "mx-4 my-2 text-field-indigo-700")}
                onClick={() => setPage(p => p + 1)}
              >
                Show more
              </button>
            </Show>
          </Suspense>
        </div>
        <div class="flex items-center justify-between border-t border-gray-200 bg-gray-50 px-4 py-3 dark:border-gray-700 dark:bg-gray-900">
          <span class="text-sm text-gray-600 dark:text-gray-400">
            {addedCount()} added
          </span>
          <button
            type="button"
            class={clsx(
              btn,
              "bg-field-indigo-500 text-white hover:bg-field-indigo-700"
            )}
            onClick={() => dialog.close()}
          >
            Done
          </button>
        </div>
      </div>
    </dialog>
  );
};

export default AddPlayersDialog;
