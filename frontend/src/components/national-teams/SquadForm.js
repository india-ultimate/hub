import { createSignal, Show, untrack } from "solid-js";

import { Field, input, primaryButton, secondaryButton } from "../../committees";
import { AGES, DIVISIONS, Select, useSubmit } from "../../nationalTeams";

// A squad's division, age and placing.
const SquadForm = props => {
  const s = untrack(() => props.squad) ?? {};
  const [form, setForm] = createSignal({
    division: s.division ?? "Mixed",
    age: s.age ?? "Open",
    placing: s.placing ?? ""
  });
  const set = key => value => setForm(f => ({ ...f, [key]: value }));
  const prefix = untrack(() => props.idPrefix);
  const id = name => `${prefix}-${name}`;
  const { error, busy, run } = useSubmit(props, () => ({
    ...form(),
    placing: form().placing === "" ? null : Number(form().placing)
  }));

  return (
    <form class="grid gap-3 sm:grid-cols-3" onSubmit={run}>
      <Field id={id("division")} label="Division">
        <Select
          id={id("division")}
          options={DIVISIONS}
          value={form().division}
          onChange={set("division")}
        />
      </Field>
      <Field id={id("age")} label="Age">
        <Select
          id={id("age")}
          options={AGES}
          value={form().age}
          onChange={set("age")}
        />
      </Field>
      <Field id={id("placing")} label="Placing (optional)">
        <input
          id={id("placing")}
          type="number"
          min="1"
          max="999"
          value={form().placing}
          onInput={e => set("placing")(e.currentTarget.value)}
          aria-describedby={id("placing-help")}
          class={input}
        />
        <p
          id={id("placing-help")}
          class="mt-1 text-xs text-gray-600 dark:text-gray-300"
        >
          Final rank, 1 is Gold. Leave empty if not known.
        </p>
      </Field>
      <Show when={error()}>
        <p
          role="alert"
          class="text-sm text-red-700 dark:text-red-400 sm:col-span-3"
        >
          {error()}
        </p>
      </Show>
      <div class="flex flex-wrap items-center justify-end gap-2 sm:col-span-3">
        {props.children}
        <button
          type="button"
          class={secondaryButton}
          onClick={() => props.cancel()}
        >
          Cancel
        </button>
        <button type="submit" class={primaryButton} disabled={busy()}>
          {props.label}
        </button>
      </div>
    </form>
  );
};

export default SquadForm;
