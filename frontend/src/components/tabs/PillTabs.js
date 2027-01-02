import {
  createEffect,
  createSignal,
  For,
  onCleanup,
  onMount,
  Show
} from "solid-js";

const PillTabs = props => {
  let list;
  const items = {};
  const [pill, setPill] = createSignal(null);
  const [animate, setAnimate] = createSignal(false);
  const [more, setMore] = createSignal({ before: false, after: false });

  const measure = () =>
    setMore({
      before: list.scrollLeft > 1,
      after: list.scrollLeft + list.clientWidth < list.scrollWidth - 1
    });

  const place = () => {
    measure();
    const el = items[props.activeTab()];
    if (!el) return setPill(null);
    const edge = el.offsetLeft + el.offsetWidth - list.clientWidth;
    if (el.offsetLeft < list.scrollLeft) list.scrollLeft = el.offsetLeft - 4;
    else if (edge > list.scrollLeft) list.scrollLeft = edge + 4;
    setPill({
      x: el.offsetLeft,
      y: el.offsetTop,
      w: el.offsetWidth,
      h: el.offsetHeight
    });
  };

  const observer = new ResizeObserver(place);
  onCleanup(() => observer.disconnect());

  createEffect(() => {
    props.tabs;
    props.activeTab();
    queueMicrotask(place);
  });
  onMount(() => {
    observer.observe(list);
    requestAnimationFrame(() => setAnimate(true));
  });

  return (
    <div
      class="my-6 flex"
      classList={{ "justify-center": props.align !== "start" }}
    >
      {/* fill: on phones the tabs span the row in equal parts. */}
      <div
        class="relative inline-flex max-w-full"
        classList={{ "w-full sm:w-auto": props.fill }}
      >
        <ul
          ref={list}
          onScroll={measure}
          class="relative inline-flex max-w-full gap-1 overflow-x-auto rounded-xl bg-gray-100 p-1 text-sm font-semibold [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          classList={{ "w-full sm:w-auto": props.fill }}
        >
          <li
            aria-hidden="true"
            class="absolute left-0 top-0 rounded-lg bg-field-indigo-500 motion-reduce:transition-none"
            classList={{
              "transition-transform duration-200 ease-out": animate(),
              hidden: !pill()
            }}
            style={{
              width: `${pill()?.w}px`,
              height: `${pill()?.h}px`,
              transform: `translate(${pill()?.x}px, ${pill()?.y}px)`
            }}
          />
          <For each={props.tabs}>
            {tab => (
              <li
                class="relative shrink-0"
                classList={{ "flex-1 sm:flex-none": props.fill }}
                ref={el => {
                  items[tab.id] = el;
                  observer.observe(el);
                }}
              >
                <button
                  id={`${tab.id}-tab`}
                  class={`inline-flex min-h-[44px] w-full items-center justify-center rounded-lg px-3 transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 sm:px-4 ${
                    props.activeTab() === tab.id
                      ? "text-white"
                      : "text-gray-700 hover:text-gray-900"
                  }`}
                  aria-pressed={props.activeTab() === tab.id}
                  onClick={() => props.onTabChange(tab.id)}
                >
                  {tab.label}
                </button>
              </li>
            )}
          </For>
        </ul>
        <Show when={more().before}>
          <div
            aria-hidden="true"
            class="pointer-events-none absolute inset-y-0 left-0 w-8 rounded-l-xl bg-gradient-to-r from-gray-100"
          />
        </Show>
        <Show when={more().after}>
          <div
            aria-hidden="true"
            class="pointer-events-none absolute inset-y-0 right-0 w-8 rounded-r-xl bg-gradient-to-l from-gray-100"
          />
        </Show>
      </div>
    </div>
  );
};

export default PillTabs;
