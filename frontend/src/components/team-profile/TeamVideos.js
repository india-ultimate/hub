import { createEffect, createSignal, For, on, Show } from "solid-js";

import Button from "../ui/Button";
import Dot from "../ui/Dot";
import VideoCard from "../videos/VideoCard";

const FIRST_SHOWN = 6;

const line = m =>
  [
    m.tournament_title,
    m.stage,
    m.score_for != null && `${m.score_for}–${m.score_against}`
  ]
    .filter(Boolean)
    .join(" · ");

// The team's match videos, newest first: one card per match, extra parts as buttons.
const TeamVideos = props => {
  const [showAll, setShowAll] = createSignal(false);
  createEffect(
    on(
      () => props.teamId,
      () => setShowAll(false),
      { defer: true }
    )
  );
  const visible = () =>
    showAll() ? props.videos : props.videos.slice(0, FIRST_SHOWN);
  const hidden = () => props.videos.length - visible().length;
  const showMore = () => {
    setShowAll(true);
    queueMicrotask(() =>
      document.querySelector("[data-first-new-video] a")?.focus()
    );
  };

  return (
    <Show when={props.videos.length}>
      <section aria-labelledby="videos-heading">
        <h2
          id="videos-heading"
          class="mt-7 font-display text-xl font-extrabold text-gray-900"
        >
          Videos
          <Dot tone="saffron" />
        </h2>
        <div class="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <For each={visible()}>
            {(m, i) => (
              <div data-first-new-video={i() === FIRST_SHOWN || undefined}>
                <VideoCard
                  video={m.videos[0]}
                  parts={m.videos.slice(1)}
                  title={`v ${m.opponent.name}`}
                  line={line(m)}
                />
              </div>
            )}
          </For>
        </div>
        <Show when={hidden() > 0}>
          <Button
            variant="ghost"
            onClick={showMore}
            class="mt-5 w-full border-dashed !text-field-indigo-700"
          >
            Show {hidden()} more {hidden() === 1 ? "video" : "videos"}
          </Button>
        </Show>
      </section>
    </Show>
  );
};

export default TeamVideos;
