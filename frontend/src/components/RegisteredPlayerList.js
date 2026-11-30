import { Icon } from "solid-heroicons";
import {
  checkBadge,
  magnifyingGlass,
  xCircle
} from "solid-heroicons/solid-mini";
import { createSignal, For, Match, Show, Switch } from "solid-js";
import { onMount } from "solid-js";

import { apiError } from "../apiError";
import { Loading, TableRowsSkeleton } from "../skeletons/primitives";
import { useStore } from "../store";
import { fieldClass, table } from "../ui";
import { fetchUrl, playerMatches } from "../utils";
import EmptyState from "./ui/EmptyState";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";

const RegisteredPlayerList = () => {
  const [store] = useStore();
  const [players, setPlayers] = createSignal([]);
  const [loading, setLoading] = createSignal(false);
  const [searchText, setSearchText] = createSignal("");

  const [failure, setFailure] = createSignal(null);
  const playersSuccessHandler = async response => {
    if (response.ok) {
      setPlayers(await response.json());
    } else {
      setFailure(await apiError(response));
    }
    setLoading(false);
  };

  const load = () => {
    setFailure(null);
    setLoading(true);
    // FIXME: Paginate
    fetchUrl("/api/players?full_schema=1", playersSuccessHandler, error => {
      setFailure(error);
      setLoading(false);
    });
  };

  onMount(load);

  const shown = () =>
    searchText()
      ? players().filter(p => playerMatches(p, searchText()))
      : players();

  const tick = ok => (
    <>
      <Icon
        path={ok ? checkBadge : xCircle}
        style={{ width: "20px" }}
        class={ok ? "text-field-green-700" : "text-red-700"}
        aria-hidden="true"
      />
      <span class="sr-only">{ok ? "Yes" : "No"}</span>
    </>
  );

  const th = "px-4 py-3 align-bottom";

  return (
    <div class="mx-auto max-w-6xl space-y-4 pb-8">
      <PageTitle
        quiet
        eyebrow="Staff"
        title={`Registered players${players()?.length > 0 ? ` (${players().length})` : ""}`}
      />
      <Switch>
        <Match when={loading()}>
          <Loading label="Loading players">
            <TableRowsSkeleton rows={8} cols={4} />
          </Loading>
        </Match>
        <Match when={!store.data.is_staff && !failure()?.signedOut}>
          <EmptyState title="Staff only" />
        </Match>
        <Match when={failure()}>
          <LoadError
            illustrated
            role="alert"
            error={failure()}
            onRetry={load}
          />
        </Match>
        <Match when={!loading()}>
          <label for="input-group-search" class="sr-only">
            Search
          </label>
          <div class="relative max-w-md">
            <div class="pointer-events-none absolute inset-y-0 left-0 flex items-center pl-3 text-gray-600">
              <Icon
                path={magnifyingGlass}
                style={{ width: "20px" }}
                aria-hidden="true"
              />
            </div>
            <input
              type="text"
              id="input-group-search"
              class={`${fieldClass} !h-11 !py-2 !pl-10 !text-sm`}
              placeholder="Search player"
              onChange={e => setSearchText(e.target.value)}
            />
          </div>
          <Show
            when={shown().length}
            fallback={
              <EmptyState
                title={
                  searchText() ? "No players match" : "No registered players"
                }
              />
            }
          >
            <div class={table.wrap}>
              <table class={`${table.table} min-w-[52rem] tabular-nums`}>
                <thead class="bg-gray-50 text-xs font-semibold uppercase tracking-wider text-gray-600">
                  <tr>
                    <th scope="col" class={th}>
                      Player
                    </th>
                    <th scope="col" class={th}>
                      Team
                    </th>
                    <th scope="col" class={th}>
                      City
                    </th>
                    <th scope="col" class={th}>
                      Active Subscription
                    </th>
                    <th scope="col" class={th}>
                      UC ID
                    </th>
                    <th scope="col" class={th}>
                      Vaccinated
                    </th>
                    <th scope="col" class={th}>
                      Waiver signed
                    </th>
                  </tr>
                </thead>
                <tbody class={table.body}>
                  <For each={shown()}>
                    {player => (
                      <tr>
                        <th
                          scope="row"
                          class="max-w-[16rem] break-words px-4 py-3 font-semibold text-gray-900"
                        >
                          {player.full_name}
                        </th>
                        <td class="max-w-[16rem] break-words px-4 py-3">
                          {player.teams.map(team => team["name"]).join(", ")}
                        </td>
                        <td class="px-4 py-3">{player.city}</td>
                        <td class="px-4 py-3">
                          {tick(player?.subscription?.is_active)}
                        </td>
                        <td class="px-4 py-3">{player?.ultimate_central_id}</td>
                        <td class="px-4 py-3">
                          {tick(player?.vaccination?.is_vaccinated)}
                        </td>
                        <td class="px-4 py-3">
                          {tick(player?.subscription?.waiver_valid)}
                        </td>
                      </tr>
                    )}
                  </For>
                </tbody>
              </table>
            </div>
          </Show>
        </Match>
      </Switch>
    </div>
  );
};
export default RegisteredPlayerList;
