import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { fetchHomeContributors } from "../../queries";
import Dot from "../ui/Dot";

const GH =
  "M10 1.5a8.5 8.5 0 00-2.7 16.6c.4 0 .6-.2.6-.4v-1.5c-2.4.5-2.9-1-2.9-1-.4-1-1-1.3-1-1.3-.8-.5 0-.5 0-.5.9 0 1.3.9 1.3.9.8 1.3 2 1 2.5.7 0-.6.3-1 .6-1.2-1.9-.2-3.9-1-3.9-4.2 0-.9.3-1.7.9-2.3-.1-.2-.4-1.1.1-2.3 0 0 .7-.2 2.3.9a8 8 0 014.2 0c1.6-1.1 2.3-.9 2.3-.9.5 1.2.2 2.1.1 2.3.5.6.9 1.4.9 2.3 0 3.3-2 4-3.9 4.2.3.3.6.8.6 1.6v2.3c0 .2.2.5.6.4A8.5 8.5 0 0010 1.5z";

const BuiltByPlayers = () => {
  const people = createQuery(
    () => ["home-contributors"],
    fetchHomeContributors,
    {
      refetchOnWindowFocus: false
    }
  );

  return (
    <section class="mt-14 rounded-3xl bg-field-indigo-700 p-5 text-white md:p-10">
      <div class="grid grid-cols-1 gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] md:items-center">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-field-marigold-500">
            Open source
          </span>
          <h2 class="mt-1 font-display text-2xl font-extrabold md:text-4xl">
            Built by players
            <Dot tone="marigold" />
          </h2>
          <p class="mt-1 text-sm font-semibold text-white/90 md:text-base">
            Free and open.
            <Show when={people.data?.length}>
              {" "}
              These are the people who built it.
            </Show>
          </p>
          <div class="mt-3 flex flex-wrap gap-2 text-xs font-semibold">
            <For each={["Django", "SolidJS", "Postgres"]}>
              {t => <span class="rounded-full bg-white/10 px-3 py-1">{t}</span>}
            </For>
          </div>
          <a
            href="https://github.com/india-ultimate/hub"
            target="_blank"
            rel="noopener noreferrer"
            class="lift mt-5 flex min-h-[44px] items-center justify-center gap-2 rounded-xl bg-field-marigold-500 px-5 py-3 text-sm font-bold text-field-indigo-500 md:inline-flex"
          >
            <svg
              class="h-5 w-5"
              viewBox="0 0 20 20"
              fill="currentColor"
              aria-hidden="true"
            >
              <path d={GH} />
            </svg>
            Contribute on GitHub
          </a>
        </div>
        <Show when={people.data?.length}>
          <ul class="grid grid-cols-1 gap-2 md:grid-cols-2">
            <For each={people.data}>
              {p => (
                <li>
                  <a
                    href={p.html_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    class="flex min-h-[44px] items-center gap-3 rounded-xl bg-white/10 p-2.5 hover:bg-white/15 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white"
                  >
                    <img
                      src={p.avatar_url}
                      alt=""
                      loading="lazy"
                      class="h-10 w-10 shrink-0 rounded-full ring-2 ring-white/30"
                    />
                    <span class="min-w-0">
                      <span class="block truncate text-sm font-bold">
                        {p.name || p.login}
                      </span>
                      <Show when={p.name}>
                        <span class="block truncate text-xs text-white/70">
                          @{p.login}
                        </span>
                      </Show>
                    </span>
                  </a>
                </li>
              )}
            </For>
          </ul>
        </Show>
      </div>
    </section>
  );
};

export default BuiltByPlayers;
