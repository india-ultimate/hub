import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import {
  fetchTournamentReminders,
  updateTournamentReminders
} from "../../queries";
import Switch from "./Switch";

const List = props => (
  <>
    <h3 class="mb-1 mt-4 font-medium text-gray-900 dark:text-white">
      {props.title}
    </h3>
    <Show
      when={props.rows?.length}
      fallback={<p class="text-sm text-gray-600 dark:text-gray-400">Nothing</p>}
    >
      <ul class="space-y-1 text-sm text-gray-700 dark:text-gray-300">
        <For each={props.rows}>{row => <li>{props.render(row)}</li>}</For>
      </ul>
    </Show>
  </>
);

const TournamentReminders = props => {
  const queryClient = useQueryClient();
  const key = () => ["tournament-reminders", props.tournamentId];
  const query = createQuery({
    queryKey: key,
    queryFn: () => fetchTournamentReminders(props.tournamentId),
    get enabled() {
      return Boolean(props.tournamentId);
    }
  });
  const mutation = createMutation({
    mutationFn: updateTournamentReminders,
    onSuccess: data => queryClient.setQueryData(key(), data)
  });

  return (
    <div class="my-6 rounded-lg border border-gray-200 p-4 dark:border-gray-700">
      <h2 class="mb-3 text-xl font-bold text-blue-500">Reminders</h2>
      <Show when={query.data}>
        {data => (
          <>
            <div class="flex items-center justify-between gap-3">
              <span
                id="tournament-reminders-label"
                class="text-sm text-gray-900 dark:text-white"
              >
                Send reminders for this tournament
              </span>
              <Switch
                id="tournament-reminders-switch"
                labelledby="tournament-reminders-label"
                on={!data().paused}
                disabled={mutation.isLoading}
                onChange={on =>
                  mutation.mutate({
                    tournamentId: props.tournamentId,
                    paused: !on
                  })
                }
              />
            </div>
            <Show when={mutation.isError}>
              <p role="alert" class="text-sm text-red-700 dark:text-red-400">
                {mutation.error.message}
              </p>
            </Show>
            <Show when={!data().enabled}>
              <p class="mt-2 text-sm text-gray-600 dark:text-gray-400">
                Reminders are switched off for all of Hub right now.
              </p>
            </Show>
            <List
              title="Next up"
              rows={data().next}
              render={r =>
                `${r.label}, ${r.when_ist}, ${r.count == null ? "scheduled" : r.count}`
              }
            />
            <List
              title="Sent in the last 24 hours"
              rows={data().sent_24h}
              render={r => `${r.label}, ${r.count}`}
            />
          </>
        )}
      </Show>
    </div>
  );
};

export default TournamentReminders;
