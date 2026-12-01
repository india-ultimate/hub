import { Show } from "solid-js";

import {
  CAP_REASON,
  starredAtCap,
  STORAGE_NOTE,
  storageBlocked
} from "../../following";

const FollowNote = props => (
  <Show when={storageBlocked() || starredAtCap(props.slug, props.teamIds)}>
    <p class="mb-4 text-xs font-semibold text-gray-600" role="status">
      {storageBlocked() ? STORAGE_NOTE : CAP_REASON}
    </p>
  </Show>
);

export default FollowNote;
