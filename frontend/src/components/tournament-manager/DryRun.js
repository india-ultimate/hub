import { createMutation } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { dryRunTournament } from "../../queries";

const bySeverity = (report, severity) =>
  (report?.summary ?? []).filter(problem => problem.severity === severity);

const Problem = props => (
  <li>
    {props.problem.message}{" "}
    <span class="whitespace-nowrap text-gray-700">
      in {props.problem.scenarios} of {props.runs} runs
    </span>
  </li>
);

/**
 * Plays the whole tournament through with made-up scores on the server and
 * shows what would go wrong. Nothing is saved.
 */
const DryRun = props => {
  const run = createMutation({ mutationFn: dryRunTournament });
  const report = () => run.data;
  const runs = () => report()?.scenarios.length ?? 0;
  const errors = () => bySeverity(report(), "error");
  const warnings = () => bySeverity(report(), "warning");
  const count = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  // The one short sentence a screen reader announces when a run ends.
  const status = () => {
    if (run.isLoading || !report()) return "";
    const first = errors().length
      ? count(errors().length, "problem", "problems") + " to fix"
      : `All ${runs()} runs finished`;
    if (!warnings().length)
      return errors().length ? `${first}.` : `${first} with no problems.`;
    return `${first}, ${count(warnings().length, "thing", "things")} to check.`;
  };

  return (
    <section
      aria-labelledby="dry-run-heading"
      class="my-5 rounded-lg border border-gray-200 bg-white p-6"
    >
      <h3 id="dry-run-heading" class="text-lg font-semibold text-gray-900">
        Test the whole schedule
      </h3>
      <p class="mt-1 text-sm text-gray-600">
        Hub plays every game eight ways (favourites win, upsets, close games,
        level pool games, forfeits and three random runs) with its real scoring,
        then undoes it all. Nothing is saved.
      </p>
      <Show when={props.live}>
        <p id="dry-run-live" class="mt-2 text-sm text-yellow-900">
          The tournament is live: score entry may wait while the test runs, up
          to about a minute. Pick a quiet moment.
        </p>
      </Show>
      <button
        type="button"
        id="dry-run"
        disabled={run.isLoading}
        onClick={() => run.mutate({ tournament_id: props.tournamentId })}
        aria-describedby={props.live ? "dry-run-live" : undefined}
        class="mt-3 min-h-[44px] rounded-lg border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-900 hover:bg-gray-100 focus:outline-none focus:ring-4 focus:ring-gray-200 disabled:cursor-wait disabled:opacity-60"
      >
        {run.isLoading ? "Playing every game…" : "Run the test"}
      </button>

      <p id="dry-run-status" role="status" class="sr-only">
        {status()}
      </p>
      <div
        id="dry-run-result"
        aria-busy={run.isLoading}
        class="mt-4 space-y-3 text-sm"
      >
        <Show when={run.isError}>
          <p
            id="dry-run-error"
            role="alert"
            class="rounded-lg bg-red-50 p-4 text-red-800"
          >
            {run.error?.message}
          </p>
        </Show>
        <Show when={report() && !run.isLoading}>
          <Show
            when={errors().length}
            fallback={
              <p class="rounded-lg bg-green-50 p-4 text-green-900">
                <strong>All {runs()} runs finished.</strong> Every game had its
                teams in time and every team ends with one place.
              </p>
            }
          >
            <div class="rounded-lg bg-red-50 p-4 text-red-900">
              <p class="mb-2 font-semibold">
                {errors().length === 1
                  ? "1 problem to fix before the tournament"
                  : `${errors().length} problems to fix before the tournament`}
              </p>
              <ul class="list-inside list-disc space-y-1">
                <For each={errors()}>
                  {problem => <Problem problem={problem} runs={runs()} />}
                </For>
              </ul>
            </div>
          </Show>
          <Show when={warnings().length}>
            <details class="rounded-lg bg-yellow-50 p-4 text-yellow-900">
              <summary class="cursor-pointer font-semibold">
                {warnings().length === 1
                  ? "1 thing to check"
                  : `${warnings().length} things to check`}
              </summary>
              <ul class="mt-2 list-inside list-disc space-y-1">
                <For each={warnings()}>
                  {problem => <Problem problem={problem} runs={runs()} />}
                </For>
              </ul>
            </details>
          </Show>
          <For each={report().notes}>
            {note => <p class="text-gray-700">{note}</p>}
          </For>
        </Show>
      </div>
    </section>
  );
};

export default DryRun;
