import {
  createForm,
  getValue,
  required,
  reset,
  setValue
} from "@modular-forms/solid";
import { A, useNavigate } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import {
  chatBubbleOvalLeftEllipsis,
  lockClosed
} from "solid-heroicons/outline";
import {
  createEffect,
  createSignal,
  For,
  Index,
  on,
  onCleanup,
  Show,
  untrack
} from "solid-js";

import {
  createTicket,
  fetchAiEnabled,
  fetchComposeHelp,
  fetchTicketCategories,
  fetchTickets,
  fetchUser,
  markSuggestionUsed
} from "../../queries";
import { PRIORITIES, StatusBadge } from "../../tickets";
import { fieldClass, fieldLabel, selectClass } from "../../ui";
import ErrorAlert from "../alerts/Error";
import Breadcrumbs from "../Breadcrumbs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import PageTitle from "../ui/PageTitle";
import AISuggestionCard from "./AISuggestionCard";
import UpvoteButton from "./UpvoteButton";

const input = fieldClass;
const label = fieldLabel;
const fieldError = "mt-1 text-sm font-semibold text-red-700";

const CreateTicket = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [error, setError] = createSignal("");
  const userQuery = createQuery(() => ["me"], fetchUser);
  const categories = createQuery(
    () => ["ticket-categories"],
    fetchTicketCategories
  );

  const [form, { Form, Field }] = createForm({
    initialValues: {
      title: "",
      category: "",
      priority: "MED",
      description: "",
      is_private: false
    },
    validateOn: "touched",
    revalidateOn: "input"
  });

  // Suggestions follow the title, 400ms after typing stops
  const [typed, setTyped] = createSignal("");
  let timer;
  onCleanup(() => clearTimeout(timer));
  createEffect(
    on(
      () => getValue(form, "title") ?? "",
      title => {
        clearTimeout(timer);
        timer = setTimeout(() => setTyped(title.trim()), 400);
      }
    )
  );

  // A private ticket is about you, so a public one won't be the same issue
  const suggesting = () => typed().length >= 5 && !getValue(form, "is_private");

  const suggestionsQuery = createQuery(
    () => ["tickets", "suggestions", typed()],
    () => fetchTickets({ q: typed(), excludePrivate: true, sort: "relevance" }),
    {
      get enabled() {
        return suggesting();
      }
    }
  );

  // Only tickets that matched: a title of filler words ("How do I get") is no
  // search at all, and the API then lists every ticket, newest first
  const suggestions = () =>
    suggesting()
      ? (suggestionsQuery.data?.items ?? [])
          .filter(ticket => ticket.score)
          .slice(0, 3)
      : [];

  // The AI suggestion follows title and description, 1.2s after typing stops
  const [composed, setComposed] = createSignal({ title: "", description: "" });
  let composeTimer;
  onCleanup(() => clearTimeout(composeTimer));
  createEffect(
    on(
      () => [
        getValue(form, "title") ?? "",
        getValue(form, "description") ?? ""
      ],
      ([title, description]) => {
        clearTimeout(composeTimer);
        composeTimer = setTimeout(
          () =>
            setComposed({
              title: title.trim(),
              description: description.trim()
            }),
          1200
        );
      }
    )
  );

  const aiEnabled = createQuery(() => ["ai-enabled"], fetchAiEnabled, {
    staleTime: Infinity
  });

  const composing = () =>
    aiEnabled.data?.enabled &&
    composed().title &&
    composed().description.length >= 30 &&
    !getValue(form, "is_private");

  const composeQuery = createQuery(
    () => ["tickets", "compose", composed().title, composed().description],
    () => fetchComposeHelp({ ...composed(), is_private: false }),
    {
      get enabled() {
        return Boolean(composing());
      },
      staleTime: Infinity,
      retry: false
    }
  );

  const [dismissed, setDismissed] = createSignal("");
  const composeKey = () => `${composed().title}\n${composed().description}`;
  const suggestion = () => {
    const data = composeQuery.data;
    return composing() && data?.available && dismissed() !== composeKey()
      ? data
      : null;
  };

  // Fill the category in once per suggestion, and only while it is empty
  let prefilledFor = null;
  createEffect(() => {
    const data = suggestion();
    if (!data?.category || data.suggestion_id === prefilledFor) return;
    prefilledFor = data.suggestion_id;
    if (!untrack(() => getValue(form, "category"))) {
      setValue(form, "category", data.category);
    }
  });
  const suggestedCategory = () =>
    suggestion()?.category &&
    getValue(form, "category") === suggestion().category;

  const mutation = createMutation({
    mutationFn: createTicket,
    onSuccess: data => {
      queryClient.invalidateQueries(["tickets"]);
      reset(form);
      navigate(`/tickets/${data.id}`);
    },
    onError: e =>
      setError(e.message || "Couldn't create the ticket. Please try again.")
  });

  // Counts as taken only when it was made for this very text and the
  // category is still the suggested one
  const takenSuggestionId = values => {
    const current = suggestion();
    return current &&
      composed().title === values.title.trim() &&
      composed().description === values.description.trim() &&
      values.category === current.category
      ? current.suggestion_id
      : null;
  };

  const submit = values => {
    setError("");
    mutation.mutate({
      ...values,
      category: values.category || null,
      ai_suggestion_id: takenSuggestionId(values)
    });
  };

  const solved = async () => {
    const { suggestion_id, source_ticket_id } = suggestion();
    await markSuggestionUsed(suggestion_id).catch(() => null);
    navigate(`/tickets/${source_ticket_id}`);
  };

  return (
    <div class="mx-auto max-w-[640px]">
      <Breadcrumbs
        icon={chatBubbleOvalLeftEllipsis}
        pageList={[
          { name: "Help tickets", url: "/tickets" },
          { name: "New ticket", url: "" }
        ]}
      />

      <Show when={!userQuery.isLoading && !userQuery.data}>
        <Card>
          <h2 class="font-display text-lg font-bold text-gray-900">
            Sign in to ask for help
          </h2>
          <Button href="/login" class="mt-4">
            Sign in
          </Button>
        </Card>
      </Show>

      <Show when={userQuery.data}>
        <PageTitle
          title="New ticket"
          sub="Ask a question, report a problem or make a request. The right people at India Ultimate will pick it up."
        />
        <Card class="md:p-6">
          <Form onSubmit={submit} class="space-y-6">
            <Field
              name="title"
              validate={required("Please give your ticket a title.")}
            >
              {(field, props) => (
                <div>
                  <label for="title" class={label}>
                    Title{" "}
                    <span class="text-red-700" aria-hidden="true">
                      *
                    </span>
                  </label>
                  <input
                    {...props}
                    id="title"
                    type="text"
                    value={field.value}
                    required
                    aria-invalid={Boolean(field.error)}
                    aria-describedby={field.error ? "title-error" : undefined}
                    placeholder="e.g. Scores not updating on the live page"
                    class={input}
                  />
                  <Show when={field.error}>
                    <p id="title-error" class={fieldError}>
                      {field.error}
                    </p>
                  </Show>
                </div>
              )}
            </Field>

            <Show when={suggestions().length > 0}>
              <section
                id="ticket-suggestions"
                aria-labelledby="suggestions-heading"
                class="rounded-2xl bg-field-indigo-50 p-4"
              >
                <h2
                  id="suggestions-heading"
                  class="font-display text-base font-bold text-field-indigo-700"
                >
                  Has someone already asked?
                </h2>
                <p class="mt-0.5 text-sm text-gray-700">
                  If one of these is your question, upvote it instead of opening
                  a new ticket.
                </p>
                <ul class="mt-3 space-y-2">
                  {/* Index, not For, so a vote doesn't rebuild the row (see TicketList) */}
                  <Index each={suggestions()}>
                    {ticket => (
                      <li class="relative flex items-center gap-3 rounded-xl border border-gray-200 bg-white p-2">
                        <div class="relative z-10">
                          <UpvoteButton
                            ticket={ticket()}
                            userId={userQuery.data.id}
                          />
                        </div>
                        <div class="min-w-0 flex-1">
                          <A
                            href={`/tickets/${ticket().id}`}
                            class="break-words font-semibold text-gray-900 after:absolute after:inset-0 after:rounded-xl hover:underline focus:outline-none focus-visible:after:ring-4 focus-visible:after:ring-field-indigo-500/30"
                          >
                            {ticket().title}
                          </A>
                          <div class="mt-1 flex flex-wrap items-center gap-2 text-xs text-gray-600">
                            <StatusBadge status={ticket().status} />
                            <Show when={ticket().status === "RES"}>
                              <span>See how it was answered</span>
                            </Show>
                          </div>
                        </div>
                      </li>
                    )}
                  </Index>
                </ul>
              </section>
            </Show>

            {/* Each option says whether it's chosen: modular-forms sets the
                select's value before <For> has rendered the options */}
            <div class="grid gap-6 md:grid-cols-2">
              <Field name="category">
                {(field, props) => (
                  <div>
                    <div class="mb-1.5 flex items-center gap-2">
                      <label
                        for="category"
                        class="block text-sm font-semibold text-gray-900"
                      >
                        Category
                      </label>
                      <Show when={suggestedCategory()}>
                        <span
                          id="category-suggested"
                          class="rounded-full bg-field-indigo-50 px-2 py-0.5 text-xs font-semibold text-field-indigo-700"
                        >
                          Suggested
                        </span>
                      </Show>
                    </div>
                    <select
                      {...props}
                      id="category"
                      aria-describedby={
                        suggestedCategory() ? "category-suggested" : undefined
                      }
                      value={field.value}
                      class={selectClass}
                    >
                      <option value="">Choose a category</option>
                      <For each={categories.data}>
                        {category => (
                          <option
                            value={category.key}
                            selected={field.value === category.key}
                          >
                            {category.name}
                          </option>
                        )}
                      </For>
                    </select>
                  </div>
                )}
              </Field>
              <Field name="priority">
                {(field, props) => (
                  <div>
                    <label for="priority" class={label}>
                      Priority
                    </label>
                    <select
                      {...props}
                      id="priority"
                      value={field.value}
                      class={selectClass}
                    >
                      <For each={Object.entries(PRIORITIES)}>
                        {([value, priority]) => (
                          <option
                            value={value}
                            selected={field.value === value}
                          >
                            {priority.label}
                          </option>
                        )}
                      </For>
                    </select>
                  </div>
                )}
              </Field>
            </div>

            <Field
              name="description"
              validate={required("Please describe what you need help with.")}
            >
              {(field, props) => (
                <div>
                  <label for="description" class={label}>
                    Description{" "}
                    <span class="text-red-700" aria-hidden="true">
                      *
                    </span>
                  </label>
                  <textarea
                    {...props}
                    id="description"
                    rows="6"
                    value={field.value}
                    required
                    aria-invalid={Boolean(field.error)}
                    aria-describedby={
                      field.error
                        ? "description-help description-error"
                        : "description-help"
                    }
                    class={input}
                  />
                  <p id="description-help" class="mt-1 text-sm text-gray-600">
                    What happened, where, and what you expected. The more
                    detail, the faster someone can help.
                  </p>
                  <Show when={field.error}>
                    <p id="description-error" class={fieldError}>
                      {field.error}
                    </p>
                  </Show>
                </div>
              )}
            </Field>

            <div aria-live="polite">
              <Show when={suggestion()?.answer}>
                <AISuggestionCard
                  suggestion={suggestion()}
                  onSolved={solved}
                  onDismiss={() => setDismissed(composeKey())}
                />
              </Show>
            </div>

            <Field name="is_private" type="boolean">
              {(field, props) => (
                <label
                  for="is_private"
                  class="flex cursor-pointer items-start justify-between gap-4 rounded-2xl border border-gray-200 p-4 transition-colors duration-150 hover:bg-gray-50 motion-reduce:transition-none"
                >
                  <span>
                    <span class="flex items-center gap-1.5 font-semibold text-gray-900">
                      <Icon
                        path={lockClosed}
                        class="h-5 w-5"
                        aria-hidden="true"
                      />
                      Keep this private
                    </span>
                    <span
                      id="is_private-help"
                      class="mt-1 block text-sm text-gray-600"
                    >
                      Only you and the India Ultimate team can see it. Use this
                      for personal details like phone numbers or payments.
                    </span>
                  </span>
                  <input
                    {...props}
                    id="is_private"
                    type="checkbox"
                    role="switch"
                    checked={field.value}
                    aria-describedby="is_private-help"
                    class="peer sr-only"
                  />
                  <span
                    aria-hidden="true"
                    class="mt-1 inline-flex h-7 w-12 shrink-0 items-center rounded-full bg-gray-500 transition-colors duration-150 peer-checked:bg-field-indigo-500 peer-focus-visible:ring-4 peer-focus-visible:ring-field-indigo-500/30 motion-reduce:transition-none peer-checked:[&>span]:translate-x-6"
                  >
                    <span class="ml-1 inline-block h-5 w-5 rounded-full bg-white shadow transition-transform duration-150 motion-reduce:transition-none" />
                  </span>
                </label>
              )}
            </Field>

            <Show when={error()}>
              <ErrorAlert text={error()} />
            </Show>

            <div class="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
              <Button variant="ghost" href="/tickets">
                Cancel
              </Button>
              <Button
                type="submit"
                id="create-ticket"
                disabled={mutation.isLoading}
              >
                {mutation.isLoading ? "Creating…" : "Create ticket"}
              </Button>
            </div>
          </Form>
        </Card>
      </Show>
    </div>
  );
};

export default CreateTicket;
