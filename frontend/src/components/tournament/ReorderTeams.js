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
    aria-label={`Move ${props.teamName} ${props.direction}`}
    disabled={props.disabled}
    // Native listener, so the press never reaches the row's drag handler.
    on:pointerdown={e => e.stopPropagation()}
    onClick={() => props.onClick()}
    class="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-lg text-gray-600 hover:bg-gray-300 hover:text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:invisible"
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
    <div class="dark:text-white-400 basis-1/6 rounded-xl border-b border-green-200 bg-green-400 text-center text-white dark:border-green-700 dark:bg-green-800">
      {props.teamSeed + 1}
    </div>
    <div class="min-w-0 flex-1 break-words">{props.teamName}</div>
    <Show when={props.onMove}>
      <div class="flex shrink-0">
        <MoveButton
          direction="up"
          teamName={props.teamName}
          disabled={props.disabled || props.teamSeed === 0}
          onClick={() => props.onMove(props.teamSeed - 1)}
        />
        <MoveButton
          direction="down"
          teamName={props.teamName}
          disabled={props.disabled || props.teamSeed === props.count - 1}
          onClick={() => props.onMove(props.teamSeed + 1)}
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
      class="sortable my-2 rounded-lg border-b border-gray-300 bg-gray-200 text-gray-500 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-400"
      classList={{
        "opacity-25": sortable.isActiveDraggable,
        "transition-transform": !!state.active.draggable
      }}
    >
      <TeamInfo
        teamSeed={props.teamSeed}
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

  const onDragStart = ({ draggable }) => setActiveItem(draggable.id);

  const move = (fromIndex, toIndex) => {
    const updatedItems = moveTeam(props.teams, fromIndex, toIndex);
    if (updatedItems !== props.teams) {
      props.updateTeamSeeding(updatedItems);
      props.setIsStandingsEdited(true);
    }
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
                onMove={to => move(seed(), to)}
              />
            )}
          </For>
        </SortableProvider>
      </div>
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
