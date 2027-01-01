import { createMemo, createSignal, For, Show } from "solid-js";

import { signed } from "../../powerRating";
import Card from "../ui/Card";
import FitChart from "./FitChart";
import RatingBars from "./RatingBars";

// Why every team sits where it does in a published Power Ranking: each Power
// Rating split into its two parts, and how well the ratings fit every game, with
// one team's games picked out.
// rows: the pool's results in rank order; matches: the pool's matches.
const PowerBreakdown = props => {
  const name = id => props.teamName(id) ?? "";
  const ratings = createMemo(() =>
    Object.fromEntries(props.rows.map(r => [r.team_id, r.rating]))
  );
  const games = createMemo(() =>
    props.matches
      .filter(m => m.status === "COM" && m.team_1 && m.team_2)
      .map(m => [m.team_1.id, m.team_2.id, m.score_team_1, m.score_team_2])
  );
  const [picked, setPicked] = createSignal();
  // The standings keep team ids as strings; games carry numbers.
  const team = () => Number(picked() ?? props.rows[0]?.team_id);
  // The team's games from its side: what happened against what its rating and
  // its opponent's estimate.
  const teamGames = createMemo(() =>
    games().flatMap(([a, b, x, y]) => {
      if (a !== team() && b !== team()) return [];
      const [opponent, scored, conceded] = a === team() ? [b, x, y] : [a, y, x];
      return [
        {
          opponent,
          scored,
          conceded,
          actual: scored - conceded,
          estimated: ratings()[team()] - ratings()[opponent]
        }
      ];
    })
  );
  const selectId = () => `power-team-${props.poolName}`;
  // A team without games (a no-show) has no rating, as the table's dash says.
  const exact = () => {
    const row = props.rows.find(r => Number(r.team_id) === team());
    return row && row.wins + row.losses + (row.draws ?? 0) > 0
      ? row.rating_exact
      : undefined;
  };

  return (
    <div class="my-6 grid grid-cols-1 gap-6 lg:grid-cols-2 lg:items-start">
      <Card as="section">
        {/* As tall as the team picker beside it, so both cards line up. */}
        {/* Each term in the colour of its mark below. */}
        <h3 class="flex min-h-[44px] items-center font-display text-base font-bold text-gray-900">
          <span>
            <span class="text-field-indigo-500">Power Rating</span>
            {" = "}
            <span class="text-field-peacock-700">Average Opponent Rating</span>
            {" + "}
            <span class="text-field-saffron-700">
              Average Score Differential
            </span>
          </span>
        </h3>
        <RatingBars
          class="mt-3"
          compact
          labelsLeft
          rows={props.rows
            .map((r, i) => ({
              key: r.team_id,
              label: `${i + 1}. ${name(r.team_id)}`,
              // Not "2–0", which reads as a score.
              sub: `${r.wins}W ${r.losses}L`,
              opp: r.opp_rating,
              diff: r.avg_diff,
              games: r.wins + r.losses + (r.draws ?? 0)
            }))
            .filter(row => row.games > 0)}
          legend={[
            "Avg Opponent Rating",
            "Avg Score Differential",
            "Power Rating"
          ]}
          caption={`${props.title}: Power Rating = Average Opponent Rating + Average Score Differential`}
        />
      </Card>
      <Card as="section">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="font-display text-base font-bold text-gray-900">
            How close each game came
          </h3>
          <label class="flex items-center gap-2 text-sm text-gray-700">
            <span>Team</span>
            <select
              id={selectId()}
              class="min-h-[44px] rounded-xl border border-gray-300 bg-white px-2 text-sm font-semibold text-gray-900 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20"
              value={team()}
              onChange={e => setPicked(Number(e.target.value))}
            >
              <For each={props.rows}>
                {/* selected: a refetch replaces every option, and the browser
                    would otherwise fall back to the first one. */}
                {r => (
                  <option
                    value={r.team_id}
                    selected={String(r.team_id) === String(team())}
                  >
                    {name(r.team_id)}
                  </option>
                )}
              </For>
            </select>
          </label>
        </div>
        <p class="mt-2 text-sm text-gray-700 [text-wrap:pretty]">
          Each game sits across at its <em class="pr-0.5">estimated</em> score
          differential, the gap between the two teams' Power Ratings, and up at
          its <em class="pr-0.5">actual</em> one. A game on the dashed line went
          exactly as estimated. For {name(team())}, each{" "}
          <strong class="text-red-700">red line</strong> is the difference.
        </p>
        <Show when={exact() !== undefined}>
          <p class="mt-1 text-sm text-gray-700" data-testid="power-exact">
            {name(team())}'s Power Rating, unrounded:{" "}
            <strong class="tabular-nums text-field-indigo-500">
              {signed(exact(), 6)}
            </strong>
          </p>
        </Show>
        <FitChart
          class="mt-3"
          games={games()}
          ratings={ratings()}
          team={team()}
          name={name}
          scope={props.title}
        />
        <Show
          when={teamGames().length}
          fallback={
            <p class="mt-3 text-sm text-gray-700">No completed games.</p>
          }
        >
          <div class="mt-3 overflow-x-auto">
            <table class="w-full text-left text-sm" data-testid="team-games">
              <caption class="sr-only">{name(team())}'s games</caption>
              <thead class="text-xs uppercase tracking-wider text-gray-600">
                <tr>
                  <th scope="col" class="py-2 pr-2 font-semibold">
                    Game
                  </th>
                  <th scope="col" class="px-2 py-2 text-right font-semibold">
                    Actual
                  </th>
                  <th scope="col" class="px-2 py-2 text-right font-semibold">
                    Estimated
                  </th>
                  <th scope="col" class="px-2 py-2 text-right font-semibold">
                    Difference
                  </th>
                  <th scope="col" class="py-2 pl-2 text-right font-semibold">
                    Difference²
                  </th>
                </tr>
              </thead>
              <tbody class="divide-y divide-gray-100">
                <For each={teamGames()}>
                  {g => (
                    <tr>
                      <th
                        scope="row"
                        class="py-2 pr-2 font-medium text-gray-900"
                      >
                        v {name(g.opponent)} {g.scored}–{g.conceded}
                      </th>
                      <td class="px-2 py-2 text-right tabular-nums">
                        {signed(g.actual, 0)}
                      </td>
                      <td class="px-2 py-2 text-right tabular-nums">
                        {signed(g.estimated)}
                      </td>
                      {/* The red line's length, in its colour. */}
                      <td class="px-2 py-2 text-right font-semibold tabular-nums text-red-700">
                        {signed(g.actual - g.estimated)}
                      </td>
                      <td class="py-2 pl-2 text-right font-bold tabular-nums text-red-700">
                        {((g.actual - g.estimated) ** 2).toFixed(2)}
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </Show>
      </Card>
    </div>
  );
};

export default PowerBreakdown;
