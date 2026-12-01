import { For, Show } from "solid-js";

import { ink, tint } from "../../homeTones";
import { ordinal } from "../../seedSource";
import { spiritAverages, teamRecord } from "../../tournamentStats";

const signed = n => (n > 0 ? `+${n}` : String(n));

// Where the team stands, labelled for what is known: the final placing once the
// tournament is over, else the bracket it has reached, else its rank in its
// pool or Swiss group, else its seed.
const position = props => {
  const seeding = Object.entries(props.tournament?.current_seeding ?? {});
  const slot = seeding.find(([, id]) => Number(id) === props.teamId)?.[0];
  if (props.tournament?.status === "COM" && slot)
    return `Finished ${ordinal(Number(slot))}`;
  const later = props.matches.find(m => m.bracket || m.position_pool);
  if (later?.bracket)
    return `In Bracket ${later.bracket.name.replace("-", "–")}`;
  if (later?.position_pool)
    return `In Position Pool ${later.position_pool.name}`;
  const ranked = props.groups.find(g => g.rank);
  if (ranked) return `Rank ${ranked.rank} in ${ranked.name}`;
  if (props.tournament?.seeded !== false && slot) return `Seed ${slot}`;
  return "Not ranked yet";
};

const TeamTiles = props => {
  const record = () => teamRecord(props.matches, props.teamId, props.byes ?? 0);
  const spirit = () => spiritAverages(props.matches, props.teamId);
  const tiles = () => [
    {
      id: "record",
      tone: "peacock",
      label: "Record (W-L-D)",
      value: `${record().w}-${record().l}-${record().d}`
    },
    {
      id: "gd",
      tone: "green",
      label: "Goal difference",
      value: record().played ? signed(record().gd) : "–"
    },
    {
      id: "spirit",
      tone: "saffron",
      label: "Spirit from opponents",
      value: spirit().games ? spirit().points.toFixed(2) : "–",
      sub: spirit().games
        ? `avg of ${spirit().games} ${spirit().games === 1 ? "game" : "games"}`
        : "No spirit scores yet"
    },
    {
      id: "position",
      tone: "indigo",
      label: "Position",
      value: position(props)
    }
  ];
  return (
    <Show when={props.matches}>
      <div
        class="mb-2 mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 md:gap-3"
        data-testid="team-tiles"
      >
        <For each={tiles()}>
          {tile => (
            <div
              class={`min-w-0 rounded-2xl p-3 md:p-4 ${tint[tile.tone]}`}
              data-testid={`tile-${tile.id}`}
            >
              <div
                class={`text-[11px] font-bold uppercase tracking-wider md:text-xs ${ink[tile.tone]}`}
              >
                {tile.label}
              </div>
              <div
                class={`mt-1 font-display font-extrabold [text-wrap:balance] ${
                  tile.value.length > 10
                    ? "text-base md:text-xl"
                    : "text-xl md:text-2xl"
                } ${ink[tile.tone]}`}
              >
                {tile.value}
              </div>
              <Show when={tile.sub}>
                <div class={`mt-0.5 text-xs font-semibold ${ink[tile.tone]}`}>
                  {tile.sub}
                </div>
              </Show>
            </div>
          )}
        </For>
      </div>
    </Show>
  );
};

export default TeamTiles;
