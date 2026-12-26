import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { sparkles } from "solid-heroicons/solid";
import { createSignal, createUniqueId, For, Show } from "solid-js";
import { createStore } from "solid-js/store";

import { answerTicketQuestion, fetchUser } from "../../queries";
import { formatDateTime } from "../../tickets";
import { describedBy, fieldClass, fieldProblem, selectClass } from "../../ui";
import { errorText } from "../../utils";
import Label from "../ui/BusyLabel";
import Button from "../ui/Button";
import Card from "../ui/Card";
import FormField from "../ui/FormField";

const QuestionForm = props => {
  const uid = createUniqueId();
  const queryClient = useQueryClient();
  const me = createQuery(() => ["me"], fetchUser);
  const question = () => props.question;
  const asks = () =>
    question().status === "pending" &&
    me.data?.id === props.ticket.created_by.id;
  const [errors, setErrors] = createStore({});
  const [sent, setSent] = createSignal(false);
  const fieldId = key => `${uid}-${key}`;
  let form;

  const send = createMutation({
    mutationFn: answers =>
      answerTicketQuestion(props.ticket.id, question().id, answers),
    onSuccess: () => {
      setSent(true);
      return queryClient.invalidateQueries(["ticket", String(props.ticket.id)]);
    }
  });

  const check = (field, el) =>
    setErrors(field.key, fieldProblem(el, field.label));
  const submit = e => {
    e.preventDefault();
    if (send.isLoading) return;
    const answers = {};
    let first;
    for (const field of question().fields) {
      const el = form.elements.namedItem(field.key);
      check(field, el);
      if (errors[field.key]) first ??= el;
      else if (el.value.trim()) answers[field.key] = el.value.trim();
    }
    if (first) first.focus();
    else send.mutate(answers);
  };

  return (
    <Show when={question().status !== "withdrawn"}>
      <Card
        as="section"
        id={`question-${question().id}`}
        aria-labelledby={`${uid}-heading`}
        class="!border-field-indigo-500/20 !bg-field-indigo-50"
      >
        <h2
          id={`${uid}-heading`}
          class="flex items-center gap-1.5 font-display text-lg font-bold text-field-indigo-700"
        >
          <Icon path={sparkles} class="h-5 w-5 shrink-0" aria-hidden="true" />
          {asks() ? "A few details we need" : "Details asked for"}
        </h2>
        <Show when={question().intro}>
          {/* The agent's words: shown as plain text, never as HTML */}
          <p class="mt-2 whitespace-pre-wrap text-base text-gray-900 [overflow-wrap:anywhere]">
            {question().intro}
          </p>
        </Show>
        <p class="mt-1 text-sm text-gray-600">
          Hub's assistant asks so the team can prepare this. Nothing changes
          until staff check it.
        </p>

        <Show
          when={asks()}
          fallback={
            <dl class="mt-3 grid gap-x-4 gap-y-1 rounded-xl bg-white p-3 text-sm sm:grid-cols-[minmax(0,12rem)_1fr]">
              <For each={question().fields}>
                {field => (
                  <>
                    <dt class="text-gray-600">{field.label}</dt>
                    <dd class="mb-2 text-gray-900 [overflow-wrap:anywhere] sm:mb-0">
                      {question().answers[field.key] ??
                        (question().status === "pending"
                          ? "Not answered yet"
                          : "Left blank")}
                    </dd>
                  </>
                )}
              </For>
            </dl>
          }
        >
          <form ref={form} novalidate onSubmit={submit} class="mt-3 space-y-4">
            <For each={question().fields}>
              {field => {
                const id = fieldId(field.key);
                const control = {
                  id,
                  name: field.key,
                  required: field.required !== false,
                  get "aria-invalid"() {
                    return Boolean(errors[field.key]);
                  },
                  get "aria-describedby"() {
                    return describedBy(id, field.help, errors[field.key]);
                  },
                  onBlur: e => check(field, e.currentTarget)
                };
                return (
                  <FormField
                    id={id}
                    label={field.label}
                    optional={field.required === false}
                    help={field.help}
                    error={errors[field.key]}
                  >
                    <Show
                      when={field.kind === "choice"}
                      fallback={
                        <input
                          {...control}
                          type={
                            { email: "email", date: "date" }[field.kind] ??
                            "text"
                          }
                          autocomplete={
                            field.kind === "email" ? "email" : "off"
                          }
                          class={fieldClass}
                        />
                      }
                    >
                      <select
                        {...control}
                        class={selectClass}
                        onChange={e => check(field, e.currentTarget)}
                      >
                        <option value="">Choose one</option>
                        <For each={field.options ?? []}>
                          {option => <option value={option}>{option}</option>}
                        </For>
                      </select>
                    </Show>
                  </FormField>
                );
              }}
            </For>
            <Show when={send.isError}>
              <p role="alert" class="text-sm font-semibold text-red-700">
                {errorText(send.error)}
              </p>
            </Show>
            <Button
              type="submit"
              aria-busy={send.isLoading || undefined}
              aria-disabled={send.isLoading || undefined}
            >
              <Label saving={send.isLoading}>Send details</Label>
            </Button>
          </form>
        </Show>
        <Show when={question().answered_at && !asks()}>
          <p class="mt-2 text-xs text-gray-600">
            Answered{" "}
            <time datetime={question().answered_at}>
              {formatDateTime(question().answered_at)}
            </time>
          </p>
        </Show>
        {/* Always here, so the thanks is announced when it appears */}
        <p
          role="status"
          class="mt-2 text-sm font-semibold text-field-green-700"
        >
          <Show when={sent()}>Thanks, we're preparing this for staff.</Show>
        </p>
      </Card>
    </Show>
  );
};

export default QuestionForm;
