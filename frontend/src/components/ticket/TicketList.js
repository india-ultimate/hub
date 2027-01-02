import { useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { magnifyingGlass, xMark } from "solid-heroicons/outline";
import {
  createEffect,
  createSignal,
  For,
  Index,
  Match,
  on,
  onCleanup,
  Show,
  Switch
} from "solid-js";

import { fetchTicketCategories, fetchTickets } from "../../queries";
import { selectClass } from "../../ui";
import Button from "../ui/Button";
import Card from "../ui/Card";
import DiscSpinner from "../ui/DiscSpinner";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import Pagination from "./Pagination";
import TicketRow from "./TicketRow";

const PAGE_SIZE = 20;
// The page's status choices, and the statuses each asks the API for
const VIEWS = { active: ["OPN", "PRG"], resolved: ["RES"], all: [] };
const VIEW_LABELS = [
  ["active", "Active"],
  ["resolved", "Resolved"],
  ["all", "All"]
];

const chipClass = selected =>
  clsx(
    "inline-flex min-h-[44px] items-center rounded-full [@media(pointer:fine)]:min-h-[40px] px-3.5 text-sm font-bold transition-colors duration-150 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-field-indigo-500 motion-reduce:transition-none",
    selected
      ? "bg-field-indigo-500 text-white"
      : "border border-gray-200 bg-white text-gray-900 hover:bg-gray-50"
  );

const TicketList = props => {
  const [params, setParams] = useSearchParams();
  const [draft, setDraft] = createSignal(params.q ?? "");
  let timer;
  onCleanup(() => clearTimeout(timer));

  // Back and Forward change the URL under the box, so follow it. Not when the
  // URL only caught up with the box: it holds the trimmed text, and copying
  // it back would eat a space typed just before a pause.
  createEffect(
    on(
      () => params.q,
      q => (q ?? "") !== draft().trim() && setDraft(q ?? ""),
      { defer: true }
    )
  );

  const searching = () => Boolean(params.q);
  // With no choice made, a search covers every status: 88% of tickets are
  // resolved, and those are where the answers are.
  const view = () =>
    params.status in VIEWS ? params.status : searching() ? "all" : "active";
  const sort = () => params.sort || (searching() ? "relevance" : "newest");
  const page = () => Math.max(1, Number(params.page) || 1);
  const filtered = () =>
    searching() ||
    Boolean(
      params.status ||
      params.category ||
      params.mine ||
      params.assigned ||
      params.upvoted
    );

  const assignedOnly = () =>
    params.assigned === "1" &&
    !searching() &&
    !params.category &&
    !params.mine &&
    !params.upvoted;

  const request = () => ({
    q: params.q ?? "",
    status: VIEWS[view()],
    category: params.category ?? "",
    mine: params.mine === "1",
    assigned: params.assigned === "1",
    upvoted: params.upvoted === "1",
    sort: params.sort ?? "",
    page: page()
  });

  const categories = createQuery(
    () => ["ticket-categories"],
    fetchTicketCategories
  );
  const ticketsQuery = createQuery(
    () => ["tickets", "list", request()],
    () => fetchTickets(request()),
    { keepPreviousData: true }
  );

  // An old link can filter by a retired category, which the menu no longer
  // lists: name it after a ticket that has it, or its key.
  const retiredFilter = () =>
    categories.data &&
    params.category &&
    !categories.data.some(c => c.key === params.category) &&
    (ticketsQuery.data?.items.find(t => t.category === params.category)
      ?.category_name ??
      params.category);

  const count = () => ticketsQuery.data?.count ?? 0;
  const pages = () => Math.ceil(count() / PAGE_SIZE);

  // Any change except paging starts again from page 1
  const update = (changes, options) =>
    setParams({ page: null, ...changes }, options);

  const goToPage = p =>
    setParams({ page: p === 1 ? null : p }, { scroll: true });

  // An old link can point past the last page once tickets move on
  createEffect(() => {
    if (ticketsQuery.data && pages() > 0 && page() > pages()) {
      setParams({ page: pages() === 1 ? null : pages() }, { replace: true });
    }
  });

  const search = value => {
    setDraft(value);
    clearTimeout(timer);
    // The first search gets its own history entry, so Back returns to the
    // list; later keystrokes replace it, so Back doesn't step through them
    timer = setTimeout(
      () => update({ q: value.trim() || null }, { replace: searching() }),
      300
    );
  };

  const clearSearch = () => {
    clearTimeout(timer);
    setDraft("");
    update({ q: null });
  };

  const clearAll = () => {
    clearTimeout(timer);
    setDraft("");
    setParams({
      q: null,
      status: null,
      category: null,
      mine: null,
      assigned: null,
      upvoted: null,
      sort: null,
      page: null
    });
  };

  const toggle = key => update({ [key]: params[key] === "1" ? null : "1" });

  return (
    <div class="space-y-4">
      <div class="relative">
        <label for="ticket-search" class="sr-only">
          Search tickets
        </label>
        <Icon
          path={magnifyingGlass}
          class="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-500"
          aria-hidden="true"
        />
        <input
          id="ticket-search"
          type="search"
          value={draft()}
          onInput={e => search(e.currentTarget.value)}
          onKeyDown={e => e.key === "Escape" && clearSearch()}
          placeholder="Search tickets…"
          autocomplete="off"
          class="block min-h-[48px] w-full rounded-xl border border-gray-300 bg-white py-3 pl-11 pr-12 text-base text-gray-900 placeholder-gray-500 transition duration-150 ease-out hover:border-gray-400 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20 [&::-webkit-search-cancel-button]:appearance-none"
        />
        <Show when={draft()}>
          <button
            type="button"
            onClick={clearSearch}
            aria-label="Clear search"
            class="absolute right-1 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-xl text-gray-500 hover:text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            <Icon path={xMark} class="h-5 w-5" aria-hidden="true" />
          </button>
        </Show>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Status" class="flex gap-2">
          <For each={VIEW_LABELS}>
            {([value, label]) => (
              <button
                type="button"
                id={`view-${value}`}
                aria-pressed={view() === value}
                class={chipClass(view() === value)}
                onClick={() => update({ status: value })}
              >
                {label}
              </button>
            )}
          </For>
        </div>
        <span
          class="mx-1 hidden h-6 w-px bg-gray-300 sm:block"
          aria-hidden="true"
        />
        <button
          type="button"
          id="filter-mine"
          aria-pressed={params.mine === "1"}
          class={chipClass(params.mine === "1")}
          onClick={() => toggle("mine")}
        >
          Mine
        </button>
        {/* An old link keeps the chip, so the filter can be turned off */}
        <Show
          when={props.user.can_be_assigned_tickets || params.assigned === "1"}
        >
          <button
            type="button"
            id="filter-assigned"
            aria-pressed={params.assigned === "1"}
            class={chipClass(params.assigned === "1")}
            onClick={() => toggle("assigned")}
          >
            Assigned to me
          </button>
        </Show>
        <button
          type="button"
          id="filter-upvoted"
          aria-pressed={params.upvoted === "1"}
          class={chipClass(params.upvoted === "1")}
          onClick={() => toggle("upvoted")}
        >
          Upvoted by me
        </button>
        <div class="flex w-full gap-2 sm:ml-auto sm:w-auto">
          <label for="filter-category" class="sr-only">
            Category
          </label>
          <select
            id="filter-category"
            class={clsx(selectClass, "flex-1 sm:!w-auto sm:flex-none")}
            value={params.category ?? ""}
            onChange={e => update({ category: e.currentTarget.value || null })}
          >
            <option value="">All categories</option>
            <Show when={retiredFilter()}>
              <option value={params.category} selected>
                {retiredFilter()}
              </option>
            </Show>
            <For each={categories.data}>
              {category => (
                <option
                  value={category.key}
                  selected={params.category === category.key}
                >
                  {category.name}
                </option>
              )}
            </For>
          </select>
          <label for="sort" class="sr-only">
            Sort
          </label>
          <select
            id="sort"
            class={clsx(selectClass, "flex-1 sm:!w-auto sm:flex-none")}
            value={sort()}
            onChange={e => update({ sort: e.currentTarget.value })}
          >
            <Show when={searching()}>
              <option value="relevance">Best match</option>
            </Show>
            <option value="newest">Newest</option>
            <option value="upvotes">Most upvoted</option>
          </select>
        </div>
      </div>

      <div class="flex min-h-[1.5rem] items-center justify-between text-sm text-gray-600">
        <p id="ticket-count" aria-live="polite">
          <Show when={count() > 0}>
            Showing {(page() - 1) * PAGE_SIZE + 1}–
            {Math.min(page() * PAGE_SIZE, count())} of {count()}
          </Show>
        </p>
        <Show when={ticketsQuery.isFetching && ticketsQuery.data}>
          <DiscSpinner standalone size={16} />
        </Show>
      </div>

      <div aria-busy={ticketsQuery.isFetching}>
        <Switch>
          {/* Past the last page, the redirect effect is about to refetch */}
          <Match
            when={
              ticketsQuery.isLoading ||
              (ticketsQuery.data?.items.length === 0 &&
                count() > 0 &&
                (page() > pages() || ticketsQuery.isPreviousData))
            }
          >
            <ul aria-hidden="true" class="space-y-3">
              <For each={[1, 2, 3, 4, 5]}>
                {() => (
                  <Card as="li" class="flex gap-4">
                    <div class="h-14 w-12 animate-pulse rounded-xl bg-gray-200 motion-reduce:animate-none" />
                    <div class="flex-1 space-y-3 py-1">
                      <div class="h-4 w-2/3 animate-pulse rounded bg-gray-200 motion-reduce:animate-none" />
                      <div class="h-3 w-1/2 animate-pulse rounded bg-gray-200 motion-reduce:animate-none" />
                    </div>
                  </Card>
                )}
              </For>
            </ul>
          </Match>
          <Match when={ticketsQuery.isError}>
            <Card>
              <LoadError
                illustrated
                role="alert"
                message="Couldn't load tickets."
                onRetry={() => ticketsQuery.refetch()}
              />
            </Card>
          </Match>
          <Match when={ticketsQuery.data?.items.length === 0 && count() === 0}>
            <Card id="tickets-empty">
              <EmptyState
                title={
                  filtered()
                    ? searching()
                      ? `No tickets match "${params.q}"`
                      : assignedOnly()
                        ? "Nothing assigned to you"
                        : "No tickets match these filters"
                    : "Nothing open right now"
                }
                body={
                  filtered()
                    ? assignedOnly()
                      ? view() === "active"
                        ? "No open tickets are assigned to you. Choose All to see resolved ones too."
                        : "Tickets assigned to you show up here."
                      : "Try other words, or ask for help in a new ticket."
                    : "Every ticket has been resolved. Browse them, or ask for help in a new ticket."
                }
                action={
                  <div class="flex flex-wrap justify-center gap-3">
                    <Show
                      when={filtered()}
                      fallback={
                        <Button
                          variant="ghost"
                          onClick={() => update({ status: "resolved" })}
                        >
                          Browse resolved tickets
                        </Button>
                      }
                    >
                      <Button variant="ghost" onClick={clearAll}>
                        Clear filters
                      </Button>
                    </Show>
                    <Button href="/tickets/new">New ticket</Button>
                  </div>
                }
              />
            </Card>
          </Match>
          <Match when={ticketsQuery.data}>
            <ul class="stagger space-y-3">
              {/* Index, not For: a vote puts a new ticket object in the cache, and
                  For would rebuild the row, losing keyboard focus and the error */}
              <Index each={ticketsQuery.data.items}>
                {ticket => (
                  <TicketRow
                    ticket={ticket()}
                    userId={props.user.id}
                    isStaff={props.user.is_staff}
                  />
                )}
              </Index>
            </ul>
          </Match>
        </Switch>
      </div>

      <Pagination page={page()} pages={pages()} onChange={goToPage} />
    </div>
  );
};

export default TicketList;
