import { A, useNavigate, useParams, useSearchParams } from "@solidjs/router";
import { createQuery, useQueryClient } from "@tanstack/solid-query";
import DOMPurify from "dompurify";
import { Icon } from "solid-heroicons";
import { clock, documentText, lockClosed } from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  on,
  onCleanup,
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
import { CountdownRing } from "../calendar/art";
import Button from "../ui/Button";
import Card from "../ui/Card";
import NotFound from "../ui/NotFound";
import PageTitle from "../ui/PageTitle";
import SuccessMoment from "../ui/SuccessMoment";
import {
  closedLine,
  closingLine,
  closingState,
  closingTone,
  closingWhen,
  nextWake,
  showsClosedCard
} from "./closing";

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
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [, { userFetchSuccess, userFetchFailure }] = useStore();

  const [answers, setAnswers] = createStore({});
  const [status, setStatus] = createSignal("");
  const [unconfirmed, setUnconfirmed] = createSignal(false);
  const [submitting, setSubmitting] = createSignal(false);
  const [done, setDone] = createSignal(false);
  const [closedMessage, setClosedMessage] = createSignal("");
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

  const [now, setNow] = createSignal(Date.now());
  const closing = () =>
    formQuery.data?.is_open && formQuery.data.closes_at
      ? closingState(formQuery.data.closes_at, now())
      : null;
  const hasClosed = () =>
    formQuery.data?.is_active &&
    formQuery.data.closes_at &&
    (!formQuery.data.is_open ||
      closingState(formQuery.data.closes_at, now()).state === "closed");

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

  createEffect(() => {
    const closesAt = formQuery.data?.closes_at;
    if (!closesAt) return;
    const wait = nextWake(closesAt, now());
    if (wait === null) return;
    const timer = setTimeout(() => setNow(Date.now()), wait);
    onCleanup(() => clearTimeout(timer));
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
    queryClient.invalidateQueries({ queryKey: ["calendar"] });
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
      onUnconfirmed: message => {
        setUnconfirmed(true);
        setStatus(message);
      }
    });

  const handleSubmit = async e => {
    e.preventDefault();
    if (next() !== null) {
      setVisited([...visited().slice(0, position() + 1), next()]);
      setSearchParams({ section: groups()[next()].section.key });
      return;
    }
    setStatus("");
    setUnconfirmed(false);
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
      if (err.body?.closed) {
        setClosedMessage(err.message);
        await formQuery.refetch();
        document.getElementById("form-closed-heading")?.focus();
      } else {
        setStatus(`Error: ${err.message}`);
      }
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

            <Show when={closing() && closing().state !== "closed"}>
              <div
                class={`-mt-2 mb-4 flex items-center justify-between gap-3 rounded-full px-4 py-2 text-sm font-semibold ${closingTone[closing().state]}`}
              >
                <span class="inline-flex items-center gap-2">
                  <Icon path={clock} class="h-4 w-4" aria-hidden="true" />
                  {closingLine(formQuery.data.closes_at, now())}
                </span>
                <Show when={closing().state === "soon"}>
                  <span class="inline-flex items-center gap-1.5">
                    <CountdownRing daysLeft={closing().daysLeft} />
                    {closing().daysLeft}{" "}
                    {plural(closing().daysLeft, "day", "days")}
                  </span>
                </Show>
                <Show when={closing().state === "today"}>
                  <span>Today</span>
                </Show>
              </div>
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
                when={
                  !showsClosedCard({
                    done: done(),
                    hasClosed: !!hasClosed(),
                    rejected: !!closedMessage(),
                    busy: submitting() || unconfirmed()
                  })
                }
                fallback={
                  <Card class="text-center">
                    <span class="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-gray-100 text-gray-600">
                      <Icon
                        path={lockClosed}
                        class="h-6 w-6"
                        aria-hidden="true"
                      />
                    </span>
                    <h2
                      id="form-closed-heading"
                      tabindex="-1"
                      class="mt-3 font-display text-xl font-bold text-gray-900 focus:outline-none"
                    >
                      This form has closed
                    </h2>
                    <Show
                      when={closedMessage()}
                      fallback={
                        <p role="status" class="mt-1 text-sm text-gray-600">
                          {closedLine(formQuery.data?.closes_at)}
                        </p>
                      }
                    >
                      <div
                        role="alert"
                        class="mt-3 rounded-xl border border-red-300 bg-red-50 p-3 text-left text-sm text-red-700"
                      >
                        <b>{closedMessage()}</b> They weren't saved. If you
                        still need to send them,{" "}
                        <A href="/help" class="font-bold underline">
                          ask for help
                        </A>
                        .
                      </div>
                    </Show>
                    <Show when={formQuery.data.can_manage}>
                      <div class="mt-4 border-t border-dashed border-gray-300 pt-4">
                        <p class="text-sm text-gray-700">
                          Need more time? Move the closing time to open it
                          again.
                        </p>
                        <Button
                          variant="ghost"
                          class="mt-3"
                          href={`/forms/${params.slug}/edit`}
                        >
                          Edit form
                        </Button>
                      </div>
                    </Show>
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
                                onInput={e =>
                                  setValue(field.key, e.target.value)
                                }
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
                                        onChange={() =>
                                          setValue(field.key, opt)
                                        }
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
                                onInput={e =>
                                  setValue(field.key, e.target.value)
                                }
                              />
                            </Match>
                          </Switch>
                        </div>
                      )}
                    </For>

                    <Show when={status() && !done()}>
                      <p
                        role="alert"
                        class="text-sm font-semibold text-red-700"
                      >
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
                    <Show when={closing() && closing().state !== "closed"}>
                      <p class="text-sm text-gray-600">
                        Send it before {closingWhen(formQuery.data.closes_at)}.
                      </p>
                    </Show>
                  </Card>
                </Show>
              </Show>
            </Show>
          </Show>
        </Show>
      </Suspense>
    </div>
  );
};

export default FormView;
