import { For, Show } from "solid-js";

const COLS = {
  1: "md:grid-cols-1",
  2: "md:grid-cols-2",
  3: "md:grid-cols-3",
  4: "md:grid-cols-4",
  5: "md:grid-cols-5"
};

const INDIGO = "bg-field-indigo-50";
const PEACOCK = "bg-field-peacock-50";

const tiles = team => {
  const { record, spirit, tournaments } = team;
  const places = tournaments.map(t => t.placement).filter(Boolean);
  const titles = places.filter(p => p === 1).length;
  const podiums = places.filter(p => p <= 3).length;
  const list = [];
  if (record) {
    const { wins, losses, draws, played } = record;
    list.push({
      id: "record",
      label: draws ? "Won–lost–drawn" : "Won–lost",
      value: `${wins}–${losses}${draws ? `–${draws}` : ""}`,
      bg: INDIGO,
      text: "text-field-indigo-700"
    });
    list.push({
      id: "win-rate",
      label: "Win rate",
      value: `${Math.round((wins / played) * 100)}%`,
      bg: PEACOCK,
      text: "text-field-peacock-700"
    });
  }
  if (titles)
    list.push({
      id: "titles",
      label: titles === 1 ? "Tournament won" : "Tournaments won",
      value: titles,
      bg: "bg-green-50",
      text: "text-green-800"
    });
  if (podiums)
    list.push({
      id: "podiums",
      label: podiums === 1 ? "Podium" : "Podiums",
      value: podiums,
      bg: "bg-field-saffron-50",
      text: "text-field-saffron-700"
    });
  if (spirit != null)
    list.push({
      id: "spirit",
      label: "Spirit avg",
      value: spirit.toFixed(1),
      bg: "bg-yellow-50",
      text: "text-yellow-800"
    });
  return list;
};

const TeamStats = props => {
  const list = () => tiles(props.team);
  return (
    <Show when={list().length}>
      <dl class={`mt-5 grid grid-cols-2 gap-2 md:gap-4 ${COLS[list().length]}`}>
        <For each={list()}>
          {tile => (
            <div
              data-tile={tile.id}
              class={`flex flex-col-reverse rounded-xl p-2 text-center last:odd:col-span-2 md:p-4 md:last:odd:col-span-1 ${tile.bg}`}
            >
              <dt class="text-xs font-semibold uppercase tracking-wide text-gray-700">
                {tile.label}
              </dt>
              <dd
                class={`font-display text-2xl font-extrabold md:text-3xl ${tile.text}`}
              >
                {tile.value}
              </dd>
            </div>
          )}
        </For>
      </dl>
    </Show>
  );
};

export default TeamStats;
