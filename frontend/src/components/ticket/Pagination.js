import { For, Show } from "solid-js";

import Button from "../ui/Button";

// The first, last and current page with its neighbours; null marks a gap.
const pageItems = (current, total) => {
  const pages = [...new Set([1, current - 1, current, current + 1, total])]
    .filter(p => p >= 1 && p <= total)
    .sort((a, b) => a - b);
  return pages.flatMap((p, i) =>
    i > 0 && p - pages[i - 1] > 1 ? [null, p] : [p]
  );
};

const Pagination = props => (
  <Show when={props.pages > 1}>
    <nav aria-label="Pages" class="flex items-center justify-center gap-1 pt-2">
      <Button
        variant="ghost"
        class="!px-3"
        disabled={props.page <= 1}
        onClick={() => props.onChange(props.page - 1)}
      >
        ‹ Prev
      </Button>
      <span class="px-2 text-sm text-gray-600 sm:hidden">
        Page {props.page} of {props.pages}
      </span>
      <For each={pageItems(props.page, props.pages)}>
        {p =>
          p === null ? (
            <span
              class="hidden px-1 text-gray-500 sm:inline"
              aria-hidden="true"
            >
              …
            </span>
          ) : (
            <Button
              variant={p === props.page ? "primary" : "ghost"}
              id={`page-${p}`}
              aria-current={p === props.page ? "page" : undefined}
              onClick={() => props.onChange(p)}
              class="hidden min-w-[44px] !px-3 sm:inline-flex"
            >
              {p}
            </Button>
          )
        }
      </For>
      <Button
        variant="ghost"
        class="!px-3"
        disabled={props.page >= props.pages}
        onClick={() => props.onChange(props.page + 1)}
      >
        Next ›
      </Button>
    </nav>
  </Show>
);

export default Pagination;
