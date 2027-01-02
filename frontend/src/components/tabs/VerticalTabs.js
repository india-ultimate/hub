import { For } from "solid-js";

const VerticalTabs = props => {
  return (
    <div class="md:flex">
      <ul class="flex-column mb-4 space-y-1 rounded-xl bg-gray-100 p-1 text-sm font-semibold md:mb-0 md:me-4 md:min-w-[20%] md:self-start">
        <For each={props.tabs}>
          {tab => (
            <li>
              <button
                class={`inline-flex min-h-[44px] w-full items-center rounded-lg px-4 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 ${
                  props.activeTab() === tab.id
                    ? "bg-field-indigo-500 text-white"
                    : "text-gray-700 hover:bg-gray-200 hover:text-gray-900"
                }`}
                onClick={() => props.onTabChange(tab.id)}
              >
                {tab.label}
              </button>
            </li>
          )}
        </For>
      </ul>
      <div class="w-full">{props.children}</div>
    </div>
  );
};

export default VerticalTabs;
