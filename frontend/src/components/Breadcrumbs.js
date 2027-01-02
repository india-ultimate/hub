import { A } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { chevronRight } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

const Breadcrumbs = props => {
  return (
    <nav class="mb-3 flex" aria-label="Breadcrumb">
      <ol class="inline-flex min-w-0 items-center space-x-1 md:space-x-3">
        <For each={props.pageList}>
          {(page, i) => (
            <Show
              when={i() > 0}
              fallback={
                <li class="inline-flex shrink-0 items-center">
                  <A
                    href={page.url}
                    class="inline-flex min-h-[44px] items-center whitespace-nowrap rounded-lg text-sm font-medium text-gray-500 transition-colors duration-150 hover:text-gray-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                  >
                    <Icon class="mr-2 h-4 w-4" path={props.icon} />
                    {page.name}
                  </A>
                </li>
              }
            >
              <li class="min-w-0 last:shrink-0">
                <div class="flex min-w-0 items-center">
                  <Icon
                    class="mx-1 h-3 w-3 shrink-0 text-gray-300"
                    path={chevronRight}
                  />
                  <Show
                    when={page.url}
                    fallback={
                      <span
                        title={page.name}
                        class="ml-1 block max-w-[10rem] truncate text-sm font-semibold text-gray-900 sm:max-w-xs md:ml-2 md:max-w-[40ch] lg:max-w-[60ch]"
                      >
                        {page.name}
                      </span>
                    }
                  >
                    <A
                      href={page.url}
                      title={page.name}
                      class="ml-1 inline-flex min-h-[44px] min-w-0 items-center rounded-lg text-sm font-medium text-gray-500 transition-colors duration-150 hover:text-gray-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 md:ml-2"
                    >
                      <span class="block max-w-[10rem] truncate sm:max-w-xs md:max-w-[40ch] lg:max-w-[60ch]">
                        {page.name}
                      </span>
                    </A>
                  </Show>
                </div>
              </li>
            </Show>
          )}
        </For>
      </ol>
    </nav>
  );
};

export default Breadcrumbs;
