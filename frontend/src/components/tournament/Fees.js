import { For, Show } from "solid-js";

import { inr } from "../../money";

// What the tournament charged, kept on its page after it ends.
const rows = event => {
  const team = event.team_fee > 0 && [
    "Team fee",
    inr(event.team_fee),
    event.partial_team_fee > 0 &&
      `${inr(event.partial_team_fee)} to hold a spot`
  ];
  const player = event.player_fee > 0 && ["Player fee", inr(event.player_fee)];
  // Blank charges non-players the player fee; 0 lets them in free.
  const nonPlayer = event.non_player_fee != null &&
    event.non_player_fee !== event.player_fee && [
      "Non-player fee",
      event.non_player_fee ? inr(event.non_player_fee) : "Free"
    ];
  return [team, player, nonPlayer].filter(Boolean);
};

// Closed by default: it is for looking back, not for match days.
const Fees = props => (
  <Show when={props.event && rows(props.event).length}>
    <details class="mt-2">
      <summary class="custom inline-flex min-h-[44px] cursor-pointer items-center rounded-lg pr-10 text-sm font-semibold text-gray-700 hover:text-field-indigo-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2">
        Fees
      </summary>
      <dl
        aria-label="Fees"
        class="flex flex-wrap gap-x-6 gap-y-1 pb-1 text-sm text-gray-700"
      >
        <For each={rows(props.event)}>
          {([label, amount, note]) => (
            <div class="flex flex-wrap items-baseline gap-x-1.5">
              <dt class="text-gray-600">{label}</dt>
              <dd class="font-semibold tabular-nums text-gray-900">{amount}</dd>
              <Show when={note}>
                <dd class="text-gray-600">({note})</dd>
              </Show>
            </div>
          )}
        </For>
      </dl>
    </details>
  </Show>
);

export default Fees;
