import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { check } from "solid-heroicons/solid-mini";
import { Show } from "solid-js";

import {
  clock,
  ink,
  istWallNow,
  matchClock,
  matchState,
  tint
} from "../../homeTones";
import { divisionName } from "../../ui";
import { Disc } from "../home/disc";
import TeamLogo from "../ui/TeamLogo";
import { CountdownRing, FIELD_TILE } from "./art";
import {
  asMatch,
  hasPassed,
  kindOf,
  longDay,
  matchScore
} from "./calendarModel";

const DAY_MS = 864e5;

const plain = text => text.replace(":00 ", " ");

const meta = (occ, item) => {
  const bits = [];
  if (item.kind === "match") {
    bits.push(
      `${plain(matchClock(item.start))}–${plain(matchClock(item.end))}`,
      item.extra.match?.field?.name,
      item.extra.tournament?.title
    );
  } else if (item.kind === "election") {
    const at = occ.edge === "e" ? item.end : item.start;
    bits.push(`${occ.note} ${plain(clock(at))}`);
  } else if (item.kind === "form_closes") {
    bits.push(`Form closes ${plain(clock(item.start))}`);
  } else if (item.kind === "announcement_date") {
    bits.push(`From ${item.description}`);
  } else if (item.kind === "tournament") {
    bits.push(
      occ.note,
      divisionName[item.extra.tournament?.type],
      item.location
    );
  } else {
    bits.push(occ.note, item.extra.tournament?.title ?? item.description);
  }
  return bits.filter(Boolean).join(" · ");
};

const untilStart = item => {
  const mins = Math.round((Date.parse(item.start) - istWallNow()) / 60000);
  const hours = mins >= 60 ? `${Math.floor(mins / 60)}h ` : "";
  return `in ${hours}${mins % 60}m`;
};

const badge = (occ, item, day, today) => {
  if (item.kind === "match") {
    const state = matchState(asMatch(item));
    const score = matchScore(item);
    if (state === "live") return { live: score ? `Live ${score}` : "Live" };
    if (score) return { chip: score };
    if (state === "scheduled" && day === today)
      return { text: untilStart(item) };
    return null;
  }
  if (item.kind === "form_closes" && hasPassed(item.start)) return null;
  if (item.kind === "tournament" && day === today) return { live: "On now" };
  const left = (Date.parse(day) - Date.parse(today)) / DAY_MS;
  if (
    (kindOf(item.kind).group === "deadlines" || occ.edge === "e") &&
    left >= 0 &&
    left <= 10
  )
    return {
      text: left === 0 ? "today" : left === 1 ? "tomorrow" : `${left} days`,
      tone: true,
      left
    };
  return null;
};

const Badge = props => {
  const b = () => badge(props.occ, props.occ.item, props.day, props.today);
  return (
    <Show
      when={
        !(props.occ.item.kind === "form_closes" && props.occ.item.extra.filled)
      }
      fallback={
        <span class="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-field-green-50 px-2.5 py-0.5 text-[13px] font-bold text-field-green-700">
          <Icon path={check} aria-hidden="true" class="h-4 w-4" />
          Filled
        </span>
      }
    >
      <Show when={b()}>
        <span
          class={clsx(
            "inline-flex items-center gap-1.5 whitespace-nowrap text-[13px] font-bold",
            b().live
              ? "text-red-700"
              : b().tone
                ? ink[kindOf(props.occ.item.kind).tone]
                : "text-gray-600"
          )}
        >
          <Show when={b().live}>
            <span class="livedot h-2 w-2 rounded-full bg-red-600" />
          </Show>
          <Show when={b().tone}>
            <CountdownRing daysLeft={b().left} />
          </Show>
          <Show when={b().chip} fallback={b().live ?? b().text}>
            <span class="rounded-lg bg-gray-100 px-2 py-0.5 tabular-nums text-gray-900">
              {b().chip}
            </span>
          </Show>
        </span>
      </Show>
    </Show>
  );
};

const Tile = props => (
  <span
    aria-hidden="true"
    class={clsx(
      "grid h-10 w-10 flex-none place-items-center rounded-[11px]",
      props.item.kind === "tournament"
        ? FIELD_TILE
        : `${tint[props.tone]} ${ink[props.tone]}`,
      props.past && "opacity-60"
    )}
  >
    <Show
      when={props.item.kind === "match"}
      fallback={
        <Show when={props.item.kind !== "tournament"}>
          <Icon path={props.icon} class="h-5 w-5" />
        </Show>
      }
    >
      <Disc size={26} />
    </Show>
  </span>
);

const Row = props => {
  const item = () => props.occ.item;
  const kind = () => kindOf(item().kind);
  const past = () => props.day < props.today;
  const text = () => meta(props.occ, item());
  const match = () => (item().kind === "match" ? item().extra.match : null);
  const label = () =>
    item().kind === "form_closes"
      ? `Form: ${item().title}, ${longDay(props.day)}, closes ${plain(clock(item().start))}${item().extra.filled ? ", filled" : ""}`
      : `${kind().label}: ${item().title}, ${longDay(props.day)}, ${text()}`;
  return (
    <li>
      <button
        type="button"
        data-id={item().uid}
        aria-label={label()}
        onClick={() => props.onSelect(item())}
        class={clsx(
          "lift flex min-h-[64px] w-full items-center gap-3 rounded-2xl border p-3 text-left",
          props.selected?.uid === item().uid
            ? "border-field-indigo-500 bg-white"
            : past()
              ? "border-gray-100 bg-gray-50"
              : "border-gray-200 bg-white"
        )}
      >
        <Tile
          item={item()}
          tone={kind().tone}
          icon={kind().icon}
          past={past()}
        />
        <span class="flex min-w-0 flex-1 flex-col gap-0.5">
          <span
            class={clsx(
              "flex items-center gap-1.5 text-[15.5px] font-bold leading-snug [overflow-wrap:anywhere]",
              past() ? "text-gray-700" : "text-gray-900"
            )}
          >
            <Show when={match()}>
              <span class="flex flex-none">
                <TeamLogo
                  team={{ ...match().team_1, image: match().team_1.logo }}
                  class="!h-6 !w-6 !text-[10px]"
                  ring="ring-white"
                />
                <TeamLogo
                  team={{ ...match().team_2, image: match().team_2.logo }}
                  class="-ml-2 !h-6 !w-6 !text-[10px]"
                  ring="ring-white"
                />
              </span>
            </Show>
            <span>{item().title}</span>
          </span>
          <span class="text-[13.5px] text-gray-600">{text()}</span>
          <span class="mt-0.5 sm:hidden">
            <Badge occ={props.occ} day={props.day} today={props.today} />
          </span>
        </span>
        <span class="hidden flex-none sm:block">
          <Badge occ={props.occ} day={props.day} today={props.today} />
        </span>
      </button>
    </li>
  );
};

export default Row;
