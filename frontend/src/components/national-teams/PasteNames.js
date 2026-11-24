import { createSignal, For, Show } from "solid-js";

import {
  Field,
  focusRing,
  input,
  primaryButton,
  secondaryButton
} from "../../committees";
import {
  focusSoon,
  linkClass,
  playerLine,
  PlayerSearchStatus,
  ROLES,
  usePlayerSearch
} from "../../nationalTeams";
import { addSquadMember, pasteSquadNames } from "../../queries";

const lineCount = text => text.split("\n").filter(l => l.trim()).length;
const squash = name =>
  name.split(/\s+/).filter(Boolean).join(" ").toLowerCase();
const EXAMPLE = "Rohan Kumar, 12, Captain\nIshita Rao, 4\nCoach: Meera Nair";

// Add one person: type a name, then pick a Hub player or add the name as typed.
const AddOne = props => {
  const [name, setName] = createSignal("");
  const [role, setRole] = createSignal("Player");
  const [jersey, setJersey] = createSignal("");
  const [error, setError] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const results = usePlayerSearch(name);

  const add = async player => {
    if (busy()) return;
    setError("");
    const typed = player?.full_name ?? name().trim();
    if (props.members.some(m => squash(m.name) === squash(typed))) {
      setError(`${typed} is already in this squad.`);
      return;
    }
    setBusy(true);
    try {
      const added = await addSquadMember({
        slug: props.slug,
        name: player?.full_name ?? name().trim(),
        role: role(),
        jersey: jersey() === "" ? null : Number(jersey()),
        player_id: player?.id ?? null
      });
      setName("");
      setJersey("");
      props.added(added);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      class="mt-3 space-y-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-900/40"
      onSubmit={e => {
        e.preventDefault();
        add();
      }}
    >
      <Field id="add-one-name" label="Person" error={error()}>
        <input
          id="add-one-name"
          autocomplete="off"
          required
          maxlength="150"
          value={name()}
          onInput={e => setName(e.currentTarget.value)}
          class={input}
        />
      </Field>
      <PlayerSearchStatus text={name} results={results} />
      <Show when={name().trim().length >= 3 && results.data?.length}>
        <p class="text-xs text-gray-700 dark:text-gray-300">
          Pick a Hub player, or add the name as typed.
        </p>
      </Show>
      <ul aria-label="Matching players" class="space-y-1">
        <For each={name().trim().length >= 3 ? (results.data ?? []) : []}>
          {player => (
            <li>
              <button
                type="button"
                class={`min-h-[44px] w-full rounded-lg bg-white px-3 text-left text-sm text-gray-900 ring-1 ring-gray-200 hover:bg-gray-100 disabled:opacity-50 dark:bg-gray-800 dark:text-white dark:ring-gray-600 dark:hover:bg-gray-700 ${focusRing}`}
                disabled={busy()}
                onClick={() => add(player)}
              >
                Add {playerLine(player)}
              </button>
            </li>
          )}
        </For>
      </ul>
      <div class="flex gap-2">
        <Field id="add-one-role" label="Role" class="flex-1">
          <select
            id="add-one-role"
            class={input}
            onChange={e => setRole(e.currentTarget.value)}
          >
            <For each={ROLES}>{r => <option value={r}>{r}</option>}</For>
          </select>
        </Field>
        <Field id="add-one-jersey" label="Jersey" class="w-24">
          <input
            id="add-one-jersey"
            type="number"
            min="1"
            max="99"
            value={jersey()}
            onInput={e => setJersey(e.currentTarget.value)}
            class={input}
          />
        </Field>
      </div>
      <button
        type="submit"
        class={`${secondaryButton} w-full`}
        disabled={busy()}
      >
        {name().trim() ? `Add “${name().trim()}” as typed` : "Add as typed"}
      </button>
    </form>
  );
};

// Paste a list of names, one per line. What could not be read stays in the box.
const PasteNames = props => {
  const [text, setText] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");
  const [result, setResult] = createSignal(null);
  const [single, setSingle] = createSignal(false);
  const [note, setNote] = createSignal("");

  const run = async e => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const done = await pasteSquadNames({ slug: props.slug, text: text() });
      setResult(done);
      setText(done.invalid.map(i => i.line).join("\n"));
      if (done.added.length) props.showAll();
      await props.refresh();
      focusSoon("paste-names");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="paste-heading">
      <h2
        id="paste-heading"
        class="mb-3 scroll-mt-28 text-xl font-semibold text-gray-900 dark:text-white"
      >
        Add people
      </h2>
      <form onSubmit={run} class="space-y-3">
        <Field id="paste-names" label="Names, one per line" error={error()}>
          <textarea
            id="paste-names"
            rows="6"
            placeholder={EXAMPLE}
            aria-describedby="paste-help"
            value={text()}
            onInput={e => setText(e.currentTarget.value)}
            class={`${input} py-2 font-mono`}
          />
          <p
            id="paste-help"
            class="mt-1 text-sm text-gray-600 dark:text-gray-300"
          >
            After a comma add the jersey number, then the role. Start a line
            with “Coach:” or “Manager:” to set the role.
          </p>
        </Field>
        <button
          type="submit"
          class={`${primaryButton} w-full`}
          disabled={busy() || !lineCount(text())}
        >
          {busy()
            ? "Adding…"
            : lineCount(text())
              ? `Add ${lineCount(text())} ${lineCount(text()) === 1 ? "person" : "people"}`
              : "Paste names above"}
        </button>
      </form>
      <div aria-live="polite" class="mt-3">
        <Show when={result()}>
          {r => (
            <div class="space-y-3 text-sm text-gray-900 dark:text-white">
              <p class="font-medium">
                Added {r().added.length}{" "}
                {r().added.length === 1 ? "person" : "people"}.
                <Show when={r().added.length}> Check the list above.</Show>
              </p>
              <Show when={r().already_in_squad.length}>
                <p>Already in the squad: {r().already_in_squad.join(", ")}</p>
              </Show>
              <Show when={r().invalid.length}>
                <div class="rounded-lg bg-red-50 p-3 dark:bg-red-900/20">
                  <p class="font-medium text-red-900 dark:text-red-200">
                    {r().invalid.length === 1
                      ? "1 line could not be read. It stays in the box so you can fix it."
                      : `${r().invalid.length} lines could not be read. They stay in the box so you can fix them.`}
                  </p>
                  <ul class="mt-1 space-y-1">
                    <For each={r().invalid}>
                      {item => (
                        <li>
                          <code class="font-mono">{item.line}</code>
                          {" — "}
                          {item.reason}
                        </li>
                      )}
                    </For>
                  </ul>
                </div>
              </Show>
            </div>
          )}
        </Show>
      </div>
      <button
        type="button"
        class={`mt-2 ${linkClass}`}
        aria-expanded={single()}
        onClick={() => setSingle(!single())}
      >
        Or add one person
      </button>
      <Show when={single()}>
        <AddOne
          slug={props.slug}
          members={props.members}
          added={member => {
            setNote(`Added ${member.name}.`);
            props.showAll();
            props.refresh();
          }}
        />
      </Show>
      <p role="status" class="mt-2 text-sm text-green-800 dark:text-green-300">
        {note()}
      </p>
    </section>
  );
};

export default PasteNames;
