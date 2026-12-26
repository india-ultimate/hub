import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show, Suspense } from "solid-js";

import { dayYear } from "../../homeTones";
import { fetchLetters } from "../../queries";
import LoadError from "../ui/LoadError";

const linkClass =
  "inline-flex min-h-[44px] items-center px-2 font-medium text-blue-700 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 dark:text-blue-400";

const LetterList = () => {
  const query = createQuery(() => ["letters"], fetchLetters);
  return (
    <div class="border border-gray-200 p-5 dark:border-gray-700 dark:bg-gray-900">
      <p class="mb-3 text-sm text-gray-500 dark:text-gray-400">
        Letters confirming you played in, or are registered for, an India
        Ultimate sanctioned event. Each one links to a page anyone can use to
        check it.
      </p>
      <Suspense
        fallback={
          <p class="text-sm text-gray-500 dark:text-gray-400">
            Loading your letters...
          </p>
        }
      >
        <Show
          when={query.data?.length}
          fallback={
            <Show
              when={query.isSuccess}
              fallback={
                <LoadError
                  error={query.error}
                  onRetry={() => query.refetch()}
                />
              }
            >
              <p class="text-sm text-gray-500 dark:text-gray-400">
                No letters yet. One appears here once you are on a team's roster
                for a sanctioned event.
              </p>
            </Show>
          }
        >
          <div class="relative overflow-x-auto">
            <table class="w-full text-left text-sm text-gray-600 dark:text-gray-300">
              <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-300">
                <tr>
                  <th scope="col" class="px-4 py-3">
                    Event
                  </th>
                  <th scope="col" class="px-4 py-3">
                    Team
                  </th>
                  <th scope="col" class="whitespace-nowrap px-4 py-3">
                    Dates
                  </th>
                  <th scope="col" class="px-4 py-3">
                    Status
                  </th>
                  <th scope="col" class="px-4 py-3">
                    <span class="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <For each={query.data}>
                  {letter => (
                    <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-900">
                      <td class="px-4 py-3 font-medium text-gray-900 dark:text-white">
                        {letter.event}
                        <Show when={letter.player}>
                          <div class="text-xs font-normal text-gray-500 dark:text-gray-400">
                            For {letter.player}
                          </div>
                        </Show>
                      </td>
                      <td class="px-4 py-3">{letter.team}</td>
                      <td class="whitespace-nowrap px-4 py-3">
                        {dayYear(letter.start_date)} –{" "}
                        {dayYear(letter.end_date)}
                      </td>
                      <td class="px-4 py-3">{letter.status}</td>
                      <td class="whitespace-nowrap px-4 py-1">
                        <A
                          href={`/letters/${letter.id}`}
                          class={linkClass}
                          aria-label={`View letter for ${letter.event}${letter.player ? `, for ${letter.player}` : ""}`}
                        >
                          View
                        </A>
                        <a
                          href={`/api/letters/${letter.id}/pdf`}
                          class={linkClass}
                          aria-label={`Download PDF for ${letter.event}${letter.player ? `, for ${letter.player}` : ""}`}
                        >
                          Download PDF
                        </a>
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </Show>
      </Suspense>
    </div>
  );
};

export default LetterList;
