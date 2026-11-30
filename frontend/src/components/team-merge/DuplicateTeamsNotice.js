import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { fetchTeamSuggestions, teamSuggestionsQueryKey } from "../../queries";
import Button from "../ui/Button";
import Card from "../ui/Card";

export const mergeLink = suggestion =>
  `/team/${suggestion.team.slug}/merge?copies=${suggestion.copies
    .map(copy => copy.id)
    .join(",")}`;

const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Teams the signed-in admin runs that have likely copies. Pass teamId to
// show one team's, as its edit page does.
const DuplicateTeamsNotice = props => {
  const query = createQuery(
    () => teamSuggestionsQueryKey(props.teamId),
    () => fetchTeamSuggestions(props.teamId)
  );
  const found = () => (query.data || []).filter(s => !s.pending);

  return (
    <Show when={found().length > 0}>
      <Card
        as="section"
        id="duplicate-teams-notice"
        aria-labelledby="duplicate-teams-title"
        class="mb-6 !border-0 !bg-field-marigold-50 text-sm text-field-marigold-700"
      >
        <h2
          id="duplicate-teams-title"
          class="font-display text-lg font-extrabold"
        >
          <Show
            when={props.teamId}
            fallback={`${count(found().length, "team")} you run may have been added twice`}
          >
            This team may have been added twice
          </Show>
        </h2>
        <ul class="mt-3 space-y-3">
          <For each={found()}>
            {suggestion => (
              <li class="flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
                <span>
                  <Show when={!props.teamId}>
                    <span class="font-bold">{suggestion.team.name.trim()}</span>
                    :{" "}
                  </Show>
                  {suggestion.copies.map(copy => copy.label).join(", ")}{" "}
                  {suggestion.copies.length === 1 ? "has" : "have"} a matching
                  name.
                </span>
                <Button size="sm" href={mergeLink(suggestion)} class="shrink-0">
                  Review and merge
                  <span class="sr-only"> {suggestion.team.name.trim()}</span>
                </Button>
              </li>
            )}
          </For>
        </ul>
        <p class="mt-3">
          One team can play every division and format: Opens, Mixed, Womens,
          5v5, beach. Each tournament gets its own roster.
        </p>
        <p class="mt-1">
          Please merge them soon. If the copies are still around later, our
          staff may merge them or remove the ones that were never used.
        </p>
      </Card>
    </Show>
  );
};

export default DuplicateTeamsNotice;
