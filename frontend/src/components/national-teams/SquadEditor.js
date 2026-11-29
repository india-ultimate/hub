import { A, useNavigate, useParams } from "@solidjs/router";
import { createQuery, useQueryClient } from "@tanstack/solid-query";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  onCleanup,
  Show,
  untrack
} from "solid-js";

import { card, secondaryButton } from "../../committees";
import {
  chip,
  countStates,
  dangerOutline,
  DOT,
  eventLine,
  focusSoon,
  linkClass,
  needsWork,
  peopleText,
  placingText,
  retryUnlessMissing,
  stateCounts
} from "../../nationalTeams";
import {
  deleteManageSquad,
  deleteSquadMember,
  fetchManageSquad,
  updateManageSquad,
  updateSquadMember
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import ConfirmDialog from "../ConfirmDialog";
import Error404 from "../Error404";
import MemberRow from "./MemberRow";
import PasteNames from "./PasteNames";
import SquadForm from "./SquadForm";

// Fix who each person is in one squad, and add or change people.
const SquadEditor = () => {
  const params = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const key = () => ["manage-squad", params.slug];
  const query = createQuery(key, () => fetchManageSquad(params.slug), {
    retry: retryUnlessMissing,
    staleTime: 0
  });
  const squad = () => query.data;
  const members = () => squad()?.members ?? [];

  const [onlyWork, setOnlyWork] = createSignal(false);
  const [editing, setEditing] = createSignal(false);
  const [request, setRequest] = createSignal(null);
  const [announcement, setAnnouncement] = createSignal("");
  const [deleteError, setDeleteError] = createSignal("");
  const [pasteFirst, setPasteFirst] = createSignal(false);
  // The person just sorted stays in place, with an Undo, until the next change.
  const [last, setLast] = createSignal(null);
  let lastTimer;
  const remember = value => {
    clearTimeout(lastTimer);
    setLast(value);
    if (value) {
      lastTimer = setTimeout(() => {
        const row = document.getElementById(`member-${value.id}`);
        const focused = row?.contains(document.activeElement);
        setLast(null);
        const person = members().find(m => m.id === value.id);
        if (focused && onlyWork() && person && !needsWork(person)) {
          focusNext(value.id);
        }
      }, 10000);
    }
  };
  const shown = () =>
    onlyWork()
      ? members().filter(m => needsWork(m) || m.id === last()?.id)
      : members();
  // Rows are kept by id, so a refetch does not rebuild an open panel.
  const shownIds = createMemo(() => shown().map(m => m.id));

  // Start on the people still to sort: from the first data on screen (cached
  // or fetched), and once more when the fresh copy arrives, unless the editor
  // has already clicked or typed on the page.
  let seededFrom = 0;
  let touched = false;
  createEffect(() => {
    const stage = query.isFetchedAfterMount ? 2 : squad() ? 1 : 0;
    if (stage > seededFrom && squad()) {
      seededFrom = stage;
      if (touched && stage === 2) return;
      setOnlyWork(members().some(needsWork));
      setPasteFirst(!members().length);
    }
  });
  onCleanup(() => clearTimeout(lastTimer));

  const announce = text => {
    setAnnouncement("");
    queueMicrotask(() => setAnnouncement(text));
  };

  const refresh = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: key() }),
      queryClient.invalidateQueries({ queryKey: ["manage-events"] }),
      queryClient.invalidateQueries({ queryKey: ["national-teams"] }),
      queryClient.invalidateQueries({ queryKey: ["national-team"] })
    ]);

  // Keep keyboard users' place: the next row still needing work, else the summary.
  const focusNext = id => {
    const all = members();
    const after = all.findIndex(m => m.id === id);
    const todo = all.filter(needsWork);
    const next =
      todo.find(m => all.indexOf(m) > after) ?? (todo.length ? todo[0] : null);
    setTimeout(() =>
      document
        .getElementById(next ? `member-${next.id}` : "squad-summary")
        ?.focus()
    );
  };

  // After removing someone: the row that took their place, else the summary.
  const focusAfterRemove = (id, all) => {
    const at = all.findIndex(m => m.id === id);
    const next = all[at + 1] ?? all[at - 1];
    focusSoon(next ? `member-${next.id}` : "squad-summary");
  };

  // What puts a person back as they were: their own link or status when an
  // editor set it, else the suggestions the matcher had made.
  const restore = member =>
    member.set_by_editor
      ? member.player
        ? { player_id: member.player.id }
        : { status: member.status === "name_only" ? "name_only" : "none" }
      : { status: "auto" };

  const act = member => async (data, message) => {
    const undo = restore(member);
    await updateSquadMember({ id: member.id, ...data });
    remember({
      id: member.id,
      message,
      undo: async () => {
        await updateSquadMember({ id: member.id, ...undo });
        remember(null);
        await refresh();
        announce(`Undone: ${member.name}.`);
        focusSoon(`member-${member.id}`);
      }
    });
    await refresh();
    announce(`${message} Undo is on that row for 10 seconds.`);
    const now = members().find(m => m.id === member.id);
    if (now && needsWork(now)) focusSoon(`member-${member.id}`);
    else focusNext(member.id);
  };
  const isShown = id => untrack(shownIds).includes(id);
  const edit = member => async data => {
    remember(null);
    await updateSquadMember({ id: member.id, ...data });
    await refresh();
    announce(`Saved ${data.name}.`);
    if (!isShown(member.id)) focusNext(member.id);
  };
  const saveDetails = async data => {
    await updateManageSquad({ slug: params.slug, ...data });
    await refresh();
  };
  const askRemove = (member, report) =>
    setRequest({
      title: "Remove from squad",
      message: `Remove ${member.name} from ${squad().name}?`,
      confirm: "Remove",
      danger: true,
      run: async () => {
        remember(null);
        try {
          const next = shown();
          await deleteSquadMember(member.id);
          await refresh();
          announce(`Removed ${member.name}.`);
          focusAfterRemove(member.id, next);
        } catch (e) {
          report(e.message);
        }
      }
    });
  const askDeleteSquad = () =>
    setRequest({
      title: "Delete squad",
      message: `Delete ${squad().name} at ${squad().event.name} and its ${members().length} people? This can't be undone.`,
      confirm: "Delete squad",
      danger: true,
      run: async () => {
        setDeleteError("");
        try {
          await deleteManageSquad(params.slug);
        } catch (e) {
          setDeleteError(e.message);
          return;
        }
        navigate("/national-teams/manage");
        queryClient.removeQueries({ queryKey: key() });
        queryClient.removeQueries({ queryKey: ["national-team"] });
        refresh();
      }
    });

  let editToggle;
  const closeEditing = () => {
    setEditing(false);
    editToggle?.focus();
  };
  const toggleEditing = () => {
    setEditing(!editing());
    setDeleteError("");
    if (editing()) focusSoon("edit-squad-division");
  };
  const addPeople = () => {
    document.getElementById("paste-heading")?.scrollIntoView();
    focusSoon("paste-names");
  };
  return (
    <Show
      when={!(query.isError && !query.data)}
      fallback={
        <Show
          when={query.error?.status === 404}
          fallback={
            <div>
              <p role="alert" class="mb-3 text-red-700 dark:text-red-400">
                Couldn't load this squad. Try again later.
              </p>
              <button
                type="button"
                class={secondaryButton}
                onClick={() => query.refetch()}
              >
                Try again
              </button>
            </div>
          }
        >
          <Error404 />
        </Show>
      }
    >
      <Show when={query.isLoading}>
        <Loading label="Loading squad" class="mx-auto max-w-4xl">
          <Bar class="h-10 w-72 max-w-full" />
          <Bar class="mt-6 h-64 w-full !rounded-xl" />
        </Loading>
      </Show>
      <Show when={squad()}>
        <div
          class="mx-auto max-w-4xl pb-32"
          onPointerDown={() => (touched = true)}
          onKeyDown={() => (touched = true)}
        >
          <nav aria-label="Breadcrumb" class="flex flex-wrap gap-x-2">
            <A href="/national-teams/manage" class={`${linkClass} gap-1`}>
              <span aria-hidden="true">←</span> Manage squads
            </A>
          </nav>
          <div class="mt-4 flex flex-col gap-8">
            <div class={card}>
              <div class="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h1 class="text-3xl font-bold text-blue-700 dark:text-white">
                    {squad().name} · {squad().event.name}
                  </h1>
                  <p class="mt-1 text-sm text-gray-700 dark:text-gray-300">
                    {[eventLine(squad().event), placingText(squad().placing)]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  <div class="mt-2 flex flex-wrap gap-2">
                    <span class={chip}>{squad().division}</span>
                    <span class={chip}>{squad().age}</span>
                    <span class={chip}>{squad().surface}</span>
                  </div>
                </div>
                <Show when={members().length}>
                  <button
                    type="button"
                    class={secondaryButton}
                    onClick={addPeople}
                  >
                    + Add or paste names
                  </button>
                </Show>
              </div>
              <p class="mt-2 flex flex-wrap items-center gap-x-4 text-sm">
                <A href={`/national-teams/${params.slug}`} class={linkClass}>
                  View public page
                </A>
                <Show when={squad().event.wfdf_url}>
                  <a
                    href={squad().event.wfdf_url}
                    target="_blank"
                    rel="noopener"
                    class={linkClass}
                  >
                    WFDF results ↗
                    <span class="sr-only"> (opens in a new tab)</span>
                  </a>
                </Show>
                <button
                  ref={editToggle}
                  type="button"
                  class={linkClass}
                  aria-expanded={editing()}
                  onClick={toggleEditing}
                >
                  Edit details
                </button>
              </p>
              <Show when={editing()}>
                <div class="mt-3 rounded-lg bg-gray-50 p-3 dark:bg-gray-900/40">
                  <SquadForm
                    idPrefix="edit-squad"
                    squad={squad()}
                    label="Save details"
                    save={saveDetails}
                    done={closeEditing}
                    cancel={closeEditing}
                  >
                    <button
                      type="button"
                      class={`${dangerOutline} mr-auto`}
                      onClick={askDeleteSquad}
                    >
                      Delete squad
                    </button>
                  </SquadForm>
                  <Show when={deleteError()}>
                    <p
                      role="alert"
                      class="mt-2 text-sm text-red-700 dark:text-red-400"
                    >
                      {deleteError()}
                    </p>
                  </Show>
                </div>
              </Show>
              <label class="mt-2 inline-flex min-h-[44px] cursor-pointer items-center gap-2 text-sm text-gray-900 dark:text-white">
                <input
                  type="checkbox"
                  checked={onlyWork()}
                  onChange={e => setOnlyWork(e.currentTarget.checked)}
                  class="h-5 w-5 rounded border-gray-300 text-blue-700 focus:ring-blue-500"
                />
                Only people still to sort
              </label>
              <div class="sticky top-0 z-10 rounded-lg bg-gray-50 px-3 py-2 text-xs text-gray-900 dark:bg-gray-900 dark:text-white sm:text-sm">
                <p
                  id="squad-summary"
                  tabindex="-1"
                  class="flex flex-wrap items-center gap-x-3 gap-y-1 rounded font-medium focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  <span>{peopleText(members().length)}</span>
                  <For each={stateCounts(countStates(members()))}>
                    {({ state, text }) => (
                      <span class="inline-flex items-center gap-1.5">
                        <span
                          aria-hidden="true"
                          class={`h-2 w-2 rounded-full ${DOT[state]}`}
                        />
                        {text}
                      </span>
                    )}
                  </For>
                </p>
              </div>
              <p role="status" aria-live="polite" class="sr-only">
                {announcement()}
              </p>
              <ul class="mt-2 divide-y divide-gray-100 rounded-xl border border-gray-200 dark:divide-gray-700 dark:border-gray-700">
                <For
                  each={shownIds()}
                  fallback={
                    <li class="px-3 py-4 text-sm text-gray-700 dark:text-gray-300">
                      {members().length
                        ? "Everyone is sorted."
                        : "No one in this squad yet. Add people above."}
                    </li>
                  }
                >
                  {id => {
                    const member = createMemo(
                      previous => members().find(m => m.id === id) ?? previous
                    );
                    return (
                      <MemberRow
                        member={member()}
                        act={(data, message) => act(member())(data, message)}
                        edit={data => edit(member())(data)}
                        notice={last()?.id === id ? last() : null}
                        remove={report => askRemove(member(), report)}
                      />
                    );
                  }}
                </For>
              </ul>
            </div>
            <div classList={{ "order-first": pasteFirst() }}>
              <PasteNames
                slug={params.slug}
                members={members()}
                showAll={() => setOnlyWork(false)}
                refresh={refresh}
              />
            </div>
          </div>
          <ConfirmDialog request={request} close={() => setRequest(null)} />
        </div>
      </Show>
    </Show>
  );
};

export default SquadEditor;
