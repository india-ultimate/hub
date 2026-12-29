import clsx from "clsx";
import { For, Show } from "solid-js";

// One gender's count. A minimum shows only while it's short, a maximum
// only once it's reached; a gender allowed none of is left out. A max of
// null is no limit, 0 is no one.
const part = (n, letter, label, min, max) => {
  if (max === 0 && n === 0) return null;
  const short = n < min;
  const limited = max != null;
  const over = limited && n > max;
  const note = short
    ? `, need ${min}`
    : over
      ? `, max ${max}`
      : limited && n >= max
        ? ", full"
        : "";
  return { n, letter, label, note, warn: short || over };
};

// "3/10 · 1 M · 2 F". Without a series: "3/15" if the event has its own
// limit, the gender counts if it limits them, else only a count.
const RosterMeter = props => {
  const m = () => props.meter;
  const limited = () => m().max_total != null;
  const byGender = () =>
    props.hasSeries || m().max_male != null || m().max_female != null;
  const parts = () =>
    [
      part(m().male_matching, "M", "male-matching", m().min_male, m().max_male),
      part(
        m().female_matching,
        "F",
        "female-matching",
        m().min_female,
        m().max_female
      )
    ].filter(Boolean);
  const staff = () =>
    m().non_players
      ? ` · ${m().non_players} non-player${m().non_players === 1 ? "" : "s"}`
      : "";
  return (
    <span
      data-roster-totals
      class="text-sm tabular-nums text-gray-600 dark:text-gray-400"
    >
      <Show
        when={byGender() || limited()}
        fallback={`${m().total} ${m().total === 1 ? "player" : "players"}${staff()}`}
      >
        <Show
          when={m().max_total !== 0}
          fallback={
            <span class="text-amber-800 dark:text-amber-300">
              Not eligible · 0 players allowed
            </span>
          }
        >
          <span
            class={clsx(
              limited() &&
                m().total > m().max_total &&
                "font-semibold text-amber-800"
            )}
          >
            {limited()
              ? `${m().total}/${m().max_total}`
              : `${m().total} ${m().total === 1 ? "player" : "players"}`}
          </span>
          <For each={byGender() ? parts() : []}>
            {p => (
              <>
                {" · "}
                <span
                  class={clsx(
                    p.warn && "font-semibold text-amber-800 dark:text-amber-300"
                  )}
                >
                  {p.n} <abbr title={p.label}>{p.letter}</abbr>
                  {p.note}
                </span>
              </>
            )}
          </For>
          {staff()}
        </Show>
      </Show>
    </span>
  );
};

export default RosterMeter;
