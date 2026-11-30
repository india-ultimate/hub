import { For } from "solid-js";

import Card from "./Card";

const DefList = props => (
  <Card as="dl" class="divide-y divide-gray-100 !py-1 md:!py-2">
    <For each={props.rows.filter(row => row.show ?? true)}>
      {row => (
        <div class="flex flex-col gap-0.5 py-3 sm:flex-row sm:items-baseline sm:gap-4">
          <dt class="text-sm font-semibold text-gray-600 sm:w-48 sm:flex-none">
            {row.label}
          </dt>
          <dd class="min-w-0 break-words text-gray-900 [&_a]:inline-flex [&_a]:min-h-[44px] [&_a]:items-center">
            {row.value}
          </dd>
        </div>
      )}
    </For>
  </Card>
);

export default DefList;
