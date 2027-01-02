import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import {
  createSolidTable,
  flexRender,
  getCoreRowModel
} from "@tanstack/solid-table";
import { Icon } from "solid-heroicons";
import { handRaised } from "solid-heroicons/outline";
import {
  arrowRight,
  checkCircle,
  plus,
  xCircle,
  xMark
} from "solid-heroicons/solid";
import {
  createEffect,
  createSignal,
  For,
  Match,
  onCleanup,
  Show,
  Switch
} from "solid-js";

import { playerRoles } from "../../constants";
import { ChevronLeft, ChevronRight } from "../../icons";
import {
  fetchUser,
  getRecommendedPlayers,
  invitePlayerToSeries,
  registerYourselfToSeries,
  searchPlayers
} from "../../queries";
import { chip, selectClass, table as tableStyle } from "../../ui";
import Info from "../alerts/Info";
import Modal from "../Modal";
import ErrorPopover from "../popover/ErrorPopover";
import SuccessPopover from "../popover/SuccessPopover";
import Button from "../ui/Button";
import DiscSpinner from "../ui/DiscSpinner";

const AddToRoster = props => {
  let modalRef;
  let successPopoverRef, errorPopoverRef, errorModalRef;
  const [status, setStatus] = createSignal("");
  const [error, setError] = createSignal({});

  const queryClient = useQueryClient();
  const userQuery = createQuery(() => ["me"], fetchUser);

  const registerYourselfMutation = createMutation({
    mutationFn: registerYourselfToSeries,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["series-roster"] })
  });

  createEffect(function onMutationComplete() {
    if (registerYourselfMutation.isSuccess) {
      setStatus("Added player to series roster");
      successPopoverRef.showPopover();
    }
    if (registerYourselfMutation.isError) {
      const failure = registerYourselfMutation.error;
      // The server's body can carry a description and an action to offer.
      const mutationError =
        typeof failure.body === "object" && failure.body?.message
          ? failure.body
          : { message: failure.message };
      setError(mutationError);
      setStatus(mutationError.message);
      // Show error modal for long errors with a description, possibly an action button also
      if (mutationError.description) {
        errorModalRef.showModal();
      } else {
        errorPopoverRef.showPopover();
      }
    }
  });

  return (
    <div class="flex flex-col gap-2 sm:flex-row">
      <Show
        when={
          !props.roster
            ?.map(reg => reg.player.id)
            .includes(userQuery.data?.player?.id)
        }
      >
        <Button
          variant="ghost"
          class="w-full sm:w-auto"
          onClick={() => {
            registerYourselfMutation.mutate({
              series_slug: props.seriesSlug,
              team_slug: props.teamSlug
            });
          }}
        >
          <Icon path={handRaised} aria-hidden="true" class="h-5 w-5" />
          Add myself
        </Button>
      </Show>

      <Button class="w-full sm:w-auto" onClick={() => modalRef.showModal()}>
        <Icon path={plus} aria-hidden="true" class="h-5 w-5" />
        Invite a player
      </Button>
      <Modal
        ref={modalRef}
        title={
          <span class="font-display font-bold text-gray-900">
            Adding a new player to the roster
          </span>
        }
        close={() => modalRef.close()}
      >
        <AddPlayerRegistrationForm
          roster={props.roster}
          invitees={props.invitees}
          seriesSlug={props.seriesSlug}
          teamSlug={props.teamSlug}
        />
      </Modal>
      <SuccessPopover ref={successPopoverRef}>
        <div class="flex flex-row items-center gap-2">
          <Icon path={checkCircle} class="h-6 w-6 text-field-green-700" />
          <div class="font-medium">{status()}</div>
        </div>
      </SuccessPopover>

      <ErrorPopover ref={errorPopoverRef}>
        <div class="flex flex-row items-center gap-2">
          <Icon path={xCircle} class="h-6 w-6 text-red-700" />
          <div class="font-medium">{status()}</div>
        </div>
      </ErrorPopover>

      <Modal
        ref={errorModalRef}
        close={() => errorModalRef.close()}
        fullWidth={true}
        title={
          <div class="flex flex-row gap-2">
            <div>
              <Icon path={xCircle} class="inline h-6 w-6 text-red-700" />
            </div>
            <div class="font-medium text-red-700">{status()}</div>
          </div>
        }
      >
        <div class="flex w-full flex-col justify-between gap-4 pb-2">
          <div class="text-gray-700">{error().description}</div>
          <div class="place-self-end">
            <Button href={`${error().action_href}`} variant="ghost" size="sm">
              {error().action_name}
              <Icon path={arrowRight} aria-hidden="true" class="h-3 w-3" />
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
};

const field =
  "block h-12 w-full rounded-xl border border-gray-300 bg-white px-4 text-base text-gray-900 placeholder:text-gray-500 hover:border-gray-400 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20";

const DataTable = props => (
  <>
    <div class={`${tableStyle.wrap} mt-3`}>
      <table class={tableStyle.table}>
        <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
          <For each={props.table.getHeaderGroups()}>
            {headerGroup => (
              <tr>
                <For each={headerGroup.headers}>
                  {header => (
                    <th
                      colSpan={header.colSpan}
                      class="px-3 py-3 font-semibold"
                    >
                      {header.isPlaceholder
                        ? null
                        : flexRender(
                            header.column.columnDef.header,
                            header.getContext()
                          )}
                    </th>
                  )}
                </For>
              </tr>
            )}
          </For>
        </thead>
        <tbody class={tableStyle.body}>
          <For each={props.table.getRowModel().rows}>
            {row => (
              <tr>
                <For each={row.getVisibleCells()}>
                  {cell => (
                    <td class="px-3 py-3">
                      {flexRender(
                        cell.column.columnDef.cell,
                        cell.getContext()
                      )}
                    </td>
                  )}
                </For>
              </tr>
            )}
          </For>
        </tbody>
      </table>
    </div>
    <div class="mt-4 flex items-center justify-center gap-2 text-sm text-gray-700">
      <Button
        variant="ghost"
        size="sm"
        onClick={() => props.table.previousPage()}
        disabled={!props.table.getCanPreviousPage()}
      >
        <ChevronLeft width={20} />
        Previous
      </Button>
      <span>
        Page{" "}
        <strong>
          {props.table.getState().pagination.pageIndex + 1} of{" "}
          {props.table.getPageCount().toLocaleString()}
        </strong>
      </span>
      <Button
        variant="ghost"
        size="sm"
        onClick={() => props.table.nextPage()}
        disabled={!props.table.getCanNextPage()}
      >
        Next
        <ChevronRight width={20} />
      </Button>
    </div>
  </>
);

const AddPlayerRegistrationForm = componentProps => {
  const [search, setSearch] = createSignal("");
  const [pagination, setPagination] = createSignal({
    pageIndex: 0,
    pageSize: 5
  });
  const [recommendedPagination, setRecommendedPagination] = createSignal({
    pageIndex: 0,
    pageSize: 5
  });
  const [status, setStatus] = createSignal("");
  // The role the next invitation offers. Staff roles don't take a player spot.
  const [role, setRole] = createSignal("DFLT");

  const queryClient = useQueryClient();

  // Shared helper functions for checking roster status
  const isPlayerInRoster = playerId => {
    return componentProps.roster?.map(reg => reg.player.id).includes(playerId);
  };

  const isPlayerInvited = playerId => {
    return componentProps.invitees
      .filter(invite => invite.to_player.id === playerId)
      .map(invite => invite.status)
      .includes("Pending");
  };

  const invitePlayerMutation = createMutation({
    mutationFn: invitePlayerToSeries,
    onSuccess: () => {
      queryClient.invalidateQueries(["series-invitations-sent"]);
      queryClient.invalidateQueries(["recommended-players"]);
      queryClient.invalidateQueries(["players", "search"]);
    }
  });

  createEffect(function onMutationComplete() {
    if (invitePlayerMutation.isSuccess) {
      setStatus("Invited player to the roster");
    }
    if (invitePlayerMutation.isError) {
      setStatus(
        `Couldn't add to the roster: ${invitePlayerMutation.error.message}`
      );
    }
  });

  onCleanup(() => setStatus(""));

  const dataQuery = createQuery(
    () => ["players", "search", search(), pagination()],
    () =>
      search().trim().length > 2 ? searchPlayers(search(), pagination()) : []
  );

  const recommendedPlayersQuery = createQuery(
    () => [
      "recommended-players",
      componentProps.teamSlug,
      recommendedPagination()
    ],
    () =>
      getRecommendedPlayers(componentProps.teamSlug, recommendedPagination())
  );

  createEffect(() => {
    if (search()) {
      setPagination({
        pageIndex: 0,
        pageSize: 5
      });
    }
  });

  const defaultColumns = [
    {
      accessorKey: "full_name",
      id: "full_name",
      header: () => <span>Player name</span>,
      cell: props => (
        <div>
          <div class="font-semibold text-gray-900">{props.getValue()}</div>
          <div class="break-all text-xs text-gray-600">
            {props.row.original.email}
          </div>
          <div class="flex flex-wrap gap-1.5 pt-1">
            <For each={props.row.original.teams}>
              {team => (
                <span class={`${chip} bg-gray-100 text-gray-700`}>
                  {team.name}
                </span>
              )}
            </For>
          </div>
        </div>
      )
    },
    {
      accessorKey: "id",
      id: "actions",
      header: () => <span>Actions</span>,
      cell: props => (
        <Switch>
          <Match when={isPlayerInRoster(props.getValue())}>
            <span class={`${chip} bg-field-green-50 text-field-green-700`}>
              Added to roster
            </span>
          </Match>
          <Match when={isPlayerInvited(props.getValue())}>
            <span
              class={`${chip} bg-field-marigold-50 text-field-marigold-700`}
            >
              Invited
            </span>
          </Match>
          <Match
            when={
              !isPlayerInRoster(props.getValue()) &&
              !isPlayerInvited(props.getValue())
            }
          >
            <Button
              variant="ghost"
              size="sm"
              onClick={() =>
                invitePlayerMutation.mutate({
                  series_slug: componentProps.seriesSlug,
                  team_slug: componentProps.teamSlug,
                  body: {
                    to_player_id: props.getValue(),
                    role: role()
                  }
                })
              }
              disabled={invitePlayerMutation.isLoading}
            >
              <Show
                when={!invitePlayerMutation.isLoading}
                fallback={"Loading..."}
              >
                Invite
              </Show>
            </Button>
          </Match>
        </Switch>
      )
    }
  ];

  const table = createSolidTable({
    get data() {
      return dataQuery.data?.items ?? [];
    },
    columns: defaultColumns,
    get rowCount() {
      return dataQuery.data?.count;
    },
    get state() {
      return {
        get pagination() {
          return pagination();
        }
      };
    },
    onPaginationChange: setPagination,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true
  });

  const recommendedPlayersTable = createSolidTable({
    get data() {
      return recommendedPlayersQuery.data?.items ?? [];
    },
    columns: defaultColumns,
    get rowCount() {
      return recommendedPlayersQuery.data?.count;
    },
    get state() {
      return {
        get pagination() {
          return recommendedPagination();
        }
      };
    },
    onPaginationChange: setRecommendedPagination,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true
  });

  return (
    <div class="w-full p-2">
      <h2 class="w-full text-left font-display text-lg font-bold text-gray-900">
        Add players to roster
      </h2>
      <p class="w-full text-left text-sm text-gray-600">
        Search players by name or email (min. 3 letters)
      </p>
      <label
        for="invite-role"
        class="mt-4 block text-sm font-semibold text-gray-900"
      >
        Invite as
      </label>
      <select
        id="invite-role"
        class={`${selectClass} mt-1`}
        value={role()}
        onChange={e => setRole(e.target.value)}
      >
        <For each={playerRoles}>
          {choice => (
            <option value={choice.value}>
              {choice.value === "DFLT" ? "Player" : choice.label}
            </option>
          )}
        </For>
      </select>
      <div class="relative my-4 w-full">
        <div class="pointer-events-none absolute inset-y-0 start-0 flex items-center ps-3">
          <svg
            class="h-4 w-4 text-gray-500"
            aria-hidden="true"
            xmlns="http://www.w3.org/2000/svg"
            fill="none"
            viewBox="0 0 20 20"
          >
            <path
              stroke="currentColor"
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="m19 19-4-4m0-7A7 7 0 1 1 1 8a7 7 0 0 1 14 0Z"
            />
          </svg>
        </div>
        <input
          type="search"
          id="player-search"
          class={`${field} pe-32 ps-10 [&::-webkit-search-cancel-button]:hidden`}
          placeholder="Player name"
          required
          value={search()}
          onChange={e => {
            setSearch(e.target.value);
          }}
        />
        <div class="absolute inset-y-0 end-1 flex items-center">
          <button
            type="button"
            aria-label="Clear search"
            onClick={() => setSearch("")}
            class="inline-flex h-11 w-11 items-center justify-center rounded-xl text-gray-500 hover:text-gray-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            <Icon path={xMark} aria-hidden="true" class="h-5 w-5" />
          </button>
          <Button type="submit" size="sm">
            Search
          </Button>
        </div>
      </div>

      <Show
        when={table.getRowModel().rows.length > 0}
        fallback={
          <div>
            <Show
              when={dataQuery.isLoading}
              fallback={
                <Info
                  text={
                    search().trim().length > 2
                      ? "No players found."
                      : "Enter at least 3 letters to search"
                  }
                />
              }
            >
              <DiscSpinner standalone size={24} />
            </Show>
          </div>
        }
      >
        <DataTable table={table} />
      </Show>

      <div class="mt-8">
        <h2 class="w-full text-left font-display text-lg font-bold text-gray-900">
          Recommended players
        </h2>
        <p class="w-full text-left text-sm text-gray-600">
          Players who have previously played with this team
        </p>

        <Show
          when={recommendedPlayersTable.getRowModel().rows.length > 0}
          fallback={
            <div class="mt-3">
              <Show
                when={recommendedPlayersQuery.isLoading}
                fallback={<Info text="No recommended players found." />}
              >
                <DiscSpinner standalone size={24} />
              </Show>
            </div>
          }
        >
          <DataTable table={recommendedPlayersTable} />
        </Show>
      </div>
      <p class="my-2 text-sm text-gray-700" role="status">
        {status()}
      </p>
    </div>
  );
};

export default AddToRoster;
