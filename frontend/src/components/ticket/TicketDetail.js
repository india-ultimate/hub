import { useLocation, useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  chatBubbleOvalLeftEllipsis,
  lockClosed
} from "solid-heroicons/outline";
import { clock } from "solid-heroicons/solid";
import {
  createComputed,
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  on,
  Show,
  Switch
} from "solid-js";
import { createStore, reconcile } from "solid-js/store";

import {
  addTicketMessage,
  askAIToPrepare,
  deleteTicketMessage,
  fetchAiEnabled,
  fetchTicketDetail,
  fetchUser,
  updateTicket
} from "../../queries";
import {
  CategoryChip,
  formatDate,
  formatDateTime,
  fullName,
  jump,
  plural,
  PriorityBadge,
  StatusBadge,
  STATUSES,
  ticketEvents
} from "../../tickets";
import {
  fieldClass,
  fieldLabel,
  focusRing,
  outlined,
  selectClass
} from "../../ui";
import { MAX_CLOUDINARY_PIXELS, uploadError } from "../../uploads";
import { errorText } from "../../utils";
import ErrorAlert from "../alerts/Error";
import Breadcrumbs from "../Breadcrumbs";
import FileInput from "../FileInput";
import Modal from "../Modal";
import Label from "../ui/BusyLabel";
import Button from "../ui/Button";
import Card from "../ui/Card";
import NotFound from "../ui/NotFound";
import ActionCard from "./ActionCard";
import AIReplyCard from "./AIReplyCard";
import AISummaryPanel from "./AISummaryPanel";
import Assignees from "./Assignees";
import Description from "./Description";
import Message from "./Message";
import PrepareAction from "./PrepareAction";
import QuestionForm from "./QuestionForm";
import ThreadEntry from "./ThreadEntry";
import TimelineEvent from "./TimelineEvent";
import UpvoteButton from "./UpvoteButton";

// Why Ask AI is unavailable, by the ticket's ai_busy: from the server, so it's never stale
const AI_BUSY_TEXT = {
  working:
    "Hub AI is looking at this ticket. Its card or question shows in the conversation when it's ready.",
  asking: "Waiting for the asker's answers…"
};
// How often to look again, by ai_busy: an answer takes longer than a run
const AI_BUSY_POLL = { working: 10_000, asking: 30_000 };
// While Hub AI's first reply is on its way; a run outlasting this has stalled
const AI_REPLY_POLL = 10_000;
const AI_REPLY_WAIT = 5 * 60_000;

const TicketDetail = () => {
  const params = useParams();
  const location = useLocation();
  const queryClient = useQueryClient();
  const [reply, setReply] = createSignal("");
  const [attachment, setAttachment] = createSignal(null);
  const [attachmentError, setAttachmentError] = createSignal("");
  // Attachments go to Cloudinary as they are, so its own photo limit applies.
  let latestPick;
  const chooseAttachment = async file => {
    latestPick = file;
    const error = await uploadError(file, MAX_CLOUDINARY_PIXELS);
    if (file !== latestPick) return; // a newer pick has taken over
    setAttachmentError(error);
    setAttachment(error ? null : file);
  };
  const aiEnabled = createQuery(() => ["ai-enabled"], fetchAiEnabled, {
    staleTime: Infinity
  });
  const [preparing, setPreparing] = createSignal(false);
  // What the staff box last did, for its status region
  const [staffNote, setStaffNote] = createSignal("");
  const askAI = createMutation({
    mutationFn: () => askAIToPrepare(params.id),
    onMutate: () => setStaffNote(""),
    onSuccess: () => queryClient.invalidateQueries(["ticket", params.id])
  });
  const closePrepare = saved => {
    setPreparing(false);
    setStaffNote(saved ? "Card prepared. It's above." : "");
    document.getElementById("prepare-action")?.focus();
  };
  const [replyError, setReplyError] = createSignal("");
  const [updateError, setUpdateError] = createSignal("");

  const userQuery = createQuery(() => ["me"], fetchUser);
  // Per ticket: moving to another ticket in the app starts the wait again
  let openedAt, wentToReply;
  const [replyLate, setReplyLate] = createSignal(false);
  createComputed(
    on(
      () => params.id,
      () => {
        openedAt = Date.now();
        wentToReply = false;
        setReplyLate(false);
      }
    )
  );
  const ticketQuery = createQuery(
    () => ["ticket", params.id],
    () => fetchTicketDetail(params.id),
    {
      // While the AI works or waits, look again so the page moves on without a reload
      refetchInterval: data => {
        if (AI_BUSY_POLL[data?.ai_busy]) return AI_BUSY_POLL[data.ai_busy];
        if (!data?.ai_reply_pending) return false;
        if (Date.now() - openedAt < AI_REPLY_WAIT) return AI_REPLY_POLL;
        setReplyLate(true);
        return false;
      }
    }
  );

  const me = () => userQuery.data;
  const ticket = () => ticketQuery.data;
  const isStaff = () => Boolean(me()?.is_staff);
  // The server's word, so a reload or another staff member sees it too
  const askAIBlocked = () => askAI.isLoading || Boolean(ticket()?.ai_busy);
  const isCreator = () => me() && me().id === ticket()?.created_by.id;
  const canManage = () => isStaff() || ticket()?.can_handle || isCreator();

  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries(["ticket", params.id]),
      queryClient.invalidateQueries(["tickets"])
    ]);

  const replyMutation = createMutation({
    mutationFn: data => addTicketMessage(params.id, data),
    onSuccess: () => {
      setReply("");
      setAttachment(null);
      setReplyError("");
      refresh();
    },
    onError: error => setReplyError(errorText(error))
  });

  const updateMutation = createMutation({
    mutationFn: data => updateTicket(params.id, data),
    onMutate: () => setUpdateError(""),
    onSuccess: refresh,
    onError: error => setUpdateError(errorText(error))
  });

  const send = e => {
    e.preventDefault();
    if (!reply().trim() || replyMutation.isLoading) return;
    replyMutation.mutate({
      message: reply(),
      attachment: attachment()
    });
  };

  // Kept in place by id, so a refetch doesn't draw a reply again and close
  // its open edit.
  const [messages, setMessages] = createStore([]);
  createEffect(() =>
    setMessages(reconcile(ticket()?.messages || [], { key: "id" }))
  );
  // An event unchanged by a refetch keeps its object, so <For> keeps its line
  // and a focused link stays focused
  const seenEvents = new Map();
  const stableEvents = t =>
    ticketEvents(t, me()).map(event => {
      const old = seenEvents.get(event.id);
      if (
        old &&
        ["at", "text", "target", "link"].every(k => old[k] === event[k])
      )
        return old;
      seenEvents.set(event.id, event);
      return event;
    });
  // One object per ticket, so a refetch keeps the reply's state and another
  // ticket starts afresh
  const ticketId = createMemo(() => ticket()?.id);
  const aiEntry = createMemo(() => ({ ai: ticketId() }));
  // One entry per question and card, kept across refetches, so a card keeps
  // its chosen options and open confirm; each reads its latest row by id
  const rowEntries = new Map();
  const entryOf = (kind, id) => {
    const key = `${kind}-${id}`;
    if (!rowEntries.has(key)) rowEntries.set(key, { [kind]: id });
    return rowEntries.get(key);
  };
  const row = (list, id) => ticket()[list].find(r => r.id === id);
  // Replies, Hub AI's reply, questions, cards and what happened, oldest
  // first. Replies are the store's own objects, so a refetch doesn't draw
  // them again.
  const timeline = createMemo(() => {
    const t = ticket();
    if (!t) return [];
    const rows = new Map();
    const entries = [...messages, ...stableEvents(t)];
    for (const [kind, list] of [
      ["question", t.questions.filter(q => q.status !== "withdrawn")],
      ["action", t.actions]
    ])
      for (const r of list) {
        const entry = entryOf(kind, r.id);
        rows.set(entry, r);
        entries.push(entry);
      }
    if (t.ai_reply) entries.push(aiEntry());
    const at = entry =>
      Date.parse(
        entry.ai
          ? t.ai_reply.created_at
          : (rows.get(entry)?.created_at ?? entry.at ?? entry.created_at)
      );
    // Stable: a reply and the event it caused keep their order on a tie
    return entries.sort((a, b) => at(a) - at(b));
  });
  // What someone posted, Hub AI included, but not the centred lines
  // A dismissed card isn't counted either: the asker never sees one
  const counted = () =>
    timeline().filter(
      e =>
        !e.icon &&
        !e.is_deleted &&
        !(e.action && row("actions", e.action)?.status === "dismissed")
    );
  const posts = () => counted().length;
  const fromAI = () =>
    counted().filter(
      e =>
        e.ai ||
        e.question ||
        (e.action && row("actions", e.action)?.source === "ai")
    ).length;
  const pendingCards = () =>
    ticket().actions.filter(a => a.status === "pending");
  const pendingText = () => {
    if (replyLate())
      return isCreator()
        ? "Hub AI is taking longer than usual. The team can see your ticket too."
        : "Hub AI is taking longer than usual. Its reply shows here if it finishes.";
    return isCreator()
      ? "Hub AI is reading your ticket. Its answer usually shows here within a minute or two. The team can see your ticket too."
      : "Hub AI is reading this ticket. Its reply shows here when it's ready.";
  };
  // Said once, politely, when Hub AI replies, asks or prepares a card while
  // the page is open: one region for the whole thread
  const [aiNews, setAiNews] = createSignal("");
  let lastSeen;
  const newest = list => Math.max(0, ...list.map(r => r.id));
  createEffect(() => {
    const t = ticket();
    if (!t) return;
    const seen = {
      id: t.id,
      at: t.ai_reply?.created_at,
      question: newest(t.questions),
      card: newest(t.actions.filter(a => a.source === "ai"))
    };
    const before = lastSeen?.id === seen.id && lastSeen;
    lastSeen = seen;
    if (!before) return;
    if (seen.at && seen.at !== before.at) setAiNews("Hub AI replied.");
    else if (seen.question > before.question) {
      const asked = row("questions", seen.question).fields.length;
      setAiNews(`Hub AI asked ${plural(asked, "question")}.`);
    } else if (seen.card > before.card)
      setAiNews(
        isCreator()
          ? "Hub AI got a change ready for the team to check."
          : "Hub AI prepared a card for staff."
      );
  });
  // The reply email links to #ai-reply: once it's drawn, go there, once
  createEffect(() => {
    if (wentToReply || location.hash !== "#ai-reply" || !ticket()?.ai_reply)
      return;
    wentToReply = true;
    requestAnimationFrame(() =>
      document.getElementById("ai-reply")?.scrollIntoView({ block: "start" })
    );
  });

  let deleteDialog;
  const [deleting, setDeleting] = createSignal(null);
  const deleteMutation = createMutation({
    mutationFn: id => deleteTicketMessage(params.id, id),
    onSuccess: async () => {
      await refresh();
      deleteDialog.close();
      // Its Delete button is gone: land back in the conversation instead.
      document.getElementById("conversation-heading")?.focus();
    }
  });
  const askDelete = message => {
    deleteMutation.reset();
    setDeleting(message);
    deleteDialog.showModal();
  };

  return (
    <div class="mx-auto max-w-6xl space-y-4">
      <Breadcrumbs
        icon={chatBubbleOvalLeftEllipsis}
        pageList={[
          { name: "Help tickets", url: "/tickets" },
          { name: `Ticket #${params.id}`, url: "" }
        ]}
      />

      <Show when={!userQuery.isLoading && !me()}>
        <Card>
          <h2 class="font-display text-lg font-bold text-gray-900">
            Sign in to see this ticket
          </h2>
          <Button href="/login" class="mt-4">
            Sign in
          </Button>
        </Card>
      </Show>

      <Show when={me()}>
        <Switch>
          <Match when={ticketQuery.isLoading}>
            <Card class="flex gap-4" aria-hidden="true">
              <div class="h-16 w-16 animate-pulse rounded-lg bg-gray-200 motion-reduce:animate-none" />
              <div class="flex-1 space-y-3">
                <div class="h-6 w-2/3 animate-pulse rounded bg-gray-200 motion-reduce:animate-none" />
                <div class="h-4 w-1/3 animate-pulse rounded bg-gray-200 motion-reduce:animate-none" />
              </div>
            </Card>
          </Match>
          <Match when={ticketQuery.isError}>
            <NotFound
              title="This ticket doesn't exist, or you can't see it."
              action={<Button href="/tickets">Back to help tickets</Button>}
            />
          </Match>
          <Match when={ticket()}>
            <Card as="header" id="ticket-header" class="flex gap-4">
              <UpvoteButton ticket={ticket()} userId={me().id} size="lg" />
              <div class="min-w-0 flex-1">
                <h1 class="break-words font-display text-2xl font-extrabold text-gray-900 md:text-3xl">
                  {ticket().title}
                </h1>
                <div class="mt-2 flex flex-wrap items-center gap-2">
                  <StatusBadge status={ticket().status} />
                  <PriorityBadge priority={ticket().priority} />
                  <CategoryChip category={ticket().category_name} />
                  <Show when={ticket().is_private}>
                    <span
                      id="private-badge"
                      class="inline-flex items-center gap-1 rounded-full bg-field-marigold-50 px-2.5 py-1 text-xs font-bold text-field-marigold-700"
                    >
                      <Icon
                        path={lockClosed}
                        class="h-3.5 w-3.5"
                        aria-hidden="true"
                      />
                      Private
                    </span>
                  </Show>
                </div>
                <p class="mt-3 text-sm text-gray-600">
                  {fullName(ticket().created_by)} opened this on{" "}
                  {formatDate(ticket().created_at)}
                  <Show when={isStaff()}>
                    {" "}
                    (
                    <a
                      href={`mailto:${ticket().created_by.username}`}
                      class="break-all font-semibold text-field-indigo-500 underline"
                    >
                      {ticket().created_by.username}
                    </a>
                    )
                  </Show>
                </p>
                {/* Always there, so a screen reader hears the text appear on upvoting */}
                <p
                  id="upvote-following"
                  role="status"
                  class="mt-2 text-sm text-field-indigo-700"
                >
                  <Show when={ticket().has_upvoted}>
                    You'll get an email when someone replies or the status
                    changes.
                  </Show>
                </p>
              </div>
            </Card>

            <div class="grid gap-4 lg:grid-cols-3">
              <aside class="space-y-4 lg:order-2">
                <Card as="section" aria-labelledby="details-heading">
                  <h2
                    id="details-heading"
                    class="font-display text-base font-bold text-gray-900"
                  >
                    Details
                  </h2>
                  <dl class="mt-3 space-y-2 text-sm">
                    <div class="flex justify-between gap-4">
                      <dt class="text-gray-600">Opened</dt>
                      <dd class="text-right text-gray-900">
                        {formatDateTime(ticket().created_at)}
                      </dd>
                    </div>
                    <div class="flex justify-between gap-4">
                      <dt class="text-gray-600">Last updated</dt>
                      <dd class="text-right text-gray-900">
                        {formatDateTime(ticket().updated_at)}
                      </dd>
                    </div>
                  </dl>
                  <div class="mt-4 border-t border-gray-200 pt-4">
                    <Assignees
                      ticket={ticket()}
                      ticketId={params.id}
                      me={me()}
                      isStaff={isStaff()}
                    />
                  </div>

                  <Show when={canManage()}>
                    <div class="mt-4 space-y-4 border-t border-gray-200 pt-4">
                      <div>
                        <label for="ticket-status" class={fieldLabel}>
                          Status
                        </label>
                        <select
                          id="ticket-status"
                          value={ticket().status}
                          disabled={updateMutation.isLoading}
                          onChange={e =>
                            updateMutation.mutate({
                              status: e.currentTarget.value
                            })
                          }
                          class={selectClass}
                        >
                          <For each={Object.entries(STATUSES)}>
                            {([value, status]) => (
                              <option value={value}>{status.label}</option>
                            )}
                          </For>
                        </select>
                      </div>
                    </div>
                  </Show>
                  <Show when={isStaff() || isCreator()}>
                    <div class="mt-4 space-y-4 border-t border-gray-200 pt-4">
                      <div class="flex items-start justify-between gap-4">
                        <div>
                          <p
                            id="privacy-label"
                            class="flex items-center gap-1.5 text-sm font-semibold text-gray-900"
                          >
                            <Icon
                              path={lockClosed}
                              class="h-4 w-4"
                              aria-hidden="true"
                            />
                            Private
                          </p>
                          <p
                            id="privacy-help"
                            class="mt-1 text-xs text-gray-600"
                          >
                            Only the person who opened it and the India Ultimate
                            team can see this ticket.
                          </p>
                        </div>
                        <button
                          type="button"
                          id="privacy-switch"
                          role="switch"
                          aria-checked={ticket().is_private}
                          aria-labelledby="privacy-label"
                          aria-describedby="privacy-help"
                          disabled={updateMutation.isLoading}
                          onClick={() =>
                            updateMutation.mutate({
                              is_private: !ticket().is_private
                            })
                          }
                          class="inline-flex h-11 w-14 shrink-0 items-center justify-center rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 disabled:opacity-60"
                        >
                          <span
                            aria-hidden="true"
                            class={clsx(
                              "inline-flex h-7 w-12 items-center rounded-full transition-colors duration-150 motion-reduce:transition-none",
                              ticket().is_private
                                ? "bg-field-indigo-500"
                                : "bg-gray-500"
                            )}
                          >
                            <span
                              class={clsx(
                                "inline-block h-5 w-5 rounded-full bg-white shadow transition-transform duration-150 motion-reduce:transition-none",
                                ticket().is_private
                                  ? "translate-x-6"
                                  : "translate-x-1"
                              )}
                            />
                          </span>
                        </button>
                      </div>
                    </div>
                  </Show>
                  <Show when={updateError()}>
                    <div class="mt-4">
                      <ErrorAlert text={updateError()} />
                    </div>
                  </Show>
                </Card>
              </aside>

              <div class="space-y-4 lg:order-1 lg:col-span-2">
                <Show when={ticket().triage && aiEnabled.data?.enabled}>
                  <AISummaryPanel
                    ticket={ticket()}
                    applying={updateMutation.isLoading}
                    onApply={category => updateMutation.mutate({ category })}
                  />
                </Show>
                <Card as={Description} ticket={ticket()} onSaved={refresh} />
                <Card as="section" aria-labelledby="conversation-heading">
                  <h2
                    id="conversation-heading"
                    tabIndex={-1}
                    class="font-display text-lg font-bold text-gray-900 focus:outline-none"
                  >
                    Conversation ({posts()})
                    <Show when={fromAI() && fromAI() < posts()}>
                      {" "}
                      <span class="text-sm font-normal text-gray-600">
                        {`· ${fromAI()} from Hub AI`}
                      </span>
                    </Show>
                  </h2>
                  <p id="ai-news" class="sr-only" role="status">
                    {aiNews()}
                  </p>
                  <Show
                    when={timeline().length === 0 && !ticket().ai_reply_pending}
                  >
                    <p class="mt-3 text-sm text-gray-600">No replies yet.</p>
                  </Show>
                  <ol id="timeline" class="mt-4 space-y-4">
                    <For each={timeline()}>
                      {entry =>
                        entry.ai ? (
                          <AIReplyCard
                            ticket={ticket()}
                            isCreator={isCreator()}
                          />
                        ) : entry.question ? (
                          <Show when={row("questions", entry.question)}>
                            {question => (
                              <QuestionForm
                                ticket={ticket()}
                                question={question()}
                              />
                            )}
                          </Show>
                        ) : entry.action ? (
                          <Show when={row("actions", entry.action)}>
                            {action => (
                              <ActionCard ticket={ticket()} action={action()} />
                            )}
                          </Show>
                        ) : entry.icon ? (
                          <TimelineEvent event={entry} />
                        ) : (
                          <Message
                            message={entry}
                            me={me()}
                            isStaff={isStaff()}
                            ticketId={params.id}
                            onChanged={refresh}
                            onDelete={askDelete}
                          />
                        )
                      }
                    </For>
                    <Show
                      when={ticket().ai_reply_pending && !ticket().ai_reply}
                    >
                      <ThreadEntry
                        id="ai-reply-pending"
                        aria-busy={!replyLate()}
                        ai
                        heading
                        pulse
                        bubbleClass="border border-dashed border-field-indigo-500/30 bg-field-indigo-50 text-base text-gray-900"
                      >
                        {pendingText()}
                      </ThreadEntry>
                    </Show>
                  </ol>

                  <Show when={isStaff()}>
                    <div class="mt-6 space-y-3 border-t border-gray-200 pt-4">
                      {/* Static, so it never covers what has focus */}
                      <Show when={pendingCards().length}>
                        <ul id="cards-waiting" class="space-y-2">
                          <For each={pendingCards()}>
                            {card => (
                              <li class="flex items-start gap-2 rounded-xl border border-field-marigold-500/40 bg-field-marigold-50 px-4 py-1 text-sm text-gray-900">
                                <Icon
                                  path={clock}
                                  class="mt-3.5 h-4 w-4 shrink-0 text-field-marigold-700"
                                  aria-hidden="true"
                                />
                                <p class="min-w-0 py-2.5 [overflow-wrap:anywhere]">
                                  Card waiting: {card.title}{" "}
                                  <span class="whitespace-nowrap">
                                    ·{" "}
                                    <a
                                      href={`#action-${card.id}`}
                                      onClick={e =>
                                        jump(e, `action-${card.id}`)
                                      }
                                      class={clsx(
                                        "-my-2.5 inline-flex min-h-[44px] items-center rounded px-1 align-middle font-semibold text-field-indigo-700 underline",
                                        focusRing
                                      )}
                                    >
                                      Go to it
                                    </a>
                                  </span>
                                </p>
                              </li>
                            )}
                          </For>
                        </ul>
                      </Show>
                      <div id="staff-tools">
                        <Show
                          when={preparing()}
                          fallback={
                            <div class="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                              <button
                                type="button"
                                id="prepare-action"
                                onClick={() => setPreparing(true)}
                                class={clsx(
                                  outlined,
                                  "bg-white text-field-indigo-700"
                                )}
                              >
                                Prepare an action
                              </button>
                              <Show
                                when={
                                  aiEnabled.data?.enabled &&
                                  !pendingCards().length
                                }
                              >
                                <button
                                  type="button"
                                  id="ask-ai-prepare"
                                  aria-busy={askAI.isLoading || undefined}
                                  aria-disabled={askAIBlocked() || undefined}
                                  aria-describedby={
                                    ticket().ai_busy ? "staff-note" : undefined
                                  }
                                  onClick={() =>
                                    askAIBlocked() ? undefined : askAI.mutate()
                                  }
                                  class={clsx(
                                    outlined,
                                    "bg-white text-field-indigo-700"
                                  )}
                                >
                                  <Label saving={askAI.isLoading}>
                                    Ask AI to prepare
                                  </Label>
                                </button>
                              </Show>
                            </div>
                          }
                        >
                          <PrepareAction
                            ticket={ticket()}
                            onClose={closePrepare}
                          />
                        </Show>
                        <p
                          id="staff-note"
                          role="status"
                          class="mt-2 text-sm text-field-indigo-700"
                        >
                          {AI_BUSY_TEXT[ticket().ai_busy] || staffNote()}
                        </p>
                        <Show when={askAI.isError}>
                          <p
                            role="alert"
                            class="mt-2 text-sm font-semibold text-red-700"
                          >
                            {errorText(askAI.error)}
                          </p>
                        </Show>
                      </div>
                    </div>
                  </Show>

                  <form
                    onSubmit={send}
                    class="mt-6 border-t border-gray-200 pt-4"
                  >
                    <label for="reply" class={fieldLabel}>
                      Write a reply
                    </label>
                    <textarea
                      id="reply"
                      rows="4"
                      value={reply()}
                      onInput={e => setReply(e.currentTarget.value)}
                      onKeyDown={e => {
                        if (e.key === "Enter" && (e.ctrlKey || e.metaKey))
                          send(e);
                      }}
                      aria-describedby="reply-hint"
                      placeholder="Type your reply…"
                      class={fieldClass}
                    />
                    <p id="reply-hint" class="mt-1 text-xs text-gray-600">
                      Press Ctrl + Enter (⌘ + Enter on a Mac) to send.
                    </p>
                    <FileInput
                      class="mt-3 !px-0"
                      name="attachment"
                      label="Attachment (optional)"
                      accept="image/*,application/pdf"
                      value={attachment()}
                      onInput={e => chooseAttachment(e.target.files[0])}
                      error={attachmentError()}
                      subLabel="Images or PDF, up to 10 MB"
                    />
                    <Show when={attachment()}>
                      <div class="mt-2 flex items-center gap-2 text-sm text-gray-900">
                        <span class="truncate">
                          Selected: {attachment().name}
                        </span>
                        <button
                          type="button"
                          class="min-h-[44px] px-2 font-semibold text-red-700 underline"
                          onClick={() => setAttachment(null)}
                        >
                          Remove
                        </button>
                      </div>
                    </Show>
                    <Show when={replyError()}>
                      <div class="mt-3">
                        <ErrorAlert text={replyError()} />
                      </div>
                    </Show>
                    <div class="mt-4 flex justify-end">
                      <Button
                        type="submit"
                        id="send-reply"
                        disabled={replyMutation.isLoading || !reply().trim()}
                      >
                        {replyMutation.isLoading ? "Sending…" : "Send reply"}
                      </Button>
                    </div>
                  </form>
                </Card>
              </div>
            </div>
          </Match>
        </Switch>
      </Show>

      <Modal
        ref={el => (deleteDialog = el)}
        title={
          <span class="font-display font-bold text-gray-900">
            Delete this reply?
          </span>
        }
        close={() => deleteDialog.close()}
      >
        <p class="text-sm">
          It's removed from the ticket for everyone. Anyone already emailed
          keeps their copy.
        </p>
        <Show when={deleteMutation.isError}>
          <p role="alert" class="mt-2 text-sm text-red-700">
            {deleteMutation.error?.message}
          </p>
        </Show>
        <div class="mt-4 flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => deleteDialog.close()}>
            Cancel
          </Button>
          <Button
            variant="danger"
            id="confirm-delete-reply"
            disabled={deleteMutation.isLoading}
            onClick={() => deleteMutation.mutate(deleting().id)}
          >
            Delete
          </Button>
        </div>
      </Modal>
    </div>
  );
};

export default TicketDetail;
