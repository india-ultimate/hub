import { Icon } from "solid-heroicons";
import { play } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import { chip } from "../../ui";
import Button from "../ui/Button";

// Live streams get the full-width picture; the rest sit in rows on a phone.
const VideoCard = props => {
  const live = () => props.video.status === "live";
  return (
    <div class="overflow-hidden rounded-2xl border border-gray-200 bg-white transition duration-150 ease-out hover:shadow-lg">
      <a
        href={props.video.watch_url}
        target="_blank"
        rel="noopener noreferrer"
        class={`${live() ? "block" : "flex sm:block"} focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30`}
      >
        <div
          class={`relative aspect-video bg-gray-100 ${live() ? "" : "w-36 shrink-0 sm:w-auto"}`}
        >
          <Show
            when={props.video.thumbnail_url}
            fallback={
              <Icon
                path={play}
                aria-hidden="true"
                class="absolute inset-0 m-auto h-10 w-10 text-gray-400"
              />
            }
          >
            <img
              src={props.video.thumbnail_url}
              loading="lazy"
              alt=""
              class="h-full w-full object-cover"
            />
          </Show>
          <Show when={live()}>
            <span class={`${chip} absolute left-2 top-2 bg-red-700 text-white`}>
              <span
                aria-hidden="true"
                class="h-1.5 w-1.5 rounded-full bg-white motion-safe:animate-pulse"
              />
              LIVE
            </span>
          </Show>
        </div>
        <div class="min-w-0 p-3 md:p-4">
          <p class="font-display font-bold text-gray-900 [overflow-wrap:anywhere]">
            {props.title}
          </p>
          <Show when={props.line}>
            <p class="mt-0.5 text-sm text-gray-600">{props.line}</p>
          </Show>
          <span class="sr-only"> (opens in a new tab)</span>
        </div>
      </a>
      <Show when={props.parts?.length}>
        <div
          class={`flex flex-wrap gap-2 px-3 pb-3 md:px-4 md:pb-4 ${live() ? "" : "pl-[9.75rem] sm:pl-3"}`}
        >
          {/* Every part gets a button, Part 1 included, when there's more than one. */}
          <For each={[props.video, ...props.parts]}>
            {(part, i) => (
              <Button
                as="a"
                variant="ghost"
                size="sm"
                href={part.watch_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <Icon path={play} aria-hidden="true" class="h-4 w-4" />
                Part {i() + 1}
                <span class="sr-only">
                  , {props.title} (opens in a new tab)
                </span>
              </Button>
            )}
          </For>
        </div>
      </Show>
    </div>
  );
};

export default VideoCard;
