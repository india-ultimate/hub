import { Icon } from "solid-heroicons";
import { play } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import { chip } from "../../ui";
import Button from "../ui/Button";

// Live streams get the full-width picture; the rest sit in rows on a phone,
// or always with `row`, with any Part buttons beside the picture rather than
// in a row under it.
const VideoCard = props => {
  const live = () => props.video.status === "live";
  return (
    <div
      data-video-card
      class={`relative overflow-hidden rounded-2xl border border-gray-200 bg-white transition duration-150 ease-out hover:shadow-lg ${live() ? "" : props.row ? "flex" : "flex sm:block"}`}
    >
      <div
        data-thumbnail
        class={`relative bg-gray-100 ${live() ? "aspect-video" : `min-h-[5.0625rem] shrink-0 ${props.row ? "w-28 sm:w-36" : "w-36 sm:aspect-video sm:min-h-0 sm:w-auto"}`}`}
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
            class="absolute inset-0 h-full w-full object-cover"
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
      <div class="min-w-0 flex-1">
        {/* Its ::after covers the whole card, so the picture opens the video too. */}
        <a
          href={props.video.watch_url}
          target="_blank"
          rel="noopener noreferrer"
          class="block p-3 after:absolute after:inset-0 after:rounded-2xl focus-visible:outline-none focus-visible:after:ring-4 focus-visible:after:ring-inset focus-visible:after:ring-field-indigo-500/30 md:p-4"
        >
          <p class="font-display font-bold text-gray-900 [overflow-wrap:anywhere]">
            {props.title}
          </p>
          <Show when={props.line}>
            <p class="mt-0.5 text-sm text-gray-600">{props.line}</p>
          </Show>
          <span class="sr-only"> (opens in a new tab)</span>
        </a>
        <Show when={props.parts?.length}>
          {/* Above the card's link, so each part opens its own video; taps around
              the buttons fall through to the card. */}
          <div class="pointer-events-none relative z-10 flex flex-wrap gap-2 px-3 pb-3 md:px-4 md:pb-4">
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
                  class="pointer-events-auto whitespace-nowrap"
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
    </div>
  );
};

export default VideoCard;
