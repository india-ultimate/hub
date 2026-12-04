import {
  academicCap,
  arrowPath,
  calendarDays,
  checkBadge,
  clock,
  envelopeOpen,
  flag,
  identification,
  megaphone,
  ticket,
  trophy,
  userGroup
} from "solid-heroicons/outline";

import { followedStars } from "../../following";
import { groupByDay, itemDays } from "./calendarDates.js";

export * from "./calendarDates.js";

const kind = (group, label, icon, tone) => ({ group, label, icon, tone });
const deadline = (label, icon = clock) =>
  kind("deadlines", label, icon, "marigold");
const expiry = (label, icon) => kind("deadlines", label, icon, "red");

export const KINDS = {
  tournament: kind("tournaments", "Tournament", trophy, "green"),
  series: kind("tournaments", "Series", userGroup, "indigo"),
  series_transfer: kind("tournaments", "Series transfer", arrowPath, "indigo"),
  season_starts: kind("tournaments", "Season starts", flag, "indigo"),
  season_ends: kind("tournaments", "Season ends", flag, "indigo"),
  match: kind("matches", "Match", calendarDays, "peacock"),
  election: kind("elections", "Election", megaphone, "saffron"),
  team_reg_opens: deadline("Team registration opens", ticket),
  team_reg_closes: deadline("Team registration closes"),
  team_late_ends: deadline("Late team entry ends"),
  team_partial_deadline: deadline("Partial-roster deadline"),
  player_reg_opens: deadline("Player registration opens", ticket),
  player_reg_closes: deadline("Player registration closes"),
  player_late_ends: deadline("Late player entry ends"),
  membership_ends: expiry("Membership ends", identification),
  accreditation_expires: expiry("Accreditation expires", academicCap),
  college_id_expires: expiry("College ID expires", identification),
  invite_expires: deadline("Invitation expires", envelopeOpen),
  series_invite_expires: deadline("Series invitation expires", envelopeOpen),
  series_rsvp: deadline("Series RSVP", checkBadge)
};

const FALLBACK = kind("deadlines", "Date", calendarDays, "gray");

export const kindOf = name => KINDS[name] ?? FALLBACK;

// A multi-day tournament is on every day it runs; anything else long is
// listed on its first and last day only.
const occursOn = (item, day) => {
  const days = itemDays(item);
  return (
    item.kind === "tournament" ||
    day === days[0] ||
    day === days[days.length - 1]
  );
};

export const dayGroups = items =>
  new Map(
    [...groupByDay(items)]
      .map(([day, list]) => [day, list.filter(i => occursOn(i, day))])
      .filter(([, list]) => list.length)
  );

const MAX_FOLLOWED = 12;

export const followedTeamIdsFromStorage = () => {
  try {
    const ids = new Set();
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key?.startsWith("follow:"))
        followedStars(key.slice("follow:".length)).forEach(id => ids.add(id));
    }
    return [...ids].slice(0, MAX_FOLLOWED);
  } catch {
    return [];
  }
};
