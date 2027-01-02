import { A } from "@solidjs/router";
import clsx from "clsx";
import { createMemo, createSignal, For, Show } from "solid-js";

import {
  defaultRound,
  isClean,
  loserRange,
  placeRows,
  roundLabel,
  roundsOf,
  spanOf
} from "../../bracketModel";
import { matchState, matchWhen } from "../../homeTones";
import { useOrigin } from "../../seedContext";
import { feeder, ordinal } from "../../seedSource";
import { chip, chipTone } from "../../ui";
import PillTabs from "../tabs/PillTabs";
import TeamLogo from "../ui/TeamLogo";

// The feeding match of a TBD slot, once both of its teams are known.
const feederOf = (match, no, matches) => {
  const from = feeder(match, match[`placeholder_seed_${no}`], matches);
  return from?.team_1 && from?.team_2 ? from : null;
};

// A TBD slot says who is playing for it once the feeding match has both teams.
const feederText = (match, no, matches) => {
  const from = feederOf(match, no, matches);
  if (!from) return null;
  const seed = match[`placeholder_seed_${no}`];
  const wins =
    seed === Math.min(from.placeholder_seed_1, from.placeholder_seed_2);
  return `${wins ? "Winner" : "Loser"} of ${from.team_1.name} v ${from.team_2.name}`;
};

// Who is in line for a slot: its team, the two teams playing for it, or TBD.
const inLine = (match, no, matches) => {
  const from = feederOf(match, no, matches);
  return (
    match[`team_${no}`]?.name ??
    (from ? `${from.team_1.name}/${from.team_2.name}` : "TBD")
  );
};

const Slot = props => {
  const origin = useOrigin();
  const team = () => props.match[`team_${props.no}`];
  const score = no => props.match[`score_team_${no}`];
  const won = () =>
    props.match.status === "COM" && score(props.no) > score(3 - props.no);
  const note = () =>
    team()
      ? origin(props.match, props.no)
      : (feederText(props.match, props.no, props.matches) ??
        origin(props.match, props.no));
  return (
    <div
      class={clsx(
        "flex items-center justify-between gap-2 px-3 py-2 text-sm",
        won() ? "bg-field-green-50 font-bold" : "font-medium",
        "text-gray-900"
      )}
      data-winner={won() ? "true" : undefined}
    >
      <span class="min-w-0">
        <span class="block truncate">{team()?.name ?? "TBD"}</span>
        <Show when={note()}>
          {text => (
            <span
              class="block truncate text-xs font-normal text-gray-600"
              title={text()}
            >
              {text()}
            </span>
          )}
        </Show>
      </span>
      <Show when={props.match.status === "COM"}>
        <span class="tabular-nums">{score(props.no)}</span>
      </Show>
    </div>
  );
};

const matchTitle = match =>
  match.name ||
  `${ordinal(
    Math.min(match.placeholder_seed_1, match.placeholder_seed_2)
  )} place`;

const Tile = props => {
  const live = () => matchState(props.match) === "live";
  const followed = () =>
    [props.match.team_1?.id, props.match.team_2?.id].some(
      id => id && props.followed?.includes(id)
    );
  const where = () =>
    [
      props.match.field?.name,
      props.match.time ? matchWhen(props.match.time) : null
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    <button
      type="button"
      data-testid="bracket-match"
      data-match-ref={props.match.id}
      data-followed={followed() ? "true" : undefined}
      onClick={() => props.onOpen(props.match)}
      class={clsx(
        "block min-h-[44px] w-full overflow-hidden rounded-lg border bg-white text-left shadow-sm hover:border-field-indigo-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2",
        followed()
          ? "border-field-indigo-500 ring-2 ring-field-indigo-500"
          : "border-gray-200"
      )}
    >
      <div class="truncate bg-gray-50 px-3 py-1 text-xs font-semibold text-gray-600">
        {matchTitle(props.match)}
      </div>
      <Slot match={props.match} no={1} matches={props.matches} />
      <div class="border-t border-gray-100" />
      <Slot match={props.match} no={2} matches={props.matches} />
      <Show when={live() || props.loser || where()}>
        <div class="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-gray-100 px-3 py-1.5">
          <Show when={live()}>
            <span class={clsx(chip, chipTone.red)}>
              <span
                aria-hidden="true"
                class="live-red h-2 w-2 flex-none rounded-full bg-red-600"
              />
              LIVE
            </span>
          </Show>
          <Show when={props.loser}>
            <span
              class={clsx(chip, chipTone.indigo)}
              title={`The loser plays for ${props.loser}`}
            >
              → {props.loser}
            </span>
          </Show>
          <Show when={where()}>
            <span class="text-xs text-gray-600">{where()}</span>
          </Show>
        </div>
      </Show>
    </button>
  );
};

const placeRange = places =>
  places.length > 1
    ? `${ordinal(places[0])}–${ordinal(places.at(-1))}`
    : ordinal(places[0]);

const Places = props => {
  const rows = createMemo(() => placeRows(props.matches));
  const started = () => props.matches.some(m => m.status === "COM");
  const teamAt = place => {
    const id = props.bracket.current_seeding?.[place];
    return id > 0 ? props.teamsMap()[id] : null;
  };
  const pair = match =>
    `${inLine(match, 1, props.matches)} v ${inLine(match, 2, props.matches)}`;
  // A place is final only once its team is known.
  const settled = row => row.final && teamAt(row.places[0]);
  return (
    <Show
      when={started()}
      fallback={
        <p
          class="rounded-2xl border border-gray-200 bg-white px-3 py-3 text-sm text-gray-600"
          data-testid="bracket-places"
        >
          Places are decided after the games.
        </p>
      }
    >
      <ol
        class="divide-y divide-gray-100 overflow-hidden rounded-2xl border border-gray-200 bg-white"
        data-testid="bracket-places"
      >
        <For each={rows()}>
          {row => (
            <li class="flex min-h-[44px] items-center gap-3 px-3 py-2 text-sm">
              <span
                class={clsx(
                  "flex-none font-display font-bold text-gray-900",
                  row.places.length > 1 ? "w-20" : "w-12"
                )}
              >
                {placeRange(row.places)}
              </span>
              <span class="min-w-0 flex-1">
                <Show
                  when={settled(row)}
                  fallback={
                    <span
                      class="block truncate text-gray-600"
                      title={pair(row.match)}
                    >
                      {pair(row.match)}
                    </span>
                  }
                >
                  {team => (
                    <span class="flex items-center gap-2">
                      <Show when={!props.tree}>
                        <TeamLogo team={team()} />
                      </Show>
                      <A
                        class={clsx(
                          "-my-3.5 inline-block py-3.5 font-semibold text-gray-900 hover:underline",
                          props.tree ? "line-clamp-2 break-words" : "truncate"
                        )}
                        href={`/tournament/${props.slug}/team/${team().slug}`}
                      >
                        {team().name}
                      </A>
                    </span>
                  )}
                </Show>
              </span>
              <span
                class={clsx(
                  chip,
                  settled(row) ? chipTone.green : chipTone.done
                )}
              >
                {settled(row) ? "Final" : "In line"}
              </span>
            </li>
          )}
        </For>
      </ol>
    </Show>
  );
};

// Rounds as tabs on phones and for irregular sizes, a column per round on
// desktop for clean ones.
const BracketView = props => {
  const rounds = createMemo(() => roundsOf(props.matches));
  const span = createMemo(() => spanOf(props.matches));
  const size = () => span().end - span().start + 1;
  const clean = createMemo(() => isClean(props.matches));
  const [chosen, setChosen] = createSignal(null);
  const active = () =>
    chosen() ??
    `r${defaultRound(rounds(), m => matchState(m) === "live") ?? "places"}`;
  const tabs = () => [
    ...rounds().map((r, i) => ({
      id: `r${r.number}`,
      label: roundLabel(rounds(), i, span().start)
    })),
    { id: "rplaces", label: "Places" }
  ];
  const loser = (match, index) =>
    clean() ? loserRange(match, index, span().start, size()) : null;
  const tabId = id => `bracket-${props.bracket.id}-${id}`;
  const tree = () => (
    <div
      class="hidden items-stretch gap-4 lg:grid"
      style={{
        "grid-template-columns": `repeat(${rounds().length + 1}, minmax(0, 1fr))`
      }}
      data-testid="bracket-tree"
    >
      <For each={rounds()}>
        {(round, i) => (
          <div class="flex flex-col">
            <h3 class="mb-2 font-display text-sm font-bold text-gray-900">
              {roundLabel(rounds(), i(), span().start)}
            </h3>
            <div class="flex flex-1 flex-col justify-around gap-3">
              <For each={round.matches}>
                {match => (
                  <Tile
                    match={match}
                    matches={props.matches}
                    followed={props.followed}
                    loser={loser(match, i())}
                    onOpen={props.onOpen}
                  />
                )}
              </For>
            </div>
          </div>
        )}
      </For>
      <div>
        <h3 class="mb-2 font-display text-sm font-bold text-gray-900">
          Places
        </h3>
        <Places
          tree
          matches={props.matches}
          bracket={props.bracket}
          teamsMap={props.teamsMap}
          slug={props.slug}
        />
      </div>
    </div>
  );
  return (
    <div data-testid="bracket-view">
      <Show when={clean()}>{tree()}</Show>
      <div class={clean() ? "lg:hidden" : undefined} data-testid="bracket-tabs">
        <PillTabs
          tabs={tabs().map(t => ({ ...t, id: tabId(t.id) }))}
          activeTab={() => tabId(active())}
          onTabChange={id => setChosen(id.replace(tabId(""), ""))}
          align="start"
        />
        <Show
          when={active() !== "rplaces"}
          fallback={
            <Places
              matches={props.matches}
              bracket={props.bracket}
              teamsMap={props.teamsMap}
              slug={props.slug}
            />
          }
        >
          <div class="grid gap-3 sm:grid-cols-2">
            <For
              each={
                rounds().find(r => `r${r.number}` === active())?.matches ?? []
              }
            >
              {match => (
                <Tile
                  match={match}
                  matches={props.matches}
                  followed={props.followed}
                  onOpen={props.onOpen}
                />
              )}
            </For>
          </div>
        </Show>
      </div>
    </div>
  );
};

export default BracketView;
