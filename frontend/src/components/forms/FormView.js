import { useNavigate, useParams, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import DOMPurify from "dompurify";
import { documentText } from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  on,
  onMount,
  Show,
  Suspense,
  Switch,
  untrack
} from "solid-js";
import { createStore } from "solid-js/store";

import { groupSections, nextSectionIndex } from "../../formSections";
import { dayTime, plural } from "../../homeTones";
import { inr } from "../../money";
import {
  fetchForm,
  fetchMyFormResponses,
  submitFormResponse
} from "../../queries";
import { openCheckout } from "../../razorpay";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { fieldClass, fieldLabel, selectClass } from "../../ui";
import { fetchUserData } from "../../utils";
import Error from "../alerts/Error";
import Breadcrumbs from "../Breadcrumbs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import NotFound from "../ui/NotFound";
import PageTitle from "../ui/PageTitle";
import SuccessMoment from "../ui/SuccessMoment";

const FormSkeleton = () => (
  <Loading label="Loading form">
    <Bar class="h-8 w-64 max-w-full" />
    <Bar class="mt-6 h-5 w-full" />
    <Bar class="mt-2 h-5 w-3/4" />
    <Bar class="mt-6 h-48 w-full !rounded-2xl" />
  </Loading>
);

const FormView = () => {
  const params = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const [, { userFetchSuccess, userFetchFailure }] = useStore();

  const [answers, setAnswers] = createStore({});
  const [status, setStatus] = createSignal("");
  const [submitting, setSubmitting] = createSignal(false);
  const [done, setDone] = createSignal(false);
  const [visited, setVisited] = createSignal([0]);
  let heading;

  const formQuery = createQuery(
    () => ["form", params.slug],
    () => fetchForm(params.slug),
    { refetchOnWindowFocus: false }
  );

  const myResponsesQuery = createQuery(
    () => ["form-my-responses", params.slug],
    () => fetchMyFormResponses(params.slug),
    { refetchOnWindowFocus: false }
  );

  const groups = createMemo(() =>
    groupSections(formQuery.data?.sections || [], formQuery.data?.fields || [])
  );
  const current = createMemo(() => {
    const index = groups().findIndex(
      g => g.section.key === searchParams.section
    );
    return visited().includes(index) ? index : visited()[0];
  });
  const next = createMemo(() => nextSectionIndex(groups(), current(), answers));
  const position = () => visited().indexOf(current());
  const total = () => (next() === null ? position() + 1 : groups().length);

  createEffect(() => {
    if (
      groups().length > 1 &&
      searchParams.section &&
      searchParams.section !== groups()[current()].section.key
    ) {
      setSearchParams(
        { section: groups()[visited()[0]].section.key },
        { replace: true }
      );
    }
  });

  createEffect(
    on(
      current,
      () => {
        window.scrollTo(0, 0);
        heading?.focus();
      },
      { defer: true }
    )
  );

  onMount(() => {
    if (!window.Razorpay) {
      console.warn("Razorpay SDK not loaded");
    }
  });

  const setValue = (key, value) => setAnswers(key, value);

  const toggleCheckbox = (key, option, checked) => {
    const current = Array.isArray(answers[key]) ? answers[key] : [];
    if (checked) {
      setAnswers(key, [...current, option]);
    } else {
      setAnswers(
        key,
        current.filter(v => v !== option)
      );
    }
  };

  const finishSuccess = () => {
    setStatus("Submitted successfully. Thank you for your response.");
    setDone(true);
    setSubmitting(false);
    myResponsesQuery.refetch();
  };

  const openRazorpay = order =>
    openCheckout(order, {
      onSuccess: () => {
        fetchUserData(userFetchSuccess, userFetchFailure);
        finishSuccess();
      },
      onFailure: message => {
        setStatus(`Error: ${message}`);
        setSubmitting(false);
      },
      onDismiss: () => setSubmitting(false),
      // The payment may have gone through, so Submit stays off.
      onUnconfirmed: setStatus
    });

  const handleSubmit = async e => {
    e.preventDefault();
    if (next() !== null) {
      setVisited([...visited().slice(0, position() + 1), next()]);
      setSearchParams({ section: groups()[next()].section.key });
      return;
    }
    setStatus("");
    setSubmitting(true);
    try {
      const result = await submitFormResponse({
        slug: params.slug,
        answers
      });
      if (result.status === "payment_required" && result.order) {
        openRazorpay(result.order);
      } else {
        finishSuccess();
      }
    } catch (err) {
      setStatus(`Error: ${err.message}`);
      setSubmitting(false);
    }
  };

  const renderAnswer = value => {
    const text = Array.isArray(value) ? value.join(", ") : (value ?? "");
    return text === "" ? <span class="text-gray-500">{"\u2014"}</span> : text;
  };

  return (
    <div class="mx-auto max-w-[640px] pb-24">
      <Breadcrumbs
        icon={documentText}
        pageList={[
          { url: "/forms", name: "Forms" },
          { name: formQuery.data?.title || "Form" }
        ]}
      />
      <Suspense fallback={<FormSkeleton />}>
        <Show when={!formQuery.isLoading} fallback={<FormSkeleton />}>
          <Show
            when={formQuery.data}
            fallback={
              <Show
                when={formQuery.error?.status !== 404}
                fallback={
                  <NotFound
                    title="Form not found."
                    action={<Button href="/forms">Browse forms</Button>}
                  />
                }
              >
                <Error text="Couldn't load this form. Please try again." />
              </Show>
            }
          >
            <PageTitle
              title={formQuery.data.title}
              actions={
                <Show when={formQuery.data.can_manage}>
                  <Button
                    variant="ghost"
                    size="sm"
                    href={`/forms/${params.slug}/edit`}
                  >
                    Edit
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    href={`/forms/${params.slug}/responses`}
                  >
                    Responses
                  </Button>
                </Show>
              }
            />
            <Show when={formQuery.data.description}>
              <div
                class="prose prose-sm -mt-2 mb-4 max-w-none whitespace-pre-line text-gray-700 [&_a]:font-semibold [&_a]:text-field-indigo-500 [&_a]:underline [&_table]:block [&_table]:overflow-x-auto"
                // eslint-disable-next-line solid/no-innerhtml
                innerHTML={DOMPurify.sanitize(formQuery.data.description)}
              />
            </Show>

            <Show when={myResponsesQuery.data?.length}>
              <Card class="mb-4 bg-field-indigo-50 text-sm text-field-indigo-700">
                <p>
                  You've submitted this form{" "}
                  {plural(
                    myResponsesQuery.data.length,
                    "once",
                    `${myResponsesQuery.data.length} times`
                  )}
                  .
                </p>
                <details class="mt-2">
                  <summary class="min-h-[44px] cursor-pointer py-2 font-semibold">
                    View your responses
                  </summary>
                  <For each={myResponsesQuery.data}>
                    {resp => (
                      <div class="mt-2 border-t border-gray-200 pt-2 text-gray-700">
                        <p class="text-xs text-gray-600">
                          {dayTime(resp.submitted_at)}
                        </p>
                        <For each={formQuery.data.fields}>
                          {field => (
                            <p>
                              <span class="font-semibold text-gray-900">
                                {field.label}:
                              </span>{" "}
                              {renderAnswer(resp.answers[field.key])}
                            </p>
                          )}
                        </For>
                      </div>
                    )}
                  </For>
                </details>
              </Card>
            </Show>

            <Show
              when={formQuery.data.is_active}
              fallback={
                <Card class="bg-gray-50 text-sm text-gray-700">
                  This form is no longer accepting responses.
                </Card>
              }
            >
              <Show
                when={!done()}
                fallback={<SuccessMoment text={status()} celebrate />}
              >
                <Card as="form" class="space-y-5" onSubmit={handleSubmit}>
                  <Show when={groups().length > 1}>
                    <div>
                      <div
                        ref={heading}
                        tabindex="-1"
                        class="focus:outline-none"
                      >
                        <p class="text-sm font-bold text-field-indigo-500">
                          Section {position() + 1} of {total()}
                        </p>
                        <div
                          class="mt-2 h-1.5 overflow-hidden rounded-full bg-gray-100"
                          aria-hidden="true"
                        >
                          <div
                            class="h-full origin-left rounded-full bg-field-indigo-500 transition-transform duration-300 ease-out"
                            style={{
                              transform: `scaleX(${(position() + 1) / total()})`
                            }}
                          />
                        </div>
                        <Show when={groups()[current()].section.title}>
                          <h2 class="mt-3 font-display text-xl font-bold text-gray-900">
                            {groups()[current()].section.title}
                          </h2>
                        </Show>
                      </div>
                      <p class="mt-1 whitespace-pre-line text-sm text-gray-600">
                        {groups()[current()].section.description}
                      </p>
                    </div>
                  </Show>
                  <For each={groups()[current()].fields}>
                    {field => (
                      <div>
                        <label class={fieldLabel} for={field.key}>
                          {field.label}
                          <Show when={field.required}>
                            <span class="ml-1 text-red-700">*</span>
                          </Show>
                        </label>
                        <Switch>
                          <Match when={field.type === "textarea"}>
                            <textarea
                              id={field.key}
                              required={field.required}
                              class={fieldClass}
                              rows="4"
                              value={answers[field.key] || ""}
                              onInput={e => setValue(field.key, e.target.value)}
                            />
                          </Match>
                          <Match when={field.type === "dropdown"}>
                            <select
                              id={field.key}
                              required={field.required}
                              class={selectClass}
                              onChange={e =>
                                setValue(field.key, e.target.value)
                              }
                            >
                              <option value="">Select...</option>
                              <For each={field.options}>
                                {opt => (
                                  <option
                                    value={opt}
                                    selected={answers[field.key] === opt}
                                  >
                                    {opt}
                                  </option>
                                )}
                              </For>
                            </select>
                          </Match>
                          <Match when={field.type === "radio"}>
                            <div class="space-y-1">
                              <For each={field.options}>
                                {opt => (
                                  <label class="flex min-h-[44px] items-center gap-2 text-sm text-gray-900">
                                    <input
                                      class="h-5 w-5 accent-field-indigo-500"
                                      type="radio"
                                      name={field.key}
                                      value={opt}
                                      required={field.required}
                                      checked={answers[field.key] === opt}
                                      onChange={() => setValue(field.key, opt)}
                                    />
                                    {opt}
                                  </label>
                                )}
                              </For>
                            </div>
                          </Match>
                          <Match when={field.type === "checkbox"}>
                            <div class="space-y-1">
                              <For each={field.options}>
                                {opt => (
                                  <label class="flex min-h-[44px] items-center gap-2 text-sm text-gray-900">
                                    <input
                                      class="h-5 w-5 accent-field-indigo-500"
                                      type="checkbox"
                                      value={opt}
                                      checked={(
                                        answers[field.key] || []
                                      ).includes(opt)}
                                      onChange={e =>
                                        toggleCheckbox(
                                          field.key,
                                          opt,
                                          e.target.checked
                                        )
                                      }
                                    />
                                    {opt}
                                  </label>
                                )}
                              </For>
                            </div>
                          </Match>
                          <Match when={true}>
                            <input
                              id={field.key}
                              type={
                                field.type === "number"
                                  ? "number"
                                  : field.type === "email"
                                    ? "email"
                                    : field.type === "date"
                                      ? "date"
                                      : "text"
                              }
                              required={field.required}
                              value={untrack(() => answers[field.key]) || ""}
                              class={fieldClass}
                              onInput={e => setValue(field.key, e.target.value)}
                            />
                          </Match>
                        </Switch>
                      </div>
                    )}
                  </For>

                  <Show when={status() && !done()}>
                    <p role="alert" class="text-sm font-semibold text-red-700">
                      {status()}
                    </p>
                  </Show>

                  <div class="flex items-center justify-between gap-3">
                    <Show when={position() > 0} fallback={<span />}>
                      <Button variant="ghost" onClick={() => navigate(-1)}>
                        Back
                      </Button>
                    </Show>
                    <Button type="submit" disabled={submitting()}>
                      <Show when={next() === null} fallback="Next">
                        <Show
                          when={formQuery.data.payment_amount}
                          fallback={submitting() ? "Submitting..." : "Submit"}
                        >
                          {submitting()
                            ? "Processing..."
                            : `Pay ${inr(formQuery.data.payment_amount)} & Submit`}
                        </Show>
                      </Show>
                    </Button>
                  </div>
                </Card>
              </Show>
            </Show>
          </Show>
        </Show>
      </Suspense>
    </div>
  );
};

export default FormView;
