import { createQuery } from "@tanstack/solid-query";
import { For, Match, Show, Switch } from "solid-js";

import { eligibilityKey, readySummary } from "../../eligibility";
import { fetchTeamEligibility } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Avatar from "../registration/Avatar";
import Step from "../registration/Step";
import FixList from "./FixList";
import UnpaidChip from "./UnpaidChip";

// The registration page's last step: who on the team can play yet, and
// what the others still have to do.
const ReadyToPlayStep = props => {
  const query = createQuery(
    () => eligibilityKey(props.eventSlug, props.teamSlug),
    () => fetchTeamEligibility(props.eventSlug, props.teamSlug),
    { retry: false, staleTime: 0, refetchOnWindowFocus: true }
  );
  const team = () => query.data?.team;
  const gaps = () => team().players.filter(p => !p.ready);
  const ready = () => team().players.filter(p => p.ready);
  const done = () => team().total > 0 && team().ready === team().total;

  return (
    <Switch>
      <Match when={query.isLoading}>
        <Loading label="Loading who is ready to play">
          <Bar class="mb-2 h-20 w-full !rounded-2xl" />
        </Loading>
      </Match>
      <Match when={team()?.players.length}>
        <Step
          step={{
            key: "ready",
            title: "Ready to play",
            state: done() ? "done" : "current"
          }}
          index={props.index}
          meta={readySummary(team())}
        >
          <div
            class="h-2 overflow-hidden rounded-full bg-gray-200 dark:bg-gray-700"
            role="img"
            aria-label={`${team().ready} of ${team().total} ready`}
          >
            <div
              class="h-full rounded-full bg-field-green-500"
              style={{
                width: `${team().total ? (100 * team().ready) / team().total : 0}%`
              }}
            />
          </div>
          <ul class="divide-y divide-gray-100 dark:divide-gray-800">
            <For each={gaps()}>
              {person => (
                <li class="py-3">
                  <div class="flex items-center gap-3">
                    <Avatar name={person.name} />
                    <span class="min-w-0 flex-1 truncate font-semibold text-gray-900 dark:text-white">
                      {person.name}
                    </span>
                    <Show when={!person.paid}>
                      <UnpaidChip />
                    </Show>
                  </div>
                  <div class="mt-2 sm:pl-11">
                    <FixList person={person} />
                  </div>
                </li>
              )}
            </For>
          </ul>
          <Show when={ready().length}>
            <details class="group">
              <summary class="flex min-h-[44px] cursor-pointer items-center text-sm font-semibold text-field-green-700 dark:text-green-300">
                ✓ {ready().length}{" "}
                {ready().length === 1 ? "other is ready" : "others are ready"}
              </summary>
              <ul class="pb-1 text-sm text-gray-700 dark:text-gray-300">
                <For each={ready()}>
                  {person => (
                    <li class="flex items-center gap-2 py-1">
                      {person.name}
                      <Show when={!person.paid}>
                        <UnpaidChip />
                      </Show>
                    </li>
                  )}
                </For>
              </ul>
            </details>
          </Show>
        </Step>
      </Match>
    </Switch>
  );
};

export default ReadyToPlayStep;
