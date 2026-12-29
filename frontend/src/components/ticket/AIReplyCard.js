import { createMutation, useQueryClient } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { lockClosed } from "solid-heroicons/outline";
import { check, chevronDown, sparkles } from "solid-heroicons/solid";
import { createEffect, createSignal, For, onCleanup, Show } from "solid-js";

import { chooseOnAIReply, rateAIReply } from "../../queries";
import { formatDateTime } from "../../tickets";
import { focusRing, outlined } from "../../ui";
import Label from "../ui/BusyLabel";
import Button from "../ui/Button";
import Toast from "../ui/Toast";

// The two places the choice controls take: stacked on a phone, side by side above.
const FIRST = "col-start-1 row-start-1";
const SECOND = "col-start-1 row-start-2 sm:col-start-2 sm:row-start-1";
const RATINGS = [
  ["right", "Right"],
  ["wrong", "Wrong"],
  ["should_not", "Shouldn't have answered"]
];
const TOAST_MS = 6000;
// A second tap of a double tap must not press what has just changed.
const SETTLE_MS = 700;

const Sources = props => {
  // Personal sources come from the asker's account: other readers get a label, not a link.
  const theirs = source => source.kind === "personal" && !props.asker;
  const label = source =>
    theirs(source) ? source.label.replace(/^Your /, "Asker's ") : source.label;
  return (
    <Show when={props.sources.length}>
      <ul aria-label="Sources" class="mt-1 flex flex-wrap gap-x-2">
        <For each={props.sources}>
          {source => (
            <li class="min-w-0 max-w-full">
              <Show
                when={source.url && !theirs(source)}
                fallback={
                  <span class="inline-flex min-h-[44px] items-center text-xs font-semibold text-gray-600 [overflow-wrap:anywhere]">
                    {label(source)}
                  </span>
                }
              >
                <a
                  href={source.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  class="group/source inline-flex min-h-[44px] max-w-full items-center focus:outline-none"
                >
                  <span class="rounded-2xl border border-field-indigo-500/30 bg-white px-3 py-1.5 text-xs font-semibold text-field-indigo-700 underline [overflow-wrap:anywhere] group-focus-visible/source:ring-4 group-focus-visible/source:ring-field-indigo-500/30">
                    {label(source)} <span aria-hidden="true">↗</span>
                    <span class="sr-only"> (opens in a new tab)</span>
                  </span>
                </a>
              </Show>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
};

// Model text is shown as it is: never as HTML or Markdown.
const Text = props => (
  <p class="whitespace-pre-wrap text-base text-gray-900 [overflow-wrap:anywhere]">
    {props.children}
  </p>
);

const AIReplyCard = props => {
  const queryClient = useQueryClient();
  const reply = () => props.ticket.ai_reply;
  // Only handlers are sent the run.
  const handles = () => reply().run !== null;
  const shadow = () => reply().mode === "shadow";
  const resolved = () => props.ticket.status === "RES";
  const asks = () => props.isCreator && !shadow();
  const solved = () => asks() && reply().choice === "solved";
  const needsHelp = () => reply().choice === "need_help" && !resolved();
  const personal = () => reply().sources.filter(s => s.kind === "personal");
  const general = () => reply().sources.filter(s => s.kind !== "personal");
  const run = () => reply().run ?? {};
  const audience = () => {
    if (props.isCreator || !handles())
      return "Only you and the India Ultimate team can see this";
    return shadow()
      ? "Private part: the asker would see this, other readers wouldn't"
      : "Only the asker and the India Ultimate team can see this";
  };
  const [stale, setStale] = createSignal(false);
  const reopened = () =>
    choice.isSuccess && choice.variables === "undo" && !stale() && !resolved();
  const status = () => {
    if (stale()) return "The team has already updated this ticket.";
    if (solved()) return "Ticket resolved";
    if (needsHelp()) return "Thanks. The team will reply here.";
    return reopened() ? "Ticket reopened" : "";
  };

  const [toast, setToast] = createSignal(false);
  let card, choices, timer;
  let appliedAt = 0;
  onCleanup(() => clearTimeout(timer));

  // The new data reaches the page a tick after the response, so focus waits
  // until its element is ready.
  const [wanted, focusWhenReady] = createSignal(null);
  createEffect(() => {
    if (!wanted()?.ready()) return;
    card.querySelector(`#${wanted().id}`)?.focus({ preventScroll: true });
    focusWhenReady(null);
  });
  const focusUndo = () => focusWhenReady({ id: "ai-undo", ready: solved });
  const focusSolved = () =>
    focusWhenReady({ id: "ai-solved", ready: () => !solved() });

  const closeToast = () => {
    clearTimeout(timer);
    const held = document.activeElement?.closest("#ai-toast");
    setToast(false);
    if (held) solved() ? focusUndo() : focusSolved();
  };
  // It waits while someone is on it, so focus isn't pulled out from under them.
  const startTimer = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (document.querySelector("#ai-toast:is(:hover, :focus-within)"))
        startTimer();
      else closeToast();
    }, TOAST_MS);
  };
  // The card says it too, so the toast is only for someone who scrolled away.
  const outOfView = () => {
    const { top, bottom } = choices.getBoundingClientRect();
    return bottom < 0 || top > window.innerHeight;
  };

  const save = data => {
    queryClient.setQueryData(["ticket", String(data.id)], data);
    queryClient.invalidateQueries(["tickets"]);
  };

  const choice = createMutation({
    mutationFn: value => chooseOnAIReply(props.ticket.id, value),
    onSuccess: (data, value) => {
      appliedAt = Date.now();
      // "I still need help" after solving it in another tab is not stale: it is solved.
      const missed =
        (value === "undo"
          ? data.status === "RES"
          : data.ai_reply?.choice !== value) &&
        data.ai_reply?.choice !== "solved";
      const away = outOfView();
      setStale(missed);
      save(data);
      if (!missed && value === "solved" && away) {
        setToast(true);
        startTimer();
      } else closeToast();
      if (missed) focusWhenReady({ id: "ai-status", ready: stale });
      else if (data.ai_reply?.choice === "solved") focusUndo();
      else focusSolved();
    }
  });
  const rate = createMutation({
    mutationFn: value => rateAIReply(props.ticket.id, value),
    onSuccess: save
  });
  const saving = value => choice.isLoading && choice.variables === value;
  // aria-disabled, not disabled: a disabled button drops keyboard focus.
  const choose = value => {
    if (choice.isLoading || Date.now() - appliedAt < SETTLE_MS) return;
    setStale(false);
    choice.mutate(value);
  };
  const giveRating = value => {
    if (!rate.isLoading) rate.mutate(value);
  };

  return (
    <li
      ref={card}
      id="ai-reply"
      aria-labelledby="ai-reply-heading"
      class="flex items-start gap-2 sm:gap-3"
    >
      <span
        aria-hidden="true"
        class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-field-indigo-500 text-white"
      >
        <Icon path={sparkles} class="h-4 w-4" />
      </span>
      <div class="min-w-0 flex-1">
        <h3
          id="ai-reply-heading"
          class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-600"
        >
          <span class="font-display text-sm font-bold text-field-indigo-700">
            Hub AI
          </span>
          <span
            aria-hidden="true"
            class="rounded-full bg-field-indigo-500 px-2 py-0.5 text-xs font-bold leading-4 text-white"
          >
            AI
          </span>
          <span class="sr-only">, AI assistant, replied on</span>
          <time datetime={reply().created_at}>
            {formatDateTime(reply().created_at)}
          </time>
          <Show when={shadow()}>
            <span class="rounded-full bg-field-marigold-50 px-2 py-0.5 text-xs font-bold text-field-marigold-700">
              Staff only · not shown to the asker
            </span>
          </Show>
        </h3>
        <div class="mt-1 rounded-2xl rounded-tl-sm border border-field-indigo-500/20 bg-field-indigo-50 p-3 sm:p-4">
          <Show when={reply().public_text}>
            <div>
              <Text>{reply().public_text}</Text>
              <Sources sources={general()} asker={props.isCreator} />
            </div>
          </Show>
          <Show when={reply().private_text}>
            <div
              id="ai-reply-private"
              class={clsx(
                "rounded-xl border border-gray-200 bg-white p-3",
                reply().public_text && "mt-3"
              )}
            >
              <p class="mb-2 flex items-start gap-1.5 text-balance text-xs font-bold text-gray-700">
                <Icon
                  path={lockClosed}
                  class="h-4 w-4 shrink-0"
                  aria-hidden="true"
                />
                {audience()}
              </p>
              <Text>{reply().private_text}</Text>
              <Sources
                asker={props.isCreator}
                sources={
                  reply().public_text
                    ? personal()
                    : [...general(), ...personal()]
                }
              />
            </div>
          </Show>

          <Show when={asks()}>
            <div
              class={clsx(
                (!resolved() || solved() || stale()) &&
                  "mt-4 border-t border-field-indigo-500/15 pt-3"
              )}
            >
              {/* Each control keeps its own place, so a second tap on the same
              spot lands on text, or on nothing. */}
              <div ref={choices} class="grid gap-2 sm:grid-cols-[auto_1fr]">
                <Show when={!resolved() || solved()}>
                  <Button
                    id="ai-solved"
                    class={clsx(FIRST, solved() && "invisible")}
                    aria-describedby="ai-solved-help"
                    aria-disabled={choice.isLoading || undefined}
                    onClick={() => choose("solved")}
                  >
                    <Label saving={saving("solved")}>This solved it</Label>
                  </Button>
                  <Button
                    variant="ghost"
                    id="ai-need-help"
                    class={clsx(
                      SECOND,
                      "sm:justify-self-start",
                      (solved() || needsHelp()) && "invisible"
                    )}
                    aria-disabled={choice.isLoading || undefined}
                    onClick={() => choose("need_help")}
                  >
                    <Label saving={saving("need_help")}>
                      I still need help
                    </Label>
                  </Button>
                </Show>
                {/* Always here, so a change to it is announced. */}
                <p
                  id="ai-status"
                  tabIndex={-1}
                  aria-live={stale() ? "off" : "polite"}
                  class={clsx(
                    "col-start-1 self-center rounded text-sm font-semibold",
                    focusRing,
                    solved()
                      ? "row-start-1 flex min-h-[44px] items-center gap-1.5 text-field-green-700"
                      : "text-gray-900",
                    // Starts come after spans: a span class also resets the start.
                    needsHelp() && SECOND,
                    !solved() && !needsHelp() && "sm:col-span-2 sm:col-start-1",
                    reopened() && "row-start-3 sm:row-start-2"
                  )}
                >
                  <Show when={solved()}>
                    <Icon path={check} class="h-5 w-5" aria-hidden="true" />
                  </Show>
                  {status()}
                </p>
                <Show when={solved()}>
                  <button
                    type="button"
                    id="ai-undo"
                    aria-disabled={choice.isLoading || undefined}
                    onClick={() => choose("undo")}
                    class={clsx(
                      outlined,
                      SECOND,
                      "justify-self-start bg-white text-field-indigo-700"
                    )}
                  >
                    <Label saving={saving("undo")}>
                      Undo<span class="sr-only">: reopen this ticket</span>
                    </Label>
                  </button>
                </Show>
                <Show when={!resolved()}>
                  <p
                    id="ai-solved-help"
                    class={clsx(
                      "col-start-1 row-start-3 text-xs text-gray-600 sm:col-span-2 sm:col-start-1 sm:row-start-2",
                      reopened() && "sr-only"
                    )}
                  >
                    “This solved it” marks your ticket as resolved.
                  </p>
                </Show>
              </div>
              <Show when={choice.isError}>
                <p role="alert" class="mt-2 text-sm font-semibold text-red-700">
                  That didn't work. Please try again.
                </p>
              </Show>
            </div>
          </Show>

          <Show when={handles()}>
            <div class="mt-4 border-t border-field-indigo-500/15 pt-3">
              <Show when={!shadow() && !props.isCreator && reply().choice}>
                <p class="mb-2 text-sm font-semibold text-gray-900">
                  Asker:{" "}
                  {reply().choice === "solved"
                    ? "This solved it"
                    : "Still needs help"}
                </p>
              </Show>
              <Show when={shadow()}>
                <div
                  id="ai-rating"
                  role="group"
                  aria-labelledby="ai-rating-label"
                >
                  <p
                    id="ai-rating-label"
                    class="mb-2 text-sm font-semibold text-gray-900"
                  >
                    Rate this AI suggestion
                  </p>
                  <div class="flex flex-col gap-2 sm:flex-row">
                    <For each={RATINGS}>
                      {([value, label]) => (
                        <button
                          type="button"
                          data-rating={value}
                          aria-pressed={reply().rating === value}
                          aria-disabled={rate.isLoading || undefined}
                          onClick={() => giveRating(value)}
                          class={clsx(
                            outlined,
                            "relative !px-8",
                            reply().rating === value
                              ? "bg-field-indigo-500 text-white"
                              : "bg-white text-field-indigo-700"
                          )}
                        >
                          <Icon
                            path={check}
                            class={clsx(
                              "absolute left-2.5 h-4 w-4",
                              reply().rating !== value && "invisible"
                            )}
                            aria-hidden="true"
                          />
                          <Label
                            saving={rate.isLoading && rate.variables === value}
                          >
                            {label}
                          </Label>
                        </button>
                      )}
                    </For>
                  </div>
                  <Show when={rate.isError}>
                    <p
                      role="alert"
                      class="mt-2 text-sm font-semibold text-red-700"
                    >
                      That didn't work. Please try again.
                    </p>
                  </Show>
                </div>
              </Show>
              <details id="ai-details" class="group mt-1">
                <summary
                  class={clsx(
                    "inline-flex min-h-[44px] cursor-pointer list-none items-center gap-1 rounded-lg text-sm font-semibold text-field-indigo-700 hover:underline [&::-webkit-details-marker]:hidden",
                    focusRing
                  )}
                >
                  <Icon
                    path={chevronDown}
                    class="h-4 w-4 shrink-0 transition-transform duration-200 group-open:rotate-180 motion-reduce:transition-none"
                    aria-hidden="true"
                  />
                  Details
                </summary>
                <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-xl bg-white p-3 text-sm">
                  <dt class="text-gray-600">Sources used</dt>
                  <dd class="text-gray-900">{reply().sources.length}</dd>
                  <dt class="text-gray-600">Checks</dt>
                  <dd class="text-gray-900">
                    {run().repaired ? "Passed after one fix" : "Passed"}
                  </dd>
                  <Show when={run().lookups != null}>
                    <dt class="text-gray-600">Lookups</dt>
                    <dd class="text-gray-900">{run().lookups}</dd>
                  </Show>
                  <Show when={run().seconds != null}>
                    <dt class="text-gray-600">Time taken</dt>
                    <dd class="text-gray-900">
                      {Math.round(run().seconds)} seconds
                    </dd>
                  </Show>
                </dl>
              </details>
            </div>
          </Show>

          <Show when={toast() && solved()}>
            <Toast
              id="ai-toast"
              tone="success"
              role={undefined}
              onClose={closeToast}
            >
              <div class="flex items-center justify-between gap-3">
                <span>Ticket resolved</span>
                <button
                  type="button"
                  aria-disabled={choice.isLoading || undefined}
                  onClick={() => choose("undo")}
                  class={clsx(
                    "min-h-[44px] rounded-lg px-3 font-bold underline aria-disabled:opacity-50",
                    focusRing
                  )}
                >
                  <Label saving={saving("undo")}>
                    Undo<span class="sr-only">: reopen this ticket</span>
                  </Label>
                </button>
              </div>
            </Toast>
          </Show>
        </div>
      </div>
    </li>
  );
};

export default AIReplyCard;
