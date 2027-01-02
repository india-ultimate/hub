import { createMutation } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { dryRunTournament } from "../../queries";
import { focusRing } from "../../ui";
import BusyLabel from "../ui/BusyLabel";
import Button from "../ui/Button";
import DiscSpinner from "../ui/DiscSpinner";

const bySeverity = (report, severity) =>
  (report?.summary ?? []).filter(problem => problem.severity === severity);

const Problem = props => (
  <li class="pl-1">
    {props.problem.message}{" "}
    <span class="whitespace-nowrap text-gray-700">
      ({props.problem.scenarios} of {props.runs} runs)
    </span>
  </li>
);

/**
 * Plays the whole tournament through with made-up scores on the server and
 * shows what would go wrong. It plays a copy, so nothing real changes.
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
    if (run.isLoading)
      return "Playing every game. This can take up to a minute.";
    if (!report()) return "";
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
      <p class="mt-1 max-w-prose text-sm text-gray-600">
        Hub plays every game eight ways (favourites win, upsets, close games,
        tied pool games, forfeits and three random runs) with its real scoring,
        on a throwaway copy. The real tournament is never changed, so it is safe
        to run while games are on.
      </p>
      <Button
        id="dry-run"
        variant="ghost"
        class="mt-3"
        aria-disabled={run.isLoading ? "true" : undefined}
        // Held, not disabled, so keyboard focus stays on it while it runs.
        onClick={() =>
          run.isLoading || run.mutate({ tournament_id: props.tournamentId })
        }
      >
        <BusyLabel
          saving={run.isLoading}
          busy={
            <span class="inline-flex items-center gap-2">
              <DiscSpinner size={16} />
              Playing every game…
            </span>
          }
        >
          {report() ? "Run the test again" : "Run the test"}
        </BusyLabel>
      </Button>
      <Show when={run.isLoading}>
        <p aria-hidden="true" class="mt-2 text-sm text-gray-600">
          This can take up to a minute.
        </p>
      </Show>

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
                  ? "1 problem to fix"
                  : `${errors().length} problems to fix`}
              </p>
              <ul class="max-w-prose list-outside list-disc space-y-1 pl-5">
                <For each={errors()}>
                  {problem => <Problem problem={problem} runs={runs()} />}
                </For>
              </ul>
            </div>
          </Show>
          <Show when={warnings().length}>
            <details class="rounded-lg bg-yellow-50 text-yellow-900">
              <summary
                class={`min-h-[44px] cursor-pointer rounded-lg px-4 py-3 font-semibold ${focusRing}`}
              >
                {warnings().length === 1
                  ? "1 thing to check"
                  : `${warnings().length} things to check`}
              </summary>
              <ul class="mx-4 mb-4 max-w-prose list-outside list-disc space-y-1 pl-5">
                <For each={warnings()}>
                  {problem => <Problem problem={problem} runs={runs()} />}
                </For>
              </ul>
            </details>
          </Show>
          <For each={report().notes}>
            {note => <p class="max-w-prose text-gray-700">{note}</p>}
          </For>
        </Show>
      </div>
    </section>
  );
};

export default DryRun;
