import { createSignal, For, Show } from "solid-js";

import { addMatchVideo, removeMatchVideo, setVideoHidden } from "../../queries";
import {
  button,
  field,
  label,
  useUnmatchedVideos,
  useVideoMutation
} from "../../videoMutation";

// Why the public page skips a linked video; the first reason wins.
const why = video =>
  video.hidden
    ? "Hidden"
    : !video.available
      ? "Unavailable on YouTube"
      : video.status === "upcoming"
        ? "Upcoming"
        : "Short clip";

// A match's videos with Remove, and a box to paste another link.
const MatchVideos = props => {
  const [url, setUrl] = createSignal("");
  const [add, addError] = useVideoMutation(props, addMatchVideo, () =>
    setUrl("")
  );
  const [remove, removeError] = useVideoMutation(props, removeMatchVideo);
  const [unhide, unhideError] = useVideoMutation(props, setVideoHidden);
  // Linked videos the public page skips: hidden, unavailable, upcoming or short clips.
  const [, all] = useUnmatchedVideos(props);
  const extras = () => all().filter(v => v.match_ids.includes(props.match.id));
  return (
    <div class="min-w-48">
      <ul class="mb-2 space-y-1">
        <For each={props.match.videos}>
          {video => (
            <li class="flex items-center justify-between gap-2">
              <span class="break-all">{label(video)}</span>
              <button
                type="button"
                class={`${button} bg-red-700 hover:bg-red-800`}
                aria-label={`Remove ${label(video)}`}
                disabled={remove.isLoading}
                onClick={() =>
                  remove.mutate({
                    match_id: props.match.id,
                    video_id: video.id
                  })
                }
              >
                Remove
              </button>
            </li>
          )}
        </For>
        <For each={extras()}>
          {video => (
            <li class="flex flex-wrap items-center justify-between gap-2">
              <span class="break-all">{label(video)}</span>
              <span class="text-xs text-amber-700">{why(video)}</span>
              <Show when={video.hidden}>
                <button
                  type="button"
                  class={button}
                  aria-label={`Unhide ${label(video)}`}
                  disabled={unhide.isLoading}
                  onClick={() =>
                    unhide.mutate({ video_id: video.id, hidden: false })
                  }
                >
                  Unhide
                </button>
              </Show>
              <button
                type="button"
                class={`${button} bg-red-700 hover:bg-red-800`}
                aria-label={`Remove ${label(video)}`}
                disabled={remove.isLoading}
                onClick={() =>
                  remove.mutate({
                    match_id: props.match.id,
                    video_id: video.id
                  })
                }
              >
                Remove
              </button>
            </li>
          )}
        </For>
      </ul>
      <label class="sr-only" for={`video-url-${props.match.id}`}>
        Video link
      </label>
      <div class="flex gap-2">
        <input
          id={`video-url-${props.match.id}`}
          type="url"
          placeholder="Paste a video link"
          class={`${field} w-full`}
          value={url()}
          onInput={e => setUrl(e.target.value)}
        />
        <button
          type="button"
          class={button}
          disabled={!url().trim() || add.isLoading}
          onClick={() =>
            add.mutate({ match_id: props.match.id, url: url().trim() })
          }
        >
          Add
        </button>
      </div>
      <Show when={addError() || removeError() || unhideError()}>
        <p role="alert" class="text-sm text-red-600 dark:text-red-400">
          {addError() || removeError() || unhideError()}
        </p>
      </Show>
    </div>
  );
};

export default MatchVideos;
