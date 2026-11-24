import { A } from "@solidjs/router";
import {
  createSignal,
  createUniqueId,
  For,
  onMount,
  Show,
  untrack
} from "solid-js";

import {
  Field,
  focusRing,
  initials,
  input,
  primaryButton,
  secondaryButton
} from "../../committees";
import {
  dangerOutline,
  memberState,
  playerLine,
  PlayerSearchStatus,
  ROLES,
  usePlayerSearch
} from "../../nationalTeams";

const small = `inline-flex min-h-[44px] items-center justify-center rounded-lg px-3 py-2 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50 ${focusRing}`;
const outline = `${small} border border-gray-300 bg-white text-gray-900 hover:bg-gray-100 dark:border-gray-600 dark:bg-gray-800 dark:text-white dark:hover:bg-gray-700`;
const solid = `${small} bg-blue-700 text-white hover:bg-blue-800`;
const choice = `${small} border border-amber-300 bg-white text-left text-gray-900 hover:bg-amber-50 dark:border-amber-700 dark:bg-gray-800 dark:text-white dark:hover:bg-gray-700`;

const TONE = {
  linked: "",
  name_only: "",
  confirm: "bg-amber-50/60 dark:bg-amber-900/10",
  pick: "bg-amber-50/60 dark:bg-amber-900/10",
  none: "bg-red-50/60 dark:bg-red-900/10"
};
const BADGE = {
  linked: "bg-gray-200 text-gray-900 dark:bg-gray-600 dark:text-white",
  name_only: "bg-gray-200 text-gray-900 dark:bg-gray-600 dark:text-white",
  confirm:
    "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200",
  pick: "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200",
  none: "bg-red-100 text-red-900 dark:bg-red-900/40 dark:text-red-200"
};

// Says which person a button is for, to screen readers only.
const Who = props => <span class="sr-only"> for {props.name}</span>;

// Search the Hub's players: at least 3 letters, then pick one.
const PlayerSearch = props => {
  const [text, setText] = createSignal("");
  const results = usePlayerSearch(text);
  let box;
  onMount(() => box.focus());
  return (
    <div class="w-full space-y-1">
      <input
        ref={box}
        type="search"
        autocomplete="off"
        placeholder="Search Hub players by name"
        aria-label={`Find a Hub player for ${props.name}`}
        value={text()}
        onInput={e => setText(e.currentTarget.value)}
        class={input}
      />
      <PlayerSearchStatus text={text} results={results} />
      <ul aria-label="Matching players" class="space-y-1">
        <For each={text().trim().length >= 3 ? (results.data ?? []) : []}>
          {player => (
            <li>
              <button
                type="button"
                class={`${outline} w-full !justify-start text-left`}
                disabled={props.busy}
                onClick={() => props.pick(player)}
              >
                {playerLine(player)}
                <Who name={props.name} />
              </button>
            </li>
          )}
        </For>
      </ul>
    </div>
  );
};

// Name, role and jersey, plus the less common actions.
const EditPanel = props => {
  const m = () => props.member;
  const uid = createUniqueId();
  const first = untrack(() => props.member);
  const [name, setName] = createSignal(first.name);
  const [role, setRole] = createSignal(first.role);
  const [jersey, setJersey] = createSignal(first.jersey ?? "");
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");
  const [removeError, setRemoveError] = createSignal("");
  const id = key => `${key}-${uid}`;
  let nameBox;
  onMount(() => nameBox.focus());

  const submit = async e => {
    e.preventDefault();
    if (busy()) return;
    setError("");
    setBusy(true);
    try {
      await props.save({
        name: name().trim(),
        role: role(),
        jersey: jersey() === "" ? null : Number(jersey())
      });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      class="grid w-full gap-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-900/40 sm:grid-cols-[1fr_10rem_6rem]"
      onSubmit={submit}
    >
      <Field id={id("name")} label="Name">
        <input
          ref={nameBox}
          id={id("name")}
          required
          maxlength="150"
          value={name()}
          onInput={e => setName(e.currentTarget.value)}
          class={input}
        />
      </Field>
      <Field id={id("role")} label="Role">
        <select
          id={id("role")}
          class={input}
          onChange={e => setRole(e.currentTarget.value)}
        >
          <For each={ROLES}>
            {r => (
              <option value={r} selected={r === role()}>
                {r}
              </option>
            )}
          </For>
        </select>
      </Field>
      <Field id={id("jersey")} label="Jersey">
        <input
          id={id("jersey")}
          type="number"
          min="1"
          max="99"
          value={jersey()}
          onInput={e => setJersey(e.currentTarget.value)}
          class={input}
        />
      </Field>
      <Show when={error() || removeError()}>
        <p
          role="alert"
          class="text-sm text-red-700 dark:text-red-400 sm:col-span-3"
        >
          {error() || removeError()}
        </p>
      </Show>
      <div class="flex flex-wrap justify-end gap-2 sm:col-span-3">
        <button
          type="button"
          class={`${dangerOutline} mr-auto`}
          onClick={() => {
            setRemoveError("");
            props.remove(setRemoveError);
          }}
        >
          Remove from squad
        </button>
        <Show when={memberState(m()) === "linked"}>
          <button type="button" class={outline} onClick={() => props.relink()}>
            Link a different player
          </button>
        </Show>
        <button
          type="button"
          class={secondaryButton}
          onClick={() => props.close()}
        >
          Cancel
        </button>
        <button type="submit" class={primaryButton} disabled={busy()}>
          {busy() ? "Saving…" : "Save"}
        </button>
      </div>
    </form>
  );
};

const elsewhere = m => `Looking for another player for ${m.name}.`;
const searching = m => `Looking for a player for ${m.name}.`;
const nameOnly = m => `${m.name} kept as a name only.`;

const link = (member, player) => [
  { player_id: player.id },
  `Linked ${member.name} to ${playerLine(player)}.`
];
const status = (member, value, message) => [{ status: value }, message(member)];

// One person in a squad. `act(data, message)` saves a change to them and
// moves on; `edit(data)` saves details; `remove(report)` asks before deleting.
const MemberRow = props => {
  const m = () => props.member;
  const state = () => memberState(m());
  const [open, setOpen] = createSignal(false);
  const [finding, setFinding] = createSignal(false);
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");
  let toggle;
  const attempt = async (run, ...args) => {
    if (busy()) return;
    setError("");
    setBusy(true);
    try {
      await run(...args);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const closePanel = () => {
    setOpen(false);
    toggle?.focus();
  };
  const detail = () =>
    [
      m().role === "Player" ? "" : m().role,
      m().jersey == null ? "" : `#${m().jersey}`
    ]
      .filter(Boolean)
      .join(" · ");
  const chooseNone = () =>
    attempt(props.act, ...status(m(), "none", elsewhere));

  return (
    <li
      id={`member-${m().id}`}
      tabindex="-1"
      class={`flex scroll-mt-28 flex-wrap items-center gap-x-3 gap-y-2 py-2 pl-3 pr-16 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-blue-500 sm:pr-3 ${TONE[state()]}`}
    >
      <span
        aria-hidden="true"
        class={`flex h-9 w-9 flex-none items-center justify-center rounded-full text-sm font-semibold ${BADGE[state()]}`}
      >
        {initials(m().name)}
      </span>
      <div class="min-w-0 flex-1">
        <Show
          when={state() === "linked" && m().player.slug}
          fallback={
            <div class="font-medium text-gray-900 dark:text-white">
              {m().name}
              <Show when={state() === "confirm"}>
                <span class="text-xs font-normal text-gray-700 dark:text-gray-300">
                  {" "}
                  (as on WFDF)
                </span>
              </Show>
            </div>
          }
        >
          <A
            href={`/player/${m().player.slug}`}
            class={`rounded font-medium text-gray-900 hover:underline dark:text-white ${focusRing}`}
          >
            {m().name}
          </A>
        </Show>
        <Show when={detail()}>
          <div class="text-xs text-gray-700 dark:text-gray-300">{detail()}</div>
        </Show>
        <Show when={state() === "linked"}>
          <div class="text-xs text-green-800 dark:text-green-300">
            Linked to {m().player.full_name}
          </div>
        </Show>
        <Show when={state() === "name_only"}>
          <div class="text-xs text-gray-700 dark:text-gray-300">
            Name only (not on Hub)
          </div>
        </Show>
        <Show when={state() === "none"}>
          <div class="text-xs text-red-900 dark:text-red-200">No Hub match</div>
        </Show>
        <Show when={error()}>
          <p role="alert" class="text-sm text-red-700 dark:text-red-400">
            {error()}
          </p>
        </Show>
      </div>
      <button
        ref={toggle}
        type="button"
        class={`${outline} min-w-[44px]`}
        title="Edit or remove"
        aria-label={`Edit or remove ${m().name}`}
        aria-expanded={open()}
        onClick={() => setOpen(!open())}
      >
        ⋯
      </button>
      <Show when={props.notice}>
        <p class="flex w-full flex-wrap items-center gap-x-2 text-sm text-green-800 dark:text-green-300">
          {props.notice.message}
          <button
            type="button"
            class={`${outline} !min-h-[44px]`}
            disabled={busy()}
            onClick={() => attempt(props.notice.undo)}
          >
            Undo
            <Who name={m().name} />
          </button>
        </p>
      </Show>
      <Show when={state() === "confirm"}>
        <div class="w-full space-y-2">
          <div class="text-sm text-amber-900 dark:text-amber-200">
            Is this <b>{playerLine(m().candidates[0])}</b>?
          </div>
          <div class="grid grid-cols-2 gap-2">
            <button
              type="button"
              class={solid}
              disabled={busy()}
              onClick={() =>
                attempt(props.act, ...link(m(), m().candidates[0]))
              }
            >
              Yes, that's them
              <Who name={m().name} />
            </button>
            <button
              type="button"
              class={outline}
              disabled={busy()}
              onClick={chooseNone}
            >
              Someone else
              <Who name={m().name} />
            </button>
          </div>
        </div>
      </Show>
      <Show when={state() === "pick"}>
        <div class="w-full space-y-2">
          <div class="text-sm text-amber-900 dark:text-amber-200">
            {m().candidates.length} Hub players match. Pick one:
          </div>
          <div class="flex flex-wrap gap-2">
            <For each={m().candidates}>
              {player => (
                <button
                  type="button"
                  class={`${choice} w-full !justify-start sm:w-auto`}
                  disabled={busy()}
                  onClick={() => attempt(props.act, ...link(m(), player))}
                >
                  {playerLine(player)}
                  <Who name={m().name} />
                </button>
              )}
            </For>
            <button
              type="button"
              class={outline}
              disabled={busy()}
              onClick={chooseNone}
            >
              None of these
              <Who name={m().name} />
            </button>
          </div>
        </div>
      </Show>
      <Show when={state() === "none"}>
        <div class="w-full space-y-2">
          <div class="grid grid-cols-2 gap-2">
            <button
              type="button"
              class={finding() ? solid : outline}
              disabled={busy()}
              aria-expanded={finding()}
              onClick={() => setFinding(!finding())}
            >
              Find on Hub
              <Who name={m().name} />
            </button>
            <button
              type="button"
              class={outline}
              disabled={busy()}
              onClick={() =>
                attempt(props.act, ...status(m(), "name_only", nameOnly))
              }
            >
              Name only
              <Who name={m().name} />
            </button>
          </div>
          <Show when={finding()}>
            <PlayerSearch
              name={m().name}
              busy={busy()}
              pick={player => attempt(props.act, ...link(m(), player))}
            />
          </Show>
        </div>
      </Show>
      <Show when={state() === "name_only"}>
        <div class="w-full">
          <button
            type="button"
            class={outline}
            disabled={busy()}
            onClick={() =>
              attempt(props.act, ...status(m(), "none", searching))
            }
          >
            Find a player
            <Who name={m().name} />
          </button>
        </div>
      </Show>
      <Show when={open()}>
        <EditPanel
          member={m()}
          close={closePanel}
          save={data => props.edit(data).then(closePanel)}
          relink={() => {
            setOpen(false);
            attempt(props.act, ...status(m(), "none", elsewhere));
          }}
          remove={report => props.remove(report)}
        />
      </Show>
    </li>
  );
};

export default MemberRow;
