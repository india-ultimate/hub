import { createSignal, untrack } from "solid-js";

import { Field, input, primaryButton, secondaryButton } from "../../committees";
import { Select, SURFACES, useSubmit } from "../../nationalTeams";

const Actions = props => (
  <div class="flex flex-wrap items-center justify-end gap-2 sm:col-span-2">
    {props.children}
    <button
      type="button"
      class={secondaryButton}
      onClick={() => props.onCancel()}
    >
      Cancel
    </button>
    <button type="submit" class={primaryButton} disabled={props.busy}>
      {props.label}
    </button>
  </div>
);

// One event: `event` fills it in for editing. `save` gets the fields.
const EventForm = props => {
  const e = untrack(() => props.event) ?? {};
  const [form, setForm] = createSignal({
    name: e.name ?? "",
    start_date: e.start_date ?? "",
    end_date: e.end_date ?? "",
    location: e.location ?? "",
    surface: e.surface ?? "Grass",
    wfdf_url: e.wfdf_url ?? ""
  });
  const set = key => value => setForm(f => ({ ...f, [key]: value }));
  const text = key => event => set(key)(event.currentTarget.value);
  const prefix = untrack(() => props.idPrefix);
  const id = name => `${prefix}-${name}`;
  const { error, busy, run } = useSubmit(props, () => ({
    ...form(),
    end_date: form().end_date || null,
    wfdf_url: form().wfdf_url.trim() || null
  }));

  return (
    <form class="grid gap-3 sm:grid-cols-2" onSubmit={run}>
      <Field id={id("name")} label="Event name" error={error()}>
        <input
          id={id("name")}
          required
          maxlength="100"
          value={form().name}
          onInput={text("name")}
          class={input}
        />
      </Field>
      <Field id={id("location")} label="Location">
        <input
          id={id("location")}
          maxlength="200"
          value={form().location}
          onInput={text("location")}
          class={input}
        />
      </Field>
      <Field id={id("start")} label="Starts">
        <input
          id={id("start")}
          type="date"
          required
          value={form().start_date}
          onInput={text("start_date")}
          class={input}
        />
      </Field>
      <Field id={id("end")} label="Ends (optional)">
        <input
          id={id("end")}
          type="date"
          value={form().end_date}
          onInput={text("end_date")}
          class={input}
        />
      </Field>
      <Field id={id("surface")} label="Surface">
        <Select
          id={id("surface")}
          options={SURFACES}
          value={form().surface}
          onChange={set("surface")}
        />
      </Field>
      <Field id={id("wfdf")} label="WFDF results link (optional)">
        <input
          id={id("wfdf")}
          type="url"
          value={form().wfdf_url}
          onInput={text("wfdf_url")}
          class={input}
        />
      </Field>
      <Actions label={props.label} busy={busy()} onCancel={props.cancel}>
        {props.children}
      </Actions>
    </form>
  );
};

export default EventForm;
