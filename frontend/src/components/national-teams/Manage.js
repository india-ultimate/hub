import { A } from "@solidjs/router";
import { createQuery, useQueryClient } from "@tanstack/solid-query";
import { createMemo, createSignal, For, Show } from "solid-js";

import {
  card,
  Field,
  focusRing,
  input,
  primaryButton,
  secondaryButton
} from "../../committees";
import {
  dangerOutline,
  DOT,
  eventLine,
  focusSoon,
  linkClass,
  peopleText,
  stateCounts
} from "../../nationalTeams";
import {
  createManageSquad,
  deleteManageEvent,
  fetchManageEvents,
  importWfdfEvent,
  saveManageEvent
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import ConfirmDialog from "../ConfirmDialog";
import EventForm from "./EventForm";
import SquadForm from "./SquadForm";

const reportName = (report, events) =>
  events.find(e => e.slug === report.event_slug)?.name ?? "the event";

const openEvent = slug => {
  const heading = document.getElementById(`event-${slug}`);
  heading?.scrollIntoView();
  heading?.focus();
};

const ImportBox = props => {
  const [url, setUrl] = createSignal("");
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");
  const [report, setReport] = createSignal(null);

  const run = async e => {
    e.preventDefault();
    setError("");
    setReport(null);
    setBusy(true);
    try {
      const result = await importWfdfEvent(url().trim());
      await props.refresh();
      setReport({ ...result, name: reportName(result, props.events()) });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section class={card} aria-labelledby="import-heading">
      <h2
        id="import-heading"
        tabindex="-1"
        class="mb-3 text-xl font-semibold text-gray-900 dark:text-white"
      >
        Import from WFDF
      </h2>
      <form class="flex flex-col gap-3 sm:flex-row sm:items-end" onSubmit={run}>
        <Field id="wfdf-url" label="WFDF results link" class="flex-1">
          <input
            id="wfdf-url"
            type="url"
            required
            value={url()}
            onInput={e => setUrl(e.currentTarget.value)}
            aria-describedby="wfdf-url-help"
            class={input}
          />
          <p
            id="wfdf-url-help"
            class="mt-1 text-xs text-gray-600 dark:text-gray-300"
          >
            Paste a results.wfdf.sport event link
          </p>
        </Field>
        <button
          type="submit"
          class={`${primaryButton} sm:mb-6`}
          disabled={busy()}
        >
          {busy() ? "Importing…" : "Import"}
        </button>
      </form>
      <Show when={error()}>
        <p role="alert" class="mt-2 text-sm text-red-700 dark:text-red-400">
          {error()}
        </p>
      </Show>
      <Show when={report()}>
        {r => (
          <div
            role={r().error ? "alert" : "status"}
            class={`mt-3 rounded-lg p-3 text-sm ${
              r().error
                ? "bg-red-50 text-red-900 dark:bg-red-900/30 dark:text-red-100"
                : "bg-green-50 text-green-900 dark:bg-green-900/30 dark:text-green-100"
            }`}
          >
            <Show
              when={!r().error}
              fallback={<p class="font-medium">{r().error}</p>}
            >
              <p class="font-medium">
                Imported {r().name} ({r().created.length + r().updated.length}{" "}
                {r().created.length + r().updated.length === 1
                  ? "squad"
                  : "squads"}
                )
              </p>
              <ul class="mt-1 space-y-0.5">
                <For each={stateCounts(r().counts)}>
                  {({ state, text }) => (
                    <li class="flex items-center gap-1.5">
                      <span
                        aria-hidden="true"
                        class={`h-2 w-2 rounded-full ${DOT[state]}`}
                      />
                      {text}
                    </li>
                  )}
                </For>
              </ul>
              <button
                type="button"
                class={`mt-1 ${linkClass}`}
                onClick={() => openEvent(r().event_slug)}
              >
                Open squads to sort
              </button>
            </Show>
            <Show when={r().missing?.length}>
              <p class="mt-1">
                No longer on WFDF, left in place: {r().missing.join("; ")}
              </p>
            </Show>
            <Show when={r().skipped.length}>
              <p class="mt-1">Skipped: {r().skipped.join("; ")}</p>
            </Show>
          </div>
        )}
      </Show>
    </section>
  );
};

const SquadLine = props => (
  <li>
    <A
      href={`/national-teams/manage/${props.squad.slug}`}
      class={`flex min-h-[44px] items-center justify-between gap-3 px-4 py-2 hover:bg-gray-50 dark:hover:bg-gray-700 ${focusRing}`}
    >
      <span class="min-w-0 font-medium text-gray-900 dark:text-white">
        {props.squad.name}
      </span>
      <span
        class={`min-w-0 flex-none whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ${
          props.squad.needs_work
            ? "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200"
            : "bg-gray-100 text-gray-800 dark:bg-gray-700 dark:text-gray-200"
        }`}
      >
        {props.squad.needs_work
          ? `${props.squad.needs_work} to sort`
          : peopleText(props.squad.member_count)}
      </span>
    </A>
  </li>
);

const EventCard = props => {
  const queryClient = useQueryClient();
  const e = () => props.event;
  const [panel, setPanel] = createSignal("");
  const [deleteError, setDeleteError] = createSignal("");
  let editToggle;
  let squadToggle;
  const close = () => {
    const opener = panel() === "edit" ? editToggle : squadToggle;
    setPanel("");
    opener?.focus();
  };
  const toggle = (name, first) => {
    setPanel(p => (p === name ? "" : name));
    setDeleteError("");
    if (panel()) focusSoon(first);
  };

  const askDelete = event =>
    props.ask({
      title: "Delete event",
      message: `Delete ${event.name} with its ${event.squads.length} squads and everyone in them? This can't be undone.`,
      confirm: "Delete event",
      danger: true,
      run: async () => {
        try {
          await deleteManageEvent(event.slug);
        } catch (err) {
          setDeleteError(err.message);
          return;
        }
        queryClient.removeQueries({ queryKey: ["national-team"] });
        props.refresh();
        focusSoon("import-heading");
      }
    });

  return (
    <section class={card} aria-labelledby={`event-${e().slug}`}>
      <div class="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2
            id={`event-${e().slug}`}
            tabindex="-1"
            class="text-xl font-semibold text-blue-700 dark:text-white"
          >
            {e().name}
          </h2>
          <p class="text-sm text-gray-600 dark:text-gray-400">
            {eventLine(e())}
          </p>
        </div>
        <div class="flex flex-wrap gap-2">
          <button
            ref={editToggle}
            type="button"
            class={secondaryButton}
            aria-expanded={panel() === "edit"}
            onClick={() => toggle("edit", `edit-${e().slug}-name`)}
          >
            Edit event
          </button>
          <button
            ref={squadToggle}
            type="button"
            class={secondaryButton}
            aria-expanded={panel() === "squad"}
            onClick={() => toggle("squad", `squad-${e().slug}-division`)}
          >
            Add squad
          </button>
        </div>
      </div>
      <Show when={panel() === "edit"}>
        <div class="mt-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-900/40">
          <EventForm
            idPrefix={`edit-${e().slug}`}
            event={e()}
            label="Save event"
            save={data => saveManageEvent({ slug: e().slug, ...data })}
            done={() => {
              props.refresh();
              close();
            }}
            cancel={close}
          >
            <button
              type="button"
              class={`${dangerOutline} mr-auto`}
              onClick={() => askDelete(e())}
            >
              Delete event
            </button>
          </EventForm>
          <Show when={deleteError()}>
            <p role="alert" class="mt-2 text-sm text-red-700 dark:text-red-400">
              {deleteError()}
            </p>
          </Show>
        </div>
      </Show>
      <Show when={panel() === "squad"}>
        <div class="mt-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-900/40">
          <SquadForm
            idPrefix={`squad-${e().slug}`}
            label="Add squad"
            save={data => createManageSquad({ event: e().slug, ...data })}
            done={() => {
              props.refresh();
              close();
            }}
            cancel={close}
          />
        </div>
      </Show>
      <ul class="mt-3 divide-y divide-gray-200 rounded-lg border border-gray-200 dark:divide-gray-700 dark:border-gray-700">
        <For
          each={e().squads}
          fallback={
            <li class="px-4 py-3 text-sm text-gray-600 dark:text-gray-400">
              No squads yet.
            </li>
          }
        >
          {squad => <SquadLine squad={squad} />}
        </For>
      </ul>
    </section>
  );
};

// Staff and the national teams committee: import, add and open squads.
const Manage = () => {
  const queryClient = useQueryClient();
  const query = createQuery(() => ["manage-events"], fetchManageEvents);
  const events = () => query.data ?? [];
  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["manage-events"] }),
      queryClient.invalidateQueries({ queryKey: ["national-teams"] }),
      queryClient.invalidateQueries({ queryKey: ["national-team"] })
    ]);
  const [creating, setCreating] = createSignal(false);
  let newToggle;
  const closeCreating = () => {
    setCreating(false);
    newToggle?.focus();
  };
  const toggleCreating = () => {
    setCreating(!creating());
    if (creating()) focusSoon("new-event-name");
  };
  const slugs = createMemo(() => events().map(e => e.slug));
  const [request, setRequest] = createSignal(null);

  return (
    <div class="mx-auto max-w-3xl space-y-6">
      <div>
        <A href="/national-teams" class={`${linkClass} gap-1`}>
          <span aria-hidden="true">←</span> All squads
        </A>
        <h1 class="text-4xl font-bold text-blue-700 dark:text-white">
          Manage squads
        </h1>
      </div>
      <ImportBox events={events} refresh={refresh} />
      <div>
        <button
          ref={newToggle}
          type="button"
          class={secondaryButton}
          aria-expanded={creating()}
          onClick={toggleCreating}
        >
          New event
        </button>
        <Show when={creating()}>
          <div class={`${card} mt-3`}>
            <EventForm
              idPrefix="new-event"
              label="Add event"
              save={saveManageEvent}
              done={() => {
                refresh();
                closeCreating();
              }}
              cancel={closeCreating}
            />
          </div>
        </Show>
      </div>
      <Show when={query.isLoading}>
        <Loading label="Loading events">
          <Bar class="h-40 w-full !rounded-xl" />
        </Loading>
      </Show>
      <Show when={query.isError}>
        <p role="alert" class="mb-3 text-red-700 dark:text-red-400">
          Couldn't load the events. Please try again.
        </p>
        <button
          type="button"
          class={secondaryButton}
          onClick={() => query.refetch()}
        >
          Try again
        </button>
      </Show>
      <For each={slugs()}>
        {slug => {
          const event = createMemo(
            previous => events().find(e => e.slug === slug) ?? previous
          );
          return (
            <EventCard event={event()} ask={setRequest} refresh={refresh} />
          );
        }}
      </For>
      <ConfirmDialog request={request} close={() => setRequest(null)} />
    </div>
  );
};

export default Manage;
