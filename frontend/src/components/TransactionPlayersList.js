import { For } from "solid-js";

const PlayersList = props => {
  return (
    <>
      <p class="py-1 text-xs text-gray-600">
        Payment for {props.players.length} players
      </p>
      <ul class="w-48 divide-y divide-gray-100 rounded-xl border border-gray-200 bg-white text-sm font-medium text-gray-900">
        <For each={props.players}>
          {player_name => <li class="px-3 py-2">{player_name}</li>}
        </For>
      </ul>
    </>
  );
};

export default PlayersList;
