import { createSignal, For, Show } from "solid-js";

import { button, field, label, useVideoMutation } from "../../videoMutation";
import { addMatchVideo, removeMatchVideo } from "../../queries";

// A match's videos with Remove, and a box to paste another link.
const MatchVideos = props => {
  const [url, setUrl] = createSignal("");
  const [add, addError] = useVideoMutation(props, addMatchVideo, () =>
    setUrl("")
  );
  const [remove, removeError] = useVideoMutation(props, removeMatchVideo);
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
      <Show when={addError() || removeError()}>
        <p role="alert" class="text-sm text-red-600 dark:text-red-400">
          {addError() || removeError()}
        </p>
      </Show>
    </div>
  );
};

export default MatchVideos;
