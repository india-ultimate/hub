import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import {
  fetchUnmatchedVideos,
  moveVideo,
  setVideoHidden
} from "../../queries";
import { button, field, label, useVideoMutation } from "../../videoMutation";
import { errorText } from "../../utils";

const UnmatchedVideo = props => {
  const [link, linkError] = useVideoMutation(props, moveVideo);
  const [hide, hideError] = useVideoMutation(props, setVideoHidden);
  const video = () => props.video;
  return (
    <li class="mb-3">
      <div class="flex flex-wrap items-center gap-2">
        <span class="break-all">{label(video())}</span>
        <Show when={!video().available}>
          <span class="text-xs text-amber-600">Unavailable on YouTube</span>
        </Show>
        <select
          class={field}
          aria-label={`Link ${label(video())} to a match`}
          value=""
          onChange={e =>
            e.target.value &&
            link.mutate({
              video_id: video().id,
              match_id: Number(e.target.value)
            })
          }
        >
          <option value="">Link</option>
          <For each={props.matches}>
            {m => <option value={m.id}>{props.matchName(m)}</option>}
          </For>
        </select>
        <button
          type="button"
          class={button}
          disabled={hide.isLoading}
          onClick={() =>
            hide.mutate({ video_id: video().id, hidden: !video().hidden })
          }
        >
          {video().hidden ? "Unhide" : "Hide"}
        </button>
      </div>
      <Show when={linkError() || hideError()}>
        <p role="alert" class="text-sm text-red-600 dark:text-red-400">
          {linkError() || hideError()}
        </p>
      </Show>
    </li>
  );
};

// Videos YouTube found that no match has yet; hidden ones wait in a fold.
const UnmatchedVideos = props => {
  const query = createQuery({
    queryKey: () => ["videos-unmatched", props.tournamentId],
    queryFn: () => fetchUnmatchedVideos(props.tournamentId),
    get enabled() {
      return Boolean(props.tournamentId);
    }
  });
  const list = () => (Array.isArray(query.data) ? query.data : []);
  const row = video => <UnmatchedVideo video={video} {...props} />;
  return (
    <div class="my-5">
      <h2 class="mb-4 text-xl font-bold text-blue-500">Unmatched videos</h2>
      <Show when={query.isError}>
        <p role="alert" class="text-sm text-red-600 dark:text-red-400">
          {errorText(query.error)}
        </p>
      </Show>
      <Show
        when={list().some(v => !v.hidden)}
        fallback={<p class="text-sm">No unmatched videos.</p>}
      >
        <ul>
          <For each={list().filter(v => !v.hidden)}>{row}</For>
        </ul>
      </Show>
      <Show when={list().some(v => v.hidden)}>
        <details>
          <summary class="min-h-11 cursor-pointer py-2 text-sm">
            Hidden videos
          </summary>
          <ul>
            <For each={list().filter(v => v.hidden)}>{row}</For>
          </ul>
        </details>
      </Show>
    </div>
  );
};

export default UnmatchedVideos;
