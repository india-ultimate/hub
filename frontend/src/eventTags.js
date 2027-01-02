import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  academicCap,
  bolt,
  faceSmile,
  map,
  userGroup,
  users
} from "solid-heroicons/outline";
import { checkBadge } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import {
  ageMasters,
  ageOpen,
  ageU18,
  ageU24,
  beach,
  grass,
  medal,
  nationals,
  regionals,
  sectionals,
  wheelchair
} from "./icons";

export const SANCTIONED = "Sanctioned by India Ultimate";
// /tournaments?iu=1 shows only sanctioned events.
export const SANCTIONED_LINK = "/tournaments?iu=1";

// Event tags, matching the choices on server Event. One table drives the
// create form (every entry), the chips (chip: on the tournament page; and on
// cards where standsOut) and the /tournaments filters (filter: by its name).
// [value, icon] pairs: the label is the value.
const tagChoices = pairs =>
  pairs.map(([value, icon]) => ({ value, label: value, icon }));
const yesNo = [
  { value: "true", label: "Yes" },
  { value: "false", label: "No" }
];

export const tournamentTags = [
  { name: "is_iu_sanctioned", label: SANCTIONED, options: yesNo },
  {
    name: "is_subscription_needed",
    label: "IU membership required",
    options: yesNo
  },
  {
    name: "age",
    label: "Age Division",
    options: tagChoices([
      ["Open", ageOpen],
      ["Masters", ageMasters],
      ["U24", ageU24],
      ["U18", ageU18]
    ]),
    chip: true,
    // The usual age needs no chip, and a bare "Open" reads as the Opens division.
    plain: "Open",
    standsOut: v => v !== "Open",
    filter: true
  },
  {
    name: "surface",
    label: "Surface",
    options: tagChoices([
      ["Grass", grass],
      ["Beach", beach]
    ]),
    chip: true,
    standsOut: v => v === "Beach",
    filter: true
  },
  {
    name: "level",
    label: "Level",
    options: tagChoices([
      ["Club", userGroup],
      ["State", map],
      ["College", academicCap],
      ["Rec", faceSmile]
    ]),
    chip: true,
    standsOut: v => v !== "Club"
  },
  {
    name: "stage",
    label: "Stage",
    options: tagChoices([
      ["Nationals", nationals],
      ["Regionals", regionals],
      ["Sectionals", sectionals],
      ["Standalone", medal]
    ]),
    chip: true,
    standsOut: v => v !== "Standalone",
    filter: true
  },
  {
    name: "format",
    label: "Format",
    options: tagChoices([
      ["7v7", users],
      ["5v5", users]
    ]),
    chip: true
  },
  {
    name: "skill_division",
    label: "Skill Division",
    options: tagChoices([["Not split"], ["Elite", bolt], ["Challenger", bolt]]),
    chip: true,
    standsOut: () => true
  },
  {
    name: "is_adaptive",
    label: "Adaptive (e.g. Wheelchair)",
    options: yesNo,
    chip: true,
    icon: wheelchair,
    chipText: "Adaptive",
    standsOut: () => true
  }
];

const seal = "h-5 w-5 shrink-0 text-field-indigo-500";

// After a card's title, like a verified tick.
export const SanctionedSeal = () => (
  <span class="ml-1 inline-flex align-text-bottom">
    <Icon path={checkBadge} aria-hidden="true" class={seal} />
    <span class="sr-only">{SANCTIONED}</span>
  </span>
);

export const SanctionedPill = () => (
  <A
    href={SANCTIONED_LINK}
    class={clsx(
      chip,
      chipLink,
      "bg-field-indigo-50 text-field-indigo-700 ring-1 ring-field-indigo-500/20"
    )}
  >
    <Icon path={checkBadge} aria-hidden="true" class="h-4 w-4 shrink-0" />
    {SANCTIONED}
  </A>
);

export const SanctionedNote = () => (
  <p class="mt-2 text-sm text-gray-600">An official India Ultimate event.</p>
);

// A chip for each tag the event has. On cards, only those that stand out.
const chipsFor = (event, onlyStandouts) =>
  tournamentTags
    .filter(tag => tag.chip)
    .flatMap(tag => {
      const value = event?.[tag.name];
      if (value === null || value === undefined || value === false) return [];
      if (value === tag.plain) return [];
      if (onlyStandouts && !tag.standsOut?.(value)) return [];
      if (value === true) return [{ tag, icon: tag.icon, text: tag.chipText }];
      const option = tag.options.find(o => o.value === value);
      if (!option) return [];
      return [{ tag, value, icon: option.icon, text: option.label }];
    });

const chip =
  "inline-flex items-center gap-1.5 rounded-full bg-gray-100 px-2.5 py-1 text-xs font-bold text-gray-700";
// Linked chips keep a 44px tap area without growing.
const chipLink =
  "relative before:absolute before:inset-x-0 before:-inset-y-[7px] before:content-[''] hover:bg-gray-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2";

export const TagChips = props => {
  const chips = () => chipsFor(props.event, props.variant === "card");
  return (
    <Show when={chips().length}>
      <ul class={clsx("flex flex-wrap gap-2", props.class)}>
        <For each={chips()}>
          {c => {
            const Body = () => (
              <>
                <Icon
                  path={c.icon}
                  aria-hidden="true"
                  class="h-4 w-4 shrink-0"
                />
                {c.text}
              </>
            );
            return (
              <li>
                <Show
                  when={props.variant === "page" && c.tag.filter && c.value}
                  fallback={
                    <span class={chip}>
                      <Body />
                    </span>
                  }
                >
                  <A
                    href={`/tournaments?${c.tag.name}=${encodeURIComponent(c.value)}`}
                    class={clsx(chip, chipLink)}
                  >
                    <Body />
                  </A>
                </Show>
              </li>
            );
          }}
        </For>
      </ul>
    </Show>
  );
};
