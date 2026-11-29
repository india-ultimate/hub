import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { createSignal, For, Show } from "solid-js";

import { avatarTones, initials } from "../../homeTones";
import { fetchHomeLeaders } from "../../queries";
import { todayIST } from "../../utils";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";

const TABS = [
  ["goals", "Goals"],
  ["assists", "Assists"],
  ["blocks", "Blocks"],
  ["spirit", "Spirit"]
];
const Row = props => {
  const sub = () =>
    props.tab === "spirit"
      ? `team · ${props.row.games} games`
      : props.row.team_name;
  const href = () => {
    if (!props.row.slug) return null;
    return props.tab === "spirit"
      ? `/team/${props.row.slug}`
      : `/player/${props.row.slug}`;
  };
  const body = (
    <>
      <span
        class={`w-5 font-display font-extrabold ${
          props.i ? "text-gray-500" : "text-field-marigold-700"
        }`}
      >
        {props.i + 1}
      </span>
      <span
        class={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
          avatarTones[props.i % avatarTones.length]
        }`}
        aria-hidden="true"
      >
        {initials(props.row.name)}
      </span>
      <span class="min-w-0 flex-1">
        <span class="block truncate text-sm font-bold text-gray-900">
          {props.row.name}
        </span>
        <span class="block truncate text-xs text-gray-600">{sub()}</span>
      </span>
      <span class="font-display text-xl font-extrabold text-gray-900">
        {props.row.value}
      </span>
    </>
  );
  return (
    <li>
      <Show
        when={href()}
        fallback={<div class="flex items-center gap-3 py-2.5">{body}</div>}
      >
        <A
          href={href()}
          class="flex min-h-[44px] items-center gap-3 py-2.5 hover:bg-gray-50 focus-visible:bg-gray-50"
        >
          {body}
        </A>
      </Show>
    </li>
  );
};

const Leaders = () => {
  const leaders = createQuery(() => ["home-leaders"], fetchHomeLeaders, {
    refetchOnWindowFocus: false
  });
  const [tab, setTab] = createSignal("goals");
  const onKey = e => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const i = TABS.findIndex(([k]) => k === tab());
    const [k] = TABS[(i + step + TABS.length) % TABS.length];
    setTab(k);
    document.getElementById(`leaders-tab-${k}`)?.focus();
  };
  const rows = () => (leaders.data?.[tab()] || []).slice(0, 5);
  const year = () => leaders.data?.years?.[tab()] ?? leaders.data?.year;

  return (
    <div class="h-full rounded-3xl border border-gray-200 p-4 md:p-6">
      <div class="flex min-h-[44px] items-center">
        <h3 class="font-display text-xl font-extrabold text-gray-900 md:text-2xl">
          <Show
            when={leaders.data}
            fallback={`${todayIST().getFullYear()} leaders`}
          >
            {year()} leaders
          </Show>
          <Dot tone="saffron" />
        </h3>
      </div>
      <div
        class="mt-3 flex gap-1 rounded-xl bg-gray-100 p-1"
        role="tablist"
        aria-label="Leaderboard"
        onKeyDown={onKey}
      >
        <For each={TABS}>
          {([k, label]) => (
            <button
              type="button"
              role="tab"
              id={`leaders-tab-${k}`}
              aria-selected={tab() === k}
              aria-controls="leaders-panel"
              tabindex={tab() === k ? 0 : -1}
              onClick={() => setTab(k)}
              class={`min-h-[44px] flex-1 rounded-lg text-xs font-bold focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500 ${
                tab() === k
                  ? "bg-field-indigo-500 text-white"
                  : "text-gray-700 hover:bg-gray-200"
              }`}
            >
              {label}
            </button>
          )}
        </For>
      </div>
      <ol
        id="leaders-panel"
        role="tabpanel"
        aria-labelledby={`leaders-tab-${tab()}`}
        class="mt-2 divide-y divide-gray-200"
        classList={{
          "min-h-[290px]":
            !leaders.isError && (!leaders.data || rows().length > 0)
        }}
      >
        <Show when={leaders.isError}>
          <li class="py-1">
            <LoadError onRetry={() => leaders.refetch()} />
          </li>
        </Show>
        <Show when={leaders.data && !rows().length}>
          <li class="py-2.5 text-sm text-gray-600">No games scored yet.</li>
        </Show>
        <For each={rows()}>
          {(row, i) => <Row row={row} i={i()} tab={tab()} />}
        </For>
      </ol>
    </div>
  );
};

export default Leaders;
