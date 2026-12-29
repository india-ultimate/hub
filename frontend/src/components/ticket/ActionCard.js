import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  checkCircle,
  chevronDown,
  clock,
  exclamationCircle,
  exclamationTriangle,
  lockClosed,
  xCircle
} from "solid-heroicons/solid";
import {
  createEffect,
  createSignal,
  createUniqueId,
  For,
  Match,
  Show,
  Switch
} from "solid-js";

import {
  dismissTicketAction,
  fetchUser,
  runTicketAction,
  setTicketActionOptions
} from "../../queries";
import { formatDate } from "../../tickets";
import { focusRing, outlined } from "../../ui";
import { errorText } from "../../utils";
import Label from "../ui/BusyLabel";
import Button from "../ui/Button";
import PrepareAction from "./PrepareAction";
import ThreadEntry from "./ThreadEntry";

// Each level says itself in words too, never by colour alone.
const CHECKS = {
  ok: { icon: checkCircle, word: "Passed", tone: "text-field-green-700" },
  warn: {
    icon: exclamationTriangle,
    word: "Warning",
    tone: "text-field-marigold-700"
  },
  block: { icon: xCircle, word: "Blocked", tone: "text-red-700" }
};

const Section = props => (
  <div class="mt-3">
    <h4 class="text-sm font-bold text-gray-900">{props.title}</h4>
    {props.children}
  </div>
);

const Lines = props => (
  <ul class="mt-1 list-disc space-y-0.5 pl-5 text-sm text-gray-900 [overflow-wrap:anywhere]">
    <For each={props.lines}>{line => <li>{line}</li>}</For>
  </ul>
);

const ActionCard = props => {
  const uid = createUniqueId();
  const queryClient = useQueryClient();
  const me = createQuery(() => ["me"], fetchUser);
  const action = () => props.action;
  const staff = () => Boolean(me.data?.is_staff);
  // The creator is sent no options: their view is read-only.
  const creatorView = () => action().options === null;
  const pending = () => action().status === "pending";
  const ai = () => action().source === "ai";
  const divider = () =>
    ai() ? "border-field-indigo-500/15" : "border-gray-200";
  const saved = () =>
    Object.fromEntries((action().options ?? []).map(o => [o.key, o.value]));
  const [chosen, setChosen] = createSignal(saved());
  // The card's preview is rebuilt from the saved options, so follow them
  createEffect(() => setChosen(saved()));
  const [confirming, setConfirming] = createSignal(false);
  const [editing, setEditing] = createSignal(false);
  let keep, title, editButton;

  const refresh = () =>
    queryClient.invalidateQueries(["ticket", String(props.ticket.id)]);
  // The pressed button goes once the card changes: focus lands on its title,
  // and the status region below says what happened.
  const settle = async () => {
    await refresh();
    title.focus();
  };
  const run = createMutation({
    mutationFn: () => runTicketAction(props.ticket.id, action().id, chosen()),
    onSuccess: settle,
    onError: refresh,
    onSettled: () => setConfirming(false)
  });
  const dismiss = createMutation({
    mutationFn: () => dismissTicketAction(props.ticket.id, action().id),
    onSuccess: settle,
    onError: refresh
  });
  // Saved at once, so the checks, money and emails follow the tick
  const tick = createMutation({
    mutationFn: options =>
      setTicketActionOptions(props.ticket.id, action().id, options),
    // Not saved, so the boxes go back to what the card was previewed with
    onError: () => setChosen(saved()),
    onSettled: refresh
  });
  const busy = () => run.isLoading || dismiss.isLoading || tick.isLoading;
  // A refused click only matters while the card still waits
  const error = () =>
    (pending() &&
      ((run.isError && errorText(run.error)) ||
        (dismiss.isError && errorText(dismiss.error)) ||
        (tick.isError && errorText(tick.error)))) ||
    action().last_error;
  const closeEdit = saved => {
    setEditing(false);
    (saved ? title : editButton)?.focus();
  };

  const start = () => {
    if (busy()) return;
    if (action().irreversible && !confirming()) {
      setConfirming(true);
      keep?.focus();
    } else run.mutate();
  };

  const What = () => (
    <>
      <Show when={action().changes.length}>
        <Section title="What changes">
          <dl
            class={clsx(
              "mt-1 divide-y divide-gray-100 rounded-xl px-3 text-sm",
              ai() ? "bg-white" : "bg-gray-50"
            )}
          >
            <For each={action().changes}>
              {change => (
                <div class="grid gap-x-4 py-2 sm:grid-cols-[minmax(0,10rem)_1fr]">
                  <dt class="text-gray-600">{change.label}</dt>
                  <dd class="flex flex-wrap items-baseline gap-x-2 text-gray-900 [overflow-wrap:anywhere]">
                    <span>{change.before || "None"}</span>
                    <span aria-hidden="true">→</span>
                    <span class="sr-only">becomes</span>
                    <span class="font-semibold">{change.after || "None"}</span>
                  </dd>
                </div>
              )}
            </For>
          </dl>
        </Section>
      </Show>
      <Show when={action().money?.length}>
        <Section title="Money">
          <Lines lines={action().money} />
        </Section>
      </Show>
      <Show when={action().emails}>
        <Section title="Who gets an email">
          <Show
            when={action().emails.length}
            fallback={<Lines lines={["No one."]} />}
          >
            <Lines lines={action().emails} />
          </Show>
        </Section>
      </Show>
    </>
  );

  return (
    <ThreadEntry
      id={`action-${action().id}`}
      data-status={action().status}
      aria-labelledby={`${uid}-title`}
      ai={ai()}
      author={action().prepared_by_name ?? "India Ultimate team"}
      said=", prepared on"
      at={action().created_at}
      bubbleClass={ai() ? undefined : "border border-gray-200 bg-white"}
    >
      <Show when={creatorView()}>
        <p class="text-xs font-semibold text-field-indigo-700">
          A change for the team to check
        </p>
      </Show>
      <div class="flex flex-col items-start gap-1">
        <h3
          ref={title}
          id={`${uid}-title`}
          tabIndex={-1}
          class={clsx(
            "min-w-0 rounded text-base font-bold text-gray-900 [overflow-wrap:anywhere]",
            focusRing
          )}
        >
          {action().title}
        </h3>
        {/* The asker gets a read-only view, without money, emails or checks */}
        <Show when={!creatorView()}>
          <span class="inline-flex items-center gap-1 rounded-full border border-gray-200 bg-white px-2 py-0.5 text-xs font-semibold text-gray-700">
            <Icon
              path={lockClosed}
              class="h-3.5 w-3.5 shrink-0"
              aria-hidden="true"
            />
            Only the team sees these details
          </span>
        </Show>
      </div>

      {/* What it will do: only while it can still happen */}
      <Show when={action().status === "dismissed" && !creatorView()}>
        <details class="group mt-2">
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
            What it would have done
          </summary>
          <What />
        </details>
      </Show>
      <Show when={pending()}>
        <What />
        <Show when={action().checks.length}>
          <Section title="Checks">
            <ul class="mt-1 space-y-1 text-sm">
              <For each={action().checks}>
                {item => {
                  const level = CHECKS[item.level] ?? CHECKS.block;
                  return (
                    <li class="flex items-start gap-1.5">
                      <Icon
                        path={level.icon}
                        class={clsx("mt-0.5 h-4 w-4 shrink-0", level.tone)}
                        aria-hidden="true"
                      />
                      <span class="text-gray-900 [overflow-wrap:anywhere]">
                        <span class={clsx("font-semibold", level.tone)}>
                          {level.word}:
                        </span>{" "}
                        {item.text}
                      </span>
                    </li>
                  );
                }}
              </For>
            </ul>
          </Section>
        </Show>
        <Show when={action().options?.length}>
          <fieldset class="mt-3">
            <legend class="text-sm font-bold text-gray-900">Options</legend>
            <For each={action().options}>
              {option => {
                const id = `${uid}-${option.key}`;
                return (
                  <div>
                    <label
                      for={id}
                      class={clsx(
                        "flex min-h-[44px] items-center gap-3 text-sm text-gray-900",
                        option.disabled_reason
                          ? "cursor-not-allowed"
                          : "cursor-pointer"
                      )}
                    >
                      <input
                        id={id}
                        type="checkbox"
                        checked={chosen()[option.key]}
                        disabled={Boolean(option.disabled_reason) || !staff()}
                        aria-describedby={
                          option.disabled_reason ? `${id}-why` : undefined
                        }
                        onChange={e => {
                          // Only the option ticked: the server merges each under a lock,
                          // so ticks landing in any order all stay
                          const on = e.currentTarget.checked;
                          setChosen({ ...chosen(), [option.key]: on });
                          tick.mutate({ [option.key]: on });
                        }}
                        class={clsx(
                          "h-5 w-5 shrink-0 rounded border-gray-500 text-field-indigo-500 disabled:opacity-50",
                          focusRing
                        )}
                      />
                      {option.label}
                    </label>
                    <Show when={option.disabled_reason}>
                      <p
                        id={`${id}-why`}
                        class="-mt-2 ml-8 text-xs text-gray-600"
                      >
                        {option.disabled_reason}
                      </p>
                    </Show>
                  </div>
                );
              }}
            </For>
          </fieldset>
        </Show>
      </Show>

      <div class={clsx("mt-4 border-t pt-3", divider())}>
        {/* Always here, so a run or dismiss is announced */}
        <div role="status">
          <Switch>
            <Match when={action().status === "done"}>
              <p class="flex items-center gap-1.5 text-sm font-semibold text-field-green-700">
                <Icon path={checkCircle} class="h-5 w-5" aria-hidden="true" />
                <Show
                  when={action().run_by_name}
                  fallback={`Done · ${formatDate(action().run_at)}`}
                >
                  Done by {action().run_by_name} · {formatDate(action().run_at)}
                </Show>
              </p>
              <Show when={action().result?.length}>
                <Lines lines={action().result} />
              </Show>
            </Match>
            <Match when={action().status === "dismissed"}>
              <p class="flex items-center gap-1.5 text-sm font-semibold text-gray-700">
                <Icon path={xCircle} class="h-5 w-5" aria-hidden="true" />
                Dismissed
              </p>
            </Match>
            <Match when={creatorView()}>
              <p class="flex items-center gap-1.5 text-sm font-semibold text-gray-700">
                <Icon path={clock} class="h-5 w-5" aria-hidden="true" />
                Waiting for staff
              </p>
            </Match>
            <Match when={pending() && action().can_run}>
              <p class="mb-2 flex items-center gap-1.5 text-sm font-semibold text-field-indigo-700">
                <Icon path={checkCircle} class="h-5 w-5" aria-hidden="true" />
                Ready to run
              </p>
            </Match>
            <Match when={action().status === "running"}>
              <p class="flex items-center gap-1.5 text-sm font-semibold text-gray-700">
                <Icon path={clock} class="h-5 w-5" aria-hidden="true" />
                Running…
              </p>
            </Match>
          </Switch>
        </div>
        <Show when={pending() && !creatorView()}>
          <Show
            when={!editing()}
            fallback={
              <PrepareAction
                ticket={props.ticket}
                action={action()}
                onClose={closeEdit}
              />
            }
          >
            {/* A blocking check already says why above */}
            <Show
              when={
                !action().can_run &&
                action().cannot_run_reason &&
                !action().checks.some(
                  c =>
                    c.level === "block" && c.text === action().cannot_run_reason
                )
              }
            >
              <p class="mb-2 flex items-start gap-1.5 text-sm font-semibold text-gray-900">
                <Icon
                  path={xCircle}
                  class="mt-0.5 h-4 w-4 shrink-0 text-red-700"
                  aria-hidden="true"
                />
                {action().cannot_run_reason}
              </p>
            </Show>
            <Show
              when={action().irreversible && action().can_run && !confirming()}
            >
              <p class="mb-2 flex items-start gap-1.5 text-sm text-gray-900">
                <Icon
                  path={exclamationCircle}
                  class="mt-0.5 h-4 w-4 shrink-0 text-field-marigold-700"
                  aria-hidden="true"
                />
                Can't be undone. You'll confirm first.
              </p>
            </Show>
            <Show when={confirming()}>
              <p
                id={`${uid}-confirm`}
                class="mb-2 text-sm font-bold text-gray-900"
              >
                {action().verb}? This can't be undone.
              </p>
            </Show>
            {/* Go back takes the verb's place, so a double tap lands on it */}
            <div class="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
              <Show when={confirming()}>
                <Button
                  ref={keep}
                  variant="ghost"
                  aria-describedby={`${uid}-confirm`}
                  onClick={() => setConfirming(false)}
                >
                  Go back
                </Button>
              </Show>
              <Show when={action().can_run}>
                <Button
                  data-run
                  variant={confirming() ? "danger" : "primary"}
                  aria-busy={run.isLoading || undefined}
                  aria-disabled={busy() || undefined}
                  onClick={start}
                >
                  <Label saving={run.isLoading} busy="Running…">
                    {confirming()
                      ? `Yes, ${action().verb.toLowerCase()}`
                      : action().verb}
                  </Label>
                </Button>
              </Show>
              <Show when={staff() && !confirming()}>
                <button
                  ref={editButton}
                  type="button"
                  aria-disabled={busy() || undefined}
                  onClick={() => !busy() && setEditing(true)}
                  class={clsx(outlined, "bg-white text-field-indigo-700")}
                >
                  Edit details
                </button>
                <button
                  type="button"
                  aria-busy={dismiss.isLoading || undefined}
                  aria-disabled={busy() || undefined}
                  onClick={() => !busy() && dismiss.mutate()}
                  class={clsx(
                    "inline-flex min-h-[44px] items-center justify-center rounded-xl px-4 text-sm font-semibold text-field-indigo-700 underline aria-disabled:opacity-50",
                    focusRing
                  )}
                >
                  <Label saving={dismiss.isLoading}>Dismiss</Label>
                </button>
              </Show>
            </div>
          </Show>
        </Show>
        <Show when={error()}>
          <p
            role="alert"
            class="mt-2 flex items-start gap-1.5 text-sm font-semibold text-red-700 [overflow-wrap:anywhere]"
          >
            <Icon
              path={exclamationTriangle}
              class="mt-0.5 h-4 w-4 shrink-0"
              aria-hidden="true"
            />
            {error()}
          </p>
        </Show>
      </div>
    </ThreadEntry>
  );
};

export default ActionCard;
