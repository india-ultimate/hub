import { A } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { chevronDown, chevronUp } from "solid-heroicons/outline";
import { createEffect, createSignal, For, onCleanup, Show } from "solid-js";

import { count, LINKS, percent } from "../../partners";
import {
  addTournamentPartner,
  fetchPartnerCatalog,
  fetchTournamentPartners,
  removePlacement,
  reorderPlacements,
  updatePlacement
} from "../../queries";
import PartnerForm from "./PartnerForm";
import PartnerLogo from "./PartnerLogo";

const field =
  "block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white";
const small =
  "inline-flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg border border-gray-300 px-3 text-sm font-medium text-gray-900 hover:bg-gray-100 disabled:opacity-40 dark:border-gray-600 dark:text-white dark:hover:bg-gray-700";
const primary =
  "min-h-[44px] rounded-lg bg-blue-700 px-5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400";

const RoleFields = props => (
  <div class="grid gap-2 md:grid-cols-2">
    <div>
      <label
        class="mb-1 block text-xs font-medium text-gray-600 dark:text-gray-400"
        for={`${props.id}-role`}
      >
        Role<span class="sr-only"> for {props.name}</span>
      </label>
      <input
        id={`${props.id}-role`}
        class={field}
        value={props.role}
        onInput={e => props.onRole(e.currentTarget.value)}
        placeholder="e.g. Medical partner"
        maxlength="40"
        required
      />
    </div>
    <div>
      <label
        class="mb-1 block text-xs font-medium text-gray-600 dark:text-gray-400"
        for={`${props.id}-note`}
      >
        Note on the page (optional)
        <span class="sr-only"> for {props.name}</span>
      </label>
      <input
        id={`${props.id}-note`}
        class={field}
        value={props.note}
        onInput={e => props.onNote(e.currentTarget.value)}
        placeholder="e.g. At the medical tent all weekend"
        maxlength="80"
      />
    </div>
  </div>
);

const PlacementRow = props => {
  const p = () => props.placement;
  const [role, setRole] = createSignal(p().role);
  const [note, setNote] = createSignal(p().note);
  const [confirming, setConfirming] = createSignal(false);
  const [editingPartner, setEditingPartner] = createSignal(false);
  const changed = () => role() !== p().role || note() !== p().note;
  const clicks = () =>
    Object.keys(LINKS)
      .filter(kind => p().partner[`${kind}_url`])
      .map(kind => `${LINKS[kind].label} ${p().clicks[kind] ?? 0}`)
      .join(" · ");

  return (
    <li class="border-t border-gray-200 py-4 dark:border-gray-700">
      <div class="flex flex-wrap items-center gap-3">
        <div class="flex h-12 w-20 shrink-0 items-center justify-center rounded-lg border border-gray-200 bg-white p-1">
          <PartnerLogo
            partner={p().partner}
            class="max-h-10 max-w-full object-contain"
          />
        </div>
        <div class="min-w-0 flex-1">
          <p class="font-semibold text-gray-900 dark:text-white">
            {p().partner.name}
            <Show when={p().added_by_iu}>
              <span class="ml-2 rounded-full bg-blue-100 px-2 py-0.5 text-xs font-semibold text-blue-800">
                IU partner
              </span>
            </Show>
          </p>
          <p class="text-sm text-gray-600 dark:text-gray-400">
            Clicks: {clicks()}
          </p>
        </div>
        <div class="flex gap-1">
          <button
            type="button"
            class={small}
            aria-label={`Move ${p().partner.name} up`}
            data-move={`${p().id}:-1`}
            disabled={props.first || props.busy}
            onClick={() => props.onMove(-1)}
          >
            <Icon path={chevronUp} class="h-5 w-5" aria-hidden="true" />
          </button>
          <button
            type="button"
            class={small}
            aria-label={`Move ${p().partner.name} down`}
            data-move={`${p().id}:1`}
            disabled={props.last || props.busy}
            onClick={() => props.onMove(1)}
          >
            <Icon path={chevronDown} class="h-5 w-5" aria-hidden="true" />
          </button>
        </div>
      </div>
      <Show
        when={p().editable}
        fallback={
          <p class="mt-2 text-sm text-gray-900 dark:text-white">
            {p().role}
            <Show when={p().note}> · {p().note}</Show>
            <span class="block text-xs text-gray-600 dark:text-gray-400">
              Added by India Ultimate. Ask IU staff to change it.
            </span>
          </p>
        }
      >
        <div class="mt-3">
          <RoleFields
            id={`placement-${p().id}`}
            name={p().partner.name}
            role={role()}
            note={note()}
            onRole={setRole}
            onNote={setNote}
          />
        </div>
        <div class="mt-2 flex flex-wrap gap-2">
          <Show when={changed()}>
            <button
              type="button"
              class={primary}
              disabled={props.busy || !role().trim()}
              onClick={() => props.onSave({ role: role(), note: note() })}
            >
              Save
            </button>
          </Show>
          <Show when={p().partner.editable && !editingPartner()}>
            <button
              type="button"
              class={small}
              onClick={() => setEditingPartner(true)}
            >
              Edit partner
            </button>
          </Show>
          <Show
            when={confirming()}
            fallback={
              <button
                type="button"
                class={`${small} text-red-700 dark:text-red-400`}
                onClick={() => setConfirming(true)}
                aria-label={`Remove ${p().partner.name}`}
              >
                Remove
              </button>
            }
          >
            <span class="inline-flex items-center gap-2 text-sm text-gray-900 dark:text-white">
              Take {p().partner.name} off this tournament?
              <button
                type="button"
                class="min-h-[44px] rounded-lg bg-red-700 px-4 text-sm font-medium text-white hover:bg-red-800"
                disabled={props.busy}
                onClick={() => props.onRemove()}
                aria-label={`Remove ${p().partner.name}`}
              >
                Remove
              </button>
              <button
                type="button"
                class={small}
                onClick={() => setConfirming(false)}
              >
                Keep
              </button>
            </span>
          </Show>
        </div>
      </Show>
      <Show when={editingPartner()}>
        <PartnerForm
          partner={p().partner}
          onSaved={() => {
            setEditingPartner(false);
            props.onChanged();
          }}
          onCancel={() => setEditingPartner(false)}
        />
      </Show>
    </li>
  );
};

const AddPartner = props => {
  const [open, setOpen] = createSignal(false);
  const [text, setText] = createSignal("");
  const [search, setSearch] = createSignal("");
  let typing;
  onCleanup(() => clearTimeout(typing));
  const type = value => {
    setText(value);
    clearTimeout(typing);
    typing = setTimeout(() => setSearch(value.trim()), 250);
  };
  const pending = () => text().trim() !== search() || catalog.isFetching;
  const [picked, setPicked] = createSignal(null);
  const [creating, setCreating] = createSignal(false);
  const [role, setRole] = createSignal("");
  const [note, setNote] = createSignal("");
  const [error, setError] = createSignal("");

  const catalog = createQuery({
    queryKey: () => ["partner-catalog", search()],
    queryFn: () => fetchPartnerCatalog(search()),
    keepPreviousData: true,
    get enabled() {
      return open() && !picked() && !creating();
    }
  });

  const reset = () => {
    setOpen(false);
    clearTimeout(typing);
    setText("");
    setSearch("");
    setPicked(null);
    setCreating(false);
    setRole("");
    setNote("");
    setError("");
  };

  const add = createMutation({
    mutationFn: addTournamentPartner,
    onSuccess: () => {
      reset();
      props.onChanged();
    },
    onError: e => setError(e.message)
  });

  return (
    <div class="mt-4">
      <Show
        when={open()}
        fallback={
          <button type="button" class={primary} onClick={() => setOpen(true)}>
            + Add partner
          </button>
        }
      >
        <Show when={picked()}>
          <form
            class="space-y-3 rounded-lg border border-gray-200 p-4 dark:border-gray-700"
            onSubmit={e => {
              e.preventDefault();
              add.mutate({
                tournamentId: props.tournamentId,
                partnerId: picked().id,
                role: role().trim(),
                note: note().trim()
              });
            }}
          >
            <p class="font-semibold text-gray-900 dark:text-white">
              Add {picked().name}
            </p>
            <RoleFields
              id="new-placement"
              name={picked().name}
              role={role()}
              note={note()}
              onRole={setRole}
              onNote={setNote}
            />
            <Show when={error()}>
              <p role="alert" class="text-sm text-red-600">
                {error()}
              </p>
            </Show>
            <div class="flex gap-2">
              <button
                type="submit"
                class={primary}
                disabled={add.isLoading || !role().trim()}
              >
                Add to tournament
              </button>
              <button type="button" class={small} onClick={reset}>
                Cancel
              </button>
            </div>
          </form>
        </Show>
        <Show when={creating()}>
          <PartnerForm
            name={text().trim()}
            onSaved={partner => {
              setCreating(false);
              setPicked(partner);
            }}
            onCancel={reset}
          />
        </Show>
        <Show when={!picked() && !creating()}>
          <label class="sr-only" for="partner-search">
            Search partners
          </label>
          <input
            id="partner-search"
            type="search"
            class={field}
            placeholder="Search partners, like Star Health"
            value={text()}
            onInput={e => type(e.currentTarget.value)}
            autocomplete="off"
          />
          <p
            aria-live="polite"
            class="mt-2 text-sm text-gray-600 dark:text-gray-400"
          >
            {catalog.isError
              ? "Couldn't search the partners. Try again."
              : pending()
                ? "Searching…"
                : ""}
          </p>
          <ul
            class={`mt-2 divide-y divide-gray-200 rounded-lg border border-gray-200 transition-opacity duration-150 motion-reduce:transition-none dark:divide-gray-700 dark:border-gray-700 ${pending() ? "opacity-60" : ""}`}
          >
            <For each={catalog.data ?? []}>
              {partner => (
                <li>
                  <button
                    type="button"
                    class="flex min-h-[44px] w-full items-center justify-between gap-3 px-3 text-left text-sm text-gray-900 hover:bg-gray-50 dark:text-white dark:hover:bg-gray-700"
                    onClick={() => setPicked(partner)}
                  >
                    <span class="font-medium">{partner.name}</span>
                    <span class="text-xs text-gray-600 dark:text-gray-400">
                      used at {partner.used_at}{" "}
                      {partner.used_at === 1 ? "event" : "events"}
                    </span>
                  </button>
                </li>
              )}
            </For>
            <li>
              <button
                type="button"
                class="flex min-h-[44px] w-full items-center px-3 text-left text-sm font-semibold text-blue-700 hover:bg-gray-50 dark:text-blue-400 dark:hover:bg-gray-700"
                onClick={() => setCreating(true)}
              >
                + New partner{text().trim() ? ` "${text().trim()}"` : ""}
              </button>
            </li>
          </ul>
          <button type="button" class={`${small} mt-2`} onClick={reset}>
            Cancel
          </button>
        </Show>
      </Show>
    </div>
  );
};

const PartnersPanel = props => {
  const queryClient = useQueryClient();
  const [error, setError] = createSignal("");

  const panel = createQuery({
    queryKey: () => ["tournament-partners", props.tournamentId],
    queryFn: () => fetchTournamentPartners(props.tournamentId),
    get enabled() {
      return Boolean(props.tournamentId);
    }
  });

  const changed = () => {
    setError("");
    queryClient.invalidateQueries({
      queryKey: ["tournament-partners", props.tournamentId]
    });
    queryClient.invalidateQueries({ queryKey: ["tournaments"] });
    queryClient.invalidateQueries({ queryKey: ["partner-catalog"] });
  };
  const failed = e => setError(e.message);

  const save = createMutation({
    mutationFn: updatePlacement,
    onSuccess: changed,
    onError: failed
  });
  const remove = createMutation({
    mutationFn: removePlacement,
    onSuccess: changed,
    onError: failed
  });
  const reorder = createMutation({
    mutationFn: reorderPlacements,
    onSuccess: changed,
    onError: e => {
      refocus = null;
      failed(e);
    }
  });
  const busy = () => save.isLoading || remove.isLoading || reorder.isLoading;

  // A moved row is re-placed in the list, which drops focus from its button:
  // put it back once the list shows the new order.
  let refocus = null;
  createEffect(() => {
    const order = panel.data?.placements.map(p => p.id).join();
    if (!refocus || order !== refocus.order) return;
    const { id, step } = refocus;
    refocus = null;
    const button = [step, -step]
      .map(s => document.querySelector(`[data-move="${id}:${s}"]`))
      .find(b => b && !b.disabled);
    button?.focus();
  });

  const move = (index, step) => {
    const ids = panel.data.placements.map(p => p.id);
    const id = ids[index];
    [ids[index], ids[index + step]] = [ids[index + step], ids[index]];
    refocus = { id, step, order: ids.join() };
    reorder.mutate({ tournamentId: props.tournamentId, ids });
  };

  return (
    <section
      aria-labelledby="partners-panel-title"
      class="my-6 rounded-lg border border-gray-200 p-4 dark:border-gray-700"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 id="partners-panel-title" class="text-xl font-bold text-blue-500">
          Partners
        </h2>
        <A
          href={`/partners?tournament=${props.tournamentId}`}
          class="inline-flex min-h-[44px] items-center text-sm font-semibold text-blue-700 hover:underline dark:text-blue-400"
        >
          Open report
        </A>
      </div>
      <p class="text-sm text-gray-600 dark:text-gray-400">
        Sponsors shown on the tournament page, in this order, with a link to
        their shop, website or Instagram.
      </p>
      <Show when={panel.isLoading}>
        <p class="mt-3 text-sm text-gray-600 dark:text-gray-400">
          Loading partners…
        </p>
      </Show>
      <Show when={panel.isError}>
        <p role="alert" class="mt-3 text-sm text-red-600">
          Couldn't load this tournament's partners.{" "}
          <button
            type="button"
            class="min-h-[44px] font-semibold underline"
            onClick={() => panel.refetch()}
          >
            Try again
          </button>
        </p>
      </Show>
      <Show when={panel.data}>
        {data => (
          <>
            <dl class="mt-3 grid grid-cols-3 gap-2">
              <For
                each={[
                  ["Page visits", count(data().totals.visits)],
                  ["Partner clicks", count(data().totals.clicks)],
                  ["Click rate", percent(data().totals.rate)]
                ]}
              >
                {([term, value]) => (
                  <div class="rounded-lg bg-gray-50 p-3 dark:bg-gray-800">
                    <dt class="text-xs font-medium text-gray-600 dark:text-gray-400">
                      {term}
                    </dt>
                    <dd class="text-lg font-bold tabular-nums text-gray-900 dark:text-white">
                      {value}
                    </dd>
                  </div>
                )}
              </For>
            </dl>
            <ul class="mt-3">
              <For each={data().placements}>
                {(placement, i) => (
                  <PlacementRow
                    placement={placement}
                    first={i() === 0}
                    last={i() === data().placements.length - 1}
                    busy={busy()}
                    onMove={step => move(i(), step)}
                    onSave={fields =>
                      save.mutate({ id: placement.id, ...fields })
                    }
                    onRemove={() => remove.mutate(placement.id)}
                    onChanged={changed}
                  />
                )}
              </For>
            </ul>
          </>
        )}
      </Show>
      <Show when={error()}>
        <p role="alert" class="mt-2 text-sm text-red-600">
          {error()}
        </p>
      </Show>
      <AddPartner tournamentId={props.tournamentId} onChanged={changed} />
    </section>
  );
};

export default PartnersPanel;
