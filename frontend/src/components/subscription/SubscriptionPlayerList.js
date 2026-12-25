import { Icon } from "solid-heroicons";
import { trash } from "solid-heroicons/solid";
import { For, Match, Show, Switch } from "solid-js";

import { inr } from "../../money";
import { Bar } from "../../skeletons/primitives";
import { selectClass, table } from "../../ui";

// "Community Subscription" reads as "Community" under a Tier heading.
const tierWord = name => name?.replace(/ Subscription$/, "");

const SubscriptionPlayerList = props => {
  const pending = player => props.pricesPending || props.pendingFor(player.id);

  return (
    <div>
      <div class={`my-4 ${table.wrap}`}>
        <table aria-busy={props.totalPending} class={table.table}>
          <caption class="bg-white p-4 text-left font-display text-lg font-extrabold text-gray-900">
            Selected Players
            <p class="mt-1 font-sans text-sm font-normal text-gray-600">
              List of players for whom subscription is being paid
            </p>
          </caption>
          <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
            <tr>
              <th scope="col" class="px-2 py-3 font-semibold sm:px-4">
                Player
              </th>
              <th scope="col" class="px-2 py-3 font-semibold sm:px-4">
                Tier
              </th>
              <th scope="col" class="px-2 py-3 font-semibold sm:px-4">
                Fee
              </th>
              <th scope="col" class="px-2 py-3 font-semibold">
                Delete
              </th>
            </tr>
          </thead>
          <tbody class={table.body}>
            <Show when={props.players.length === 0}>
              <tr>
                <td colspan={4} class="py-6 text-center text-gray-600">
                  No Players Selected
                </td>
              </tr>
            </Show>
            <For each={props.players}>
              {player => (
                <tr>
                  <th
                    scope="row"
                    class="px-2 py-3 font-semibold text-gray-900 sm:px-4"
                  >
                    {player.full_name} {player.is_minor ? "*" : ""}
                  </th>
                  <td class="px-2 py-3 sm:px-4">
                    <Switch>
                      <Match when={pending(player)}>
                        <Bar class="h-9 w-full" />
                      </Match>
                      <Match when={props.pricesFailed}>
                        <span class="text-sm text-gray-700">
                          Price not loaded
                        </span>
                      </Match>
                      <Match when={props.plansFor(player.id).length === 0}>
                        <span class="text-sm text-gray-700">
                          {props.heldFor(player.id)
                            ? `Holds ${props.heldFor(
                                player.id
                              )}; there is no higher tier`
                            : "No tier is on sale to them"}
                        </span>
                      </Match>
                      <Match when={true}>
                        <select
                          aria-label={`Tier for ${player.full_name}`}
                          aria-describedby={
                            props.planFor(player.id)?.kind === "upgrade"
                              ? `upgrade-note-${player.id}`
                              : undefined
                          }
                          class={`${selectClass} min-w-[7rem]`}
                          value={props.tierFor(player.id)}
                          onChange={e =>
                            props.onTierChange(player.id, e.target.value)
                          }
                        >
                          <For each={props.plansFor(player.id)}>
                            {/* `selected`, not just the select's `value`: Solid
                                sets that value before these options exist, so
                                the browser would show the first tier instead. */}
                            {plan => (
                              <option
                                value={plan.slug}
                                selected={
                                  plan.slug === props.tierFor(player.id)
                                }
                              >
                                {tierWord(plan.name)}
                              </option>
                            )}
                          </For>
                        </select>
                        <Show
                          when={props.planFor(player.id)?.kind === "upgrade"}
                        >
                          <p
                            id={`upgrade-note-${player.id}`}
                            class="mt-1 text-xs font-semibold text-field-indigo-700"
                          >
                            {props.heldFor(player.id)
                              ? `Upgrade from ${tierWord(
                                  props.heldFor(player.id)
                                )}`
                              : "Upgrade your current subscription"}
                          </p>
                        </Show>
                      </Match>
                    </Switch>
                  </td>
                  {/* The server's price for the chosen tier, never one this
                      page worked out. */}
                  <td class="whitespace-nowrap px-2 py-3 sm:px-4">
                    <Switch>
                      <Match when={pending(player)}>
                        <Bar class="inline-block h-4 w-14" />
                      </Match>
                      <Match when={props.pricesFailed}>—</Match>
                      <Match when={!props.planFor(player.id)}>
                        <span class="text-gray-600">No charge</span>
                      </Match>
                      <Match when={true}>
                        <span class="font-semibold text-gray-900">
                          {inr(props.planFor(player.id).amount)}
                        </span>
                        <Show
                          when={props.planFor(player.id).kind === "upgrade"}
                        >
                          <span class="block text-xs text-gray-600">
                            Upgrade
                          </span>
                        </Show>
                      </Match>
                    </Switch>
                  </td>
                  <td>
                    <button
                      aria-label={`Remove ${player.full_name}`}
                      class="flex min-h-11 w-full min-w-11 items-center justify-center rounded-full text-center text-sm font-medium text-red-700 transition duration-150 ease-out hover:bg-red-50 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-red-700/20"
                      onClick={() =>
                        props.onPlayerPayingStatusChange(player, false)
                      }
                    >
                      <Icon
                        path={trash}
                        style={{ width: "20px", display: "inline" }}
                      />
                    </button>
                  </td>
                </tr>
              )}
            </For>
          </tbody>
        </table>
      </div>
      <div class="mb-4 rounded-2xl border border-gray-200 bg-white p-4 text-gray-700 md:p-5">
        <p class="font-display font-extrabold text-gray-900">
          Paying India Ultimate subscription fee:
        </p>
        <p class="mt-1">
          Players being charged:{" "}
          <Switch>
            <Match when={props.pricesFailed}>—</Match>
            <Match when={props.totalPending}>
              <Bar class="inline-block h-4 w-6 align-middle" />
            </Match>
            <Match when={true}>{props.count}</Match>
          </Switch>
        </p>
        <p class="mt-1">
          Validity: {props.startDate} to {props.endDate}
        </p>
        <p class="mt-2 font-display text-lg font-extrabold text-gray-900">
          Total Amount:{" "}
          <Switch>
            <Match when={props.pricesFailed}>—</Match>
            <Match when={props.totalPending}>
              <Bar class="inline-block h-4 w-14 align-middle" />
            </Match>
            <Match when={true}>{inr(props.fee)}</Match>
          </Switch>
        </p>
      </div>
    </div>
  );
};
export default SubscriptionPlayerList;
