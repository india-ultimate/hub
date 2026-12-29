import { createMemo, createSignal, For, Show } from "solid-js";

import { gameBreakdown, signed } from "../../powerRating";
import RatingBars from "./RatingBars";

// Why every team sits where it does in a published Power Ranking: each Power
// Rating split into its two parts, and one team's games with their implied ratings.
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
  const teamGames = createMemo(() =>
    gameBreakdown(team(), games(), ratings()).map(g => ({
      ...g,
      key: `${g.opponent}-${g.scored}-${g.conceded}`,
      label: `v ${name(g.opponent)} ${g.scored}-${g.conceded}`,
      opp: g.oppRating
    }))
  );
  const selectId = () => `power-team-${props.poolName}`;

  return (
    <div class="my-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
      <section class="rounded-2xl border border-gray-200 bg-white p-4">
        {/* As tall as the team picker beside it, so both cards line up. */}
        <h3 class="flex min-h-[44px] items-center font-display text-base font-bold text-gray-900">
          Power Rating = Average Opponent Rating + Average Score Differential
        </h3>
        <RatingBars
          class="mt-3"
          compact
          labelsLeft
          rows={props.rows.map((r, i) => ({
            key: r.team_id,
            label: `${i + 1}. ${name(r.team_id)} · ${r.wins}-${r.losses}`,
            opp: r.opp_rating,
            diff: r.avg_diff
          }))}
          legend={[
            "Avg Opponent Rating",
            "Avg Score Differential",
            "Power Rating"
          ]}
          caption={`${props.title}: Power Rating = Average Opponent Rating + Average Score Differential`}
        />
      </section>
      <section class="rounded-2xl border border-gray-200 bg-white p-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="font-display text-base font-bold text-gray-900">
            Implied rating per game
          </h3>
          <label class="flex items-center gap-2 text-sm text-gray-700">
            <span>Team</span>
            <select
              id={selectId()}
              class="min-h-[44px] rounded-lg border border-gray-300 bg-white px-2 text-sm font-semibold text-gray-900 focus:border-field-indigo-500 focus:outline-none focus:ring-4 focus:ring-field-indigo-500/20"
              value={team()}
              onChange={e => setPicked(Number(e.target.value))}
            >
              <For each={props.rows}>
                {r => <option value={r.team_id}>{name(r.team_id)}</option>}
              </For>
            </select>
          </label>
        </div>
        <p class="mt-1 text-xs text-gray-600">
          Opponent Rating + Score Differential = implied rating. The average of
          a team's implied ratings is its Power Rating.
        </p>
        <Show
          when={teamGames().length}
          fallback={
            <p class="mt-3 text-sm text-gray-700">No completed games.</p>
          }
        >
          <RatingBars
            class="mt-3"
            compact
            labelsLeft
            rows={teamGames()}
            rowName="Game"
            reference={{ label: "Power Rating", value: ratings()[team()] }}
            legend={["Opponent Rating", "Score Differential", "Implied Rating"]}
            caption={`${name(team())}: implied rating per game`}
          />
          <div class="mt-3 overflow-x-auto">
            <table class="w-full text-left text-sm" data-testid="team-games">
              <caption class="sr-only">{name(team())}'s games</caption>
              <thead class="text-xs uppercase tracking-wider text-gray-600">
                <tr>
                  <th scope="col" class="py-2 pr-2 font-semibold">
                    Opponent
                  </th>
                  <th scope="col" class="px-2 py-2 text-right font-semibold">
                    Opponent Rating
                  </th>
                  <th scope="col" class="px-2 py-2 text-right font-semibold">
                    Score Differential
                  </th>
                  <th scope="col" class="py-2 pl-2 text-right font-semibold">
                    Implied Rating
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
                        {name(g.opponent)} {g.scored}-{g.conceded}
                      </th>
                      <td class="px-2 py-2 text-right tabular-nums">
                        {signed(g.oppRating)}
                      </td>
                      <td class="px-2 py-2 text-right tabular-nums">
                        {signed(g.diff, 0)}
                      </td>
                      <td class="py-2 pl-2 text-right font-bold tabular-nums text-gray-900">
                        {signed(g.implied)}
                      </td>
                    </tr>
                  )}
                </For>
              </tbody>
            </table>
          </div>
        </Show>
      </section>
    </div>
  );
};

export default PowerBreakdown;
