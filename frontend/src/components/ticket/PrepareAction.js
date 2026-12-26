import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import {
  createEffect,
  createSignal,
  createUniqueId,
  For,
  Match,
  onCleanup,
  Show,
  Switch
} from "solid-js";
import { createStore, reconcile } from "solid-js/store";

import {
  editTicketAction,
  fetchActionKinds,
  lookupActionField,
  prepareTicketAction
} from "../../queries";
import {
  describedBy,
  fieldClass,
  fieldProblem,
  focusRing,
  selectClass
} from "../../ui";
import { errorText } from "../../utils";
import Label from "../ui/BusyLabel";
import Button from "../ui/Button";
import FormField from "../ui/FormField";
import LoadError from "../ui/LoadError";

// Kinds picked from a search list: their value is a row's id.
const PICKED = new Set([
  "event",
  "team",
  "player",
  "registration",
  "order",
  "service_request",
  "series"
]);
const SEARCH_MS = 300;

// A searchable list of rows of one kind. A combobox: arrows move, Enter picks,
// Escape closes. Typing again clears the pick.
const Picker = props => {
  const [text, setText] = createSignal(props.initial ?? "");
  const [q, setQ] = createSignal("");
  const [open, setOpen] = createSignal(false);
  // -1: no option is active until the user moves to one
  const [active, setActive] = createSignal(-1);
  let timer;
  onCleanup(() => clearTimeout(timer));
  const listId = () => `${props.id}-list`;
  const optionId = index => `${props.id}-option-${index}`;

  const results = createQuery(
    () => ["action-lookup", props.field.kind, q(), props.event ?? null],
    () => lookupActionField(props.field.kind, q(), { event: props.event }),
    {
      keepPreviousData: true,
      get enabled() {
        return open();
      }
    }
  );
  const rows = () => results.data ?? [];

  createEffect(() => {
    if (open() && rows()[active()])
      document
        .getElementById(optionId(active()))
        ?.scrollIntoView({ block: "nearest" });
  });

  const type = value => {
    setText(value);
    props.onPick(null);
    setActive(-1);
    setOpen(true);
    clearTimeout(timer);
    timer = setTimeout(() => setQ(value.trim()), SEARCH_MS);
  };
  const pick = row => {
    if (!row) return;
    setText(row.label);
    props.onPick(row.id);
    setOpen(false);
  };
  const onKeyDown = e => {
    const last = rows().length - 1;
    if (e.key === "ArrowDown") {
      if (open()) setActive(Math.min(active() + 1, last));
      else setOpen(true);
    } else if (e.key === "ArrowUp") setActive(Math.max(active() - 1, -1));
    else if (e.key === "Enter" && open()) pick(rows()[active()]);
    else if (e.key === "Escape" && open()) setOpen(false);
    else return;
    e.preventDefault();
  };

  return (
    <div class="relative">
      <input
        id={props.id}
        name={props.field.key}
        type="text"
        role="combobox"
        autocomplete="off"
        aria-autocomplete="list"
        aria-expanded={open()}
        aria-controls={listId()}
        aria-activedescendant={
          open() && rows()[active()] ? optionId(active()) : undefined
        }
        aria-invalid={props.invalid}
        aria-describedby={props.describedBy}
        placeholder="Search by name or id"
        value={text()}
        onInput={e => type(e.currentTarget.value)}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          setOpen(false);
          props.onBlur(text());
        }}
        onKeyDown={onKeyDown}
        class={fieldClass}
      />
      <ul
        id={listId()}
        role="listbox"
        aria-label={`${props.field.label} results`}
        class={clsx(
          "absolute z-10 mt-1 max-h-64 w-full overflow-y-auto rounded-xl border border-gray-200 bg-white p-1 shadow-lg",
          !open() && "hidden"
        )}
      >
        <For each={rows()}>
          {(row, index) => (
            <li
              id={optionId(index())}
              role="option"
              aria-selected={active() === index()}
              onMouseDown={e => e.preventDefault()}
              onClick={() => pick(row)}
              class={clsx(
                "flex min-h-[44px] cursor-pointer items-center rounded-lg px-2 text-sm text-gray-900 [overflow-wrap:anywhere]",
                active() === index() ? "bg-field-indigo-50" : "hover:bg-gray-50"
              )}
            >
              {row.label}
            </li>
          )}
        </For>
        <Show when={!rows().length}>
          <li role="presentation" class="px-2 py-2 text-sm text-gray-600">
            <Show
              when={results.isError}
              fallback={results.isFetching ? "Searching…" : "Nothing matches."}
            >
              {errorText(results.error)}
            </Show>
          </li>
        </Show>
      </ul>
    </div>
  );
};

const PrepareAction = props => {
  const uid = createUniqueId();
  const queryClient = useQueryClient();
  const kinds = createQuery(() => ["action-kinds"], fetchActionKinds, {
    staleTime: Infinity
  });
  const editing = () => Boolean(props.action);
  const [kind, setKind] = createSignal(props.action?.kind ?? "");
  const spec = () => kinds.data?.find(k => k.kind === kind());
  // Editing starts from the card's details as they are
  const [values, setValues] = createStore({ ...(props.action?.params ?? {}) });
  const given = key => props.action?.params?.[key] ?? "";
  const [errors, setErrors] = createStore({});
  const [kindError, setKindError] = createSignal("");
  const fieldId = key => `${uid}-${key}`;
  // Pickers narrow to the event already picked, as a team on its roster.
  const event = () => spec()?.fields.find(field => field.kind === "event")?.key;

  const choose = value => {
    setKind(value);
    setKindError("");
    setValues(reconcile({}));
    setErrors(reconcile({}));
  };

  const save = createMutation({
    mutationFn: params =>
      editing()
        ? editTicketAction(props.ticket.id, props.action.id, params)
        : prepareTicketAction(props.ticket.id, { kind: kind(), params }),
    onSuccess: async () => {
      await queryClient.invalidateQueries(["ticket", String(props.ticket.id)]);
      props.onClose?.(true);
    }
  });

  const pickedProblem = (field, typed) => {
    if (values[field.key] != null) return "";
    if (typed?.trim()) return "Pick one from the list.";
    return field.required ? `${field.label} is needed.` : "";
  };
  const check = (field, el) =>
    setErrors(
      field.key,
      PICKED.has(field.kind)
        ? pickedProblem(field, el.value)
        : fieldProblem(el, field.label)
    );

  let form;
  const submit = e => {
    e.preventDefault();
    if (save.isLoading) return;
    if (!spec()) {
      setKindError("Choose an action.");
      return form.elements.namedItem("kind")?.focus();
    }
    const params = {};
    let first;
    for (const field of spec().fields) {
      const el = form.elements.namedItem(field.key);
      if (field.kind === "bool") {
        params[field.key] = el.checked;
        continue;
      }
      check(field, el);
      const value = PICKED.has(field.kind) ? values[field.key] : el.value;
      if (errors[field.key]) first ??= el;
      else if (value != null && value !== "") params[field.key] = value;
    }
    if (first) first.focus();
    else save.mutate(params);
  };

  return (
    <form
      ref={form}
      novalidate
      onSubmit={submit}
      aria-labelledby={`${uid}-heading`}
      class="space-y-4"
    >
      {/* Focused on opening, so a screen reader starts at the form */}
      <h3
        ref={el => queueMicrotask(() => el.focus())}
        id={`${uid}-heading`}
        tabIndex={-1}
        class={clsx(
          "rounded font-display text-base font-bold text-gray-900",
          focusRing
        )}
      >
        {editing() ? "Edit details" : "Prepare an action"}
      </h3>
      <Switch>
        <Match when={kinds.isError}>
          <LoadError error={kinds.error} onRetry={() => kinds.refetch()} />
        </Match>
        <Match when={kinds.isLoading}>
          <p class="text-sm text-gray-600">Loading…</p>
        </Match>
        <Match when={kinds.data}>
          <Show
            when={!editing()}
            fallback={<p class="text-sm text-gray-900">{spec()?.label}</p>}
          >
            <FormField
              id={`${uid}-kind`}
              label="Action"
              help={spec()?.description}
              error={kindError()}
            >
              <select
                id={`${uid}-kind`}
                name="kind"
                value={kind()}
                aria-invalid={Boolean(kindError())}
                aria-describedby={describedBy(
                  `${uid}-kind`,
                  spec()?.description,
                  kindError()
                )}
                onChange={e => choose(e.currentTarget.value)}
                class={selectClass}
              >
                <option value="">Choose an action</option>
                <For each={kinds.data}>
                  {k => <option value={k.kind}>{k.label}</option>}
                </For>
              </select>
            </FormField>
          </Show>

          <For each={spec()?.fields ?? []}>
            {field => {
              const id = fieldId(field.key);
              const error = () => errors[field.key];
              const help = PICKED.has(field.kind)
                ? "Type to search, then pick from the list."
                : "";
              return (
                <Switch>
                  <Match when={field.kind === "bool"}>
                    <label
                      for={id}
                      class="flex min-h-[44px] cursor-pointer items-center gap-3 text-sm font-semibold text-gray-900"
                    >
                      <input
                        id={id}
                        name={field.key}
                        type="checkbox"
                        checked={given(field.key) === true}
                        class={clsx(
                          "h-5 w-5 rounded border-gray-500 text-field-indigo-500",
                          focusRing
                        )}
                      />
                      {field.label}
                    </label>
                  </Match>
                  <Match when={true}>
                    <FormField
                      id={id}
                      label={field.label}
                      optional={!field.required}
                      help={help}
                      error={error()}
                    >
                      <Switch
                        fallback={
                          <input
                            id={id}
                            name={field.key}
                            type={
                              { email: "email", date: "date" }[field.kind] ??
                              "text"
                            }
                            value={given(field.key)}
                            required={field.required}
                            aria-invalid={Boolean(error())}
                            aria-describedby={describedBy(id, help, error())}
                            onBlur={e => check(field, e.currentTarget)}
                            class={fieldClass}
                          />
                        }
                      >
                        <Match when={PICKED.has(field.kind)}>
                          <Picker
                            id={id}
                            field={field}
                            initial={props.action?.labels?.[field.key]}
                            event={
                              field.kind === "event"
                                ? undefined
                                : values[event()]
                            }
                            invalid={Boolean(error())}
                            describedBy={describedBy(id, help, error())}
                            onPick={value => setValues(field.key, value)}
                            onBlur={typed =>
                              setErrors(field.key, pickedProblem(field, typed))
                            }
                          />
                        </Match>
                        <Match when={field.kind === "choice"}>
                          <select
                            id={id}
                            name={field.key}
                            value={given(field.key)}
                            required={field.required}
                            aria-invalid={Boolean(error())}
                            aria-describedby={describedBy(id, help, error())}
                            onBlur={e => check(field, e.currentTarget)}
                            class={selectClass}
                          >
                            <option value="">Choose one</option>
                            <For each={field.choices}>
                              {([value, label]) => (
                                <option value={value}>{label}</option>
                              )}
                            </For>
                          </select>
                        </Match>
                      </Switch>
                    </FormField>
                  </Match>
                </Switch>
              );
            }}
          </For>
        </Match>
      </Switch>

      <Show when={save.isError}>
        <p role="alert" class="text-sm font-semibold text-red-700">
          {errorText(save.error)}
        </p>
      </Show>
      <div class="flex flex-wrap gap-2">
        <Button
          type="submit"
          aria-busy={save.isLoading || undefined}
          aria-disabled={save.isLoading || undefined}
        >
          <Label saving={save.isLoading}>
            {editing() ? "Save details" : "Prepare card"}
          </Label>
        </Button>
        <Button variant="ghost" onClick={() => props.onClose?.(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
};

export default PrepareAction;
