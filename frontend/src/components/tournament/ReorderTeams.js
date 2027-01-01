import { useDragDropContext } from "@thisbeyond/solid-dnd";
import {
  closestCenter,
  createSortable,
  DragDropProvider,
  DragDropSensors,
  DragOverlay,
  SortableProvider
} from "@thisbeyond/solid-dnd";
import { Icon } from "solid-heroicons";
import { chevronDown, chevronUp } from "solid-heroicons/solid";
import { createSignal, For, Show } from "solid-js";

import { moveTeam } from "../tournament-manager/seedOrder.mjs";

const MoveButton = props => (
  <button
    type="button"
    id={`move-${props.teamId}-${props.direction}`}
    aria-label={`Move ${props.teamName} ${props.direction}`}
    disabled={props.disabled || props.atEdge}
    // Native listener, so the press never reaches the row's drag handler.
    on:pointerdown={e => e.stopPropagation()}
    onClick={() => props.onClick()}
    class="flex min-h-[44px] min-w-[44px] cursor-pointer items-center justify-center rounded-lg text-gray-600 hover:bg-gray-300 hover:text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-40"
    classList={{ invisible: props.atEdge }}
  >
    <Icon
      path={props.direction === "up" ? chevronUp : chevronDown}
      class="h-5 w-5"
      aria-hidden="true"
    />
  </button>
);

const TeamInfo = props => (
  <div class="flex cursor-grab items-center gap-4 p-2 text-start">
    <div class="dark:text-white-400 basis-1/6 rounded-xl border-b border-green-200 bg-green-700 text-center text-white dark:border-green-700 dark:bg-green-800">
      {props.teamSeed + 1}
    </div>
    <div class="min-w-0 flex-1 break-words">{props.teamName}</div>
    <Show when={props.onMove}>
      <div class="flex shrink-0 gap-2">
        <MoveButton
          direction="up"
          teamId={props.teamId}
          teamName={props.teamName}
          disabled={props.disabled}
          atEdge={props.teamSeed === 0}
          onClick={() => props.onMove(props.teamSeed - 1, "up")}
        />
        <MoveButton
          direction="down"
          teamId={props.teamId}
          teamName={props.teamName}
          disabled={props.disabled}
          atEdge={props.teamSeed === props.count - 1}
          onClick={() => props.onMove(props.teamSeed + 1, "down")}
        />
      </div>
    </Show>
  </div>
);

const Sortable = props => {
  const sortable = createSortable(props.teamId);
  const [state] = useDragDropContext();
  return (
    <div
      use:sortable
      class="sortable my-2 rounded-lg border-b border-gray-300 bg-gray-200 text-gray-900 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-400"
      classList={{
        "opacity-25": sortable.isActiveDraggable,
        "transition-transform": !!state.active.draggable
      }}
    >
      <TeamInfo
        teamSeed={props.teamSeed}
        teamId={props.teamId}
        teamName={props.teamsMap[props.teamId]}
        count={props.count}
        disabled={props.disabled}
        onMove={props.onMove}
      />
    </div>
  );
};

/**
 * @param {object} props
 * @param {int[]} props.teams
 * @param {callback} props.updateTeamSeeding
 */
const ReorderTeams = props => {
  const [activeItem, setActiveItem] = createSignal(null);
  const [announcement, setAnnouncement] = createSignal("");

  const onDragStart = ({ draggable }) => setActiveItem(draggable.id);

  const move = (fromIndex, toIndex) => {
    const updatedItems = moveTeam(props.teams, fromIndex, toIndex);
    if (updatedItems !== props.teams) {
      props.updateTeamSeeding(updatedItems);
      props.setIsStandingsEdited(true);
      const teamId = updatedItems[toIndex];
      const message = `${props.teamsMap[teamId]} moved to ${toIndex + 1} of ${updatedItems.length}`;
      // Cleared first, so the same move twice is still announced twice.
      setAnnouncement("");
      setTimeout(() => setAnnouncement(message), 50);
      return teamId;
    }
  };

  // Moving a row in the DOM drops focus; put it back on the moved team.
  const moveWithButton = (fromIndex, toIndex, direction) => {
    const teamId = move(fromIndex, toIndex);
    if (teamId === undefined) return;
    setTimeout(() => {
      const other = direction === "up" ? "down" : "up";
      const same = document.getElementById(`move-${teamId}-${direction}`);
      (same && !same.disabled
        ? same
        : document.getElementById(`move-${teamId}-${other}`)
      )?.focus();
    });
  };

  const onDragEnd = ({ draggable, droppable }) => {
    if (draggable && droppable) {
      move(
        props.teams.indexOf(draggable.id),
        props.teams.indexOf(droppable.id)
      );
    }
  };

  return (
    <DragDropProvider
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      collisionDetector={closestCenter}
    >
      <DragDropSensors />
      <div
        class="column self-stretch transition-opacity"
        classList={{
          "opacity-30": props.disabled
        }}
      >
        <SortableProvider ids={props.teams}>
          <For each={props.teams}>
            {(teamId, seed) => (
              <Sortable
                teamSeed={seed()}
                teamId={teamId}
                teamsMap={props.teamsMap}
                count={props.teams.length}
                disabled={props.disabled}
                onMove={(to, direction) =>
                  moveWithButton(seed(), to, direction)
                }
              />
            )}
          </For>
        </SortableProvider>
      </div>
      <p id="seeding-moved" role="status" class="sr-only">
        {announcement()}
      </p>
      <DragOverlay>
        <div class="sortable my-2 rounded-lg border-b bg-white text-gray-500 dark:border-gray-600 dark:bg-gray-700 dark:text-gray-400">
          <TeamInfo
            teamName={props.teamsMap[activeItem()]}
            teamSeed={props.teams.indexOf(activeItem())}
          />
        </div>
      </DragOverlay>
    </DragDropProvider>
  );
};

export default ReorderTeams;
