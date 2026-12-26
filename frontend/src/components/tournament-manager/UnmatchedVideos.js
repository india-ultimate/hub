import { createSignal, For, Show } from "solid-js";

import { moveVideo, setVideoHidden } from "../../queries";
import { errorText } from "../../utils";
import {
  button,
  field,
  label,
  useUnmatchedVideos,
  useVideoMutation
} from "../../videoMutation";

const UnmatchedVideo = props => {
  const [link, linkError] = useVideoMutation(props, moveVideo);
  const [hide, hideError] = useVideoMutation(props, setVideoHidden);
  const video = () => props.video;
  const [matchId, setMatchId] = createSignal("");
  return (
    <li class="mb-3">
      <div class="flex flex-wrap items-center gap-2">
        <span class="break-all">{label(video())}</span>
        <Show when={!video().available}>
          <span class="text-xs text-amber-700">Unavailable on YouTube</span>
        </Show>
        <select
          class={field}
          aria-label={`Link ${label(video())} to a match`}
          value={matchId()}
          onChange={e => setMatchId(e.target.value)}
        >
          <option value="">Choose a match</option>
          <For each={props.matches}>
            {m => <option value={m.id}>{props.matchName(m)}</option>}
          </For>
        </select>
        {/* A button, not the select's change: arrow keys on a closed select fire change. */}
        <button
          type="button"
          class={button}
          aria-label={`Link ${label(video())}`}
          disabled={!matchId() || link.isLoading}
          onClick={() =>
            link.mutate({ video_id: video().id, match_id: Number(matchId()) })
          }
        >
          Link
        </button>
        <button
          type="button"
          class={button}
          aria-label={`${video().hidden ? "Unhide" : "Hide"} ${label(video())}`}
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
  const [query, all] = useUnmatchedVideos(props);
  const list = () => all().filter(v => !v.match_ids.length);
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
