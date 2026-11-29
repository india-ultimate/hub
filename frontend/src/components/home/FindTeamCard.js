import { A, useNavigate } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { createSignal, For, Show } from "solid-js";
import { Dynamic } from "solid-js/web";

import { avatarTones, initials, plural } from "../../homeTones";
import { fetchTeamFacets } from "../../queries";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";

const FindTeamCard = () => {
  const navigate = useNavigate();
  const facets = createQuery(
    () => ["team-facets"],
    () => fetchTeamFacets(),
    {
      refetchOnWindowFocus: false
    }
  );
  const [text, setText] = createSignal("");
  const submit = e => {
    e.preventDefault();
    const q = text().trim();
    navigate(q ? `/teams?q=${encodeURIComponent(q)}` : "/teams");
  };

  return (
    <div class="flex h-full flex-col rounded-3xl border border-gray-200 p-4 md:p-6">
      <div class="flex min-h-[44px] items-center justify-between">
        <h3 class="font-display text-xl font-extrabold text-gray-900 md:text-2xl">
          Find a team
          <Dot tone="peacock" />
        </h3>
        <A
          href="/teams"
          class="inline-flex min-h-[44px] items-center text-xs font-bold text-field-peacock-700 hover:underline focus-visible:underline"
        >
          All teams →
        </A>
      </div>
      <form onSubmit={submit} role="search">
        <label class="sr-only" for="home-team-search">
          Search teams
        </label>
        <input
          id="home-team-search"
          type="search"
          value={text()}
          onInput={e => setText(e.currentTarget.value)}
          placeholder="Team, city or state"
          class="min-h-[44px] w-full rounded-xl border border-gray-200 px-4 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-field-indigo-500"
        />
      </form>
      <div class="mt-3 flex min-h-[40px] flex-wrap content-start gap-2 lg:min-h-[88px]">
        <For each={facets.data?.cities}>
          {c => (
            <A
              href={`/teams?city=${encodeURIComponent(c.key)}`}
              class="lift inline-flex min-h-[40px] items-center rounded-full border border-gray-200 bg-white px-3 text-xs font-bold text-gray-900 md:text-sm"
            >
              {c.label}&nbsp;
              <span class="text-field-peacock-700">{c.count}</span>
            </A>
          )}
        </For>
      </div>
      <div class="mt-5 text-xs font-bold uppercase tracking-wider text-gray-600">
        <Show when={facets.data?.year}>Most games in {facets.data.year}</Show>
        &nbsp;
      </div>
      <ul
        class="mt-1 divide-y divide-gray-200"
        classList={{
          "min-h-[168px]": !facets.data || facets.data.most_games.length > 0
        }}
      >
        <Show when={facets.isError}>
          <li class="py-2.5">
            <LoadError onRetry={() => facets.refetch()} />
          </li>
        </Show>
        <Show when={facets.data && !facets.data.most_games.length}>
          <li class="py-2.5 text-sm text-gray-600">No games scored yet.</li>
        </Show>
        <For each={facets.data?.most_games}>
          {(t, i) => (
            <li>
              <Dynamic
                component={t.slug ? A : "div"}
                href={t.slug ? `/team/${t.slug}` : undefined}
                class={`flex min-h-[44px] items-center gap-3 py-2 ${
                  t.slug ? "hover:bg-gray-50 focus-visible:bg-gray-50" : ""
                }`}
              >
                <span
                  class={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-xs font-bold ${avatarTones[i()]}`}
                  aria-hidden="true"
                >
                  {initials(t.name)}
                </span>
                <span class="min-w-0 flex-1">
                  <span class="block truncate text-sm font-bold text-gray-900">
                    {t.name}
                  </span>
                  <Show when={t.city}>
                    <span class="block truncate text-xs text-gray-600">
                      {t.city}
                    </span>
                  </Show>
                </span>
                <span class="text-sm font-bold text-gray-900">
                  {t.games} {plural(t.games, "game", "games")}
                </span>
              </Dynamic>
            </li>
          )}
        </For>
      </ul>
    </div>
  );
};

export default FindTeamCard;
