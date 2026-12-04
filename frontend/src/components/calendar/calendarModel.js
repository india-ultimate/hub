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
import {
  clock as clockTime,
  istDay,
  liveScore,
  matchClock,
  matchState
} from "../../homeTones";
import { occurrences, occurrenceTime } from "./calendarDates.js";

export * from "./calendarDates.js";

const discIcon = {
  path: () => (
    <>
      <ellipse cx="12" cy="10.5" rx="9.5" ry="5.5" />
      <ellipse cx="12" cy="10.5" rx="5.5" ry="2.8" />
      <path d="M2.5 10.5v3c0 3 4.2 5.5 9.5 5.5s9.5-2.5 9.5-5.5v-3" />
    </>
  ),
  outline: true,
  mini: false
};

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
  match: kind("matches", "Match", discIcon, "peacock"),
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

// Day -> occurrences ({ item, note, edge }) in time order.
export const dayGroups = items => {
  const days = new Map();
  for (const item of items)
    for (const { day, note, edge } of occurrences(item)) {
      if (!days.has(day)) days.set(day, []);
      days.get(day).push({ item, note, edge });
    }
  const key = o => occurrenceTime(o.item, o.edge);
  return new Map(
    [...days.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([day, list]) => [
        day,
        list.sort(
          (a, b) =>
            key(a).localeCompare(key(b)) ||
            a.item.title.localeCompare(b.item.title)
        )
      ])
  );
};

export const longDay = day => {
  const d = new Date(`${day}T00:00:00Z`);
  const part = opts =>
    d.toLocaleDateString("en-US", { timeZone: "UTC", ...opts });
  return `${part({ weekday: "long" })} ${+day.slice(8)} ${part({ month: "long" })}`;
};

export const reveal = (days, day) =>
  document.getElementById(`d-${days.find(d => d >= day)}`)?.scrollIntoView({
    block: "start",
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? "auto"
      : "smooth"
  });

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

const dayName = day => {
  const d = new Date(`${day}T00:00:00Z`);
  const part = opts =>
    d.toLocaleDateString("en-US", { timeZone: "UTC", ...opts });
  return `${part({ weekday: "short" })} ${+day.slice(8)} ${part({ month: "short" })}`;
};

const plain = text => text.replace(":00 ", " ");

export const whenText = item => {
  if (item.kind === "match")
    return `${longDay(item.start.slice(0, 10))} · ${plain(matchClock(item.start))}–${plain(matchClock(item.end))}`;
  if (item.kind === "election")
    return `Opens ${dayName(istDay(item.start))}, ${plain(clockTime(item.start))} · closes ${dayName(istDay(item.end))}, ${plain(clockTime(item.end))}`;
  if (item.end && item.end !== item.start)
    return `${dayName(item.start)} – ${dayName(item.end)}`;
  return longDay(item.start.slice(0, 10));
};

export const mapLink = item =>
  item.extra?.match?.field?.location_url ||
  `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(item.location)}`;

const OPEN_LABELS = {
  match: "Open the schedule",
  tournament: "Open tournament",
  team_reg_closes: "Register now",
  player_reg_closes: "Register now",
  team_late_ends: "Register now",
  player_late_ends: "Register now",
  team_partial_deadline: "Register now",
  team_reg_opens: "Registration page",
  player_reg_opens: "Registration page",
  election: "Go to the election",
  invite_expires: "Answer the invitation",
  series_invite_expires: "Answer the invitation",
  series_rsvp: "Answer the invitation",
  accreditation_expires: "Update it now",
  college_id_expires: "Update it now",
  membership_ends: "Renew membership",
  season_starts: "Renew membership",
  season_ends: "Renew membership",
  series: "Open series",
  series_transfer: "Open series"
};

export const openLabel = kind => OPEN_LABELS[kind] ?? "Open in Hub";

export const reasonsFor = (item, followed) => {
  const { role, reason, ward, match } = item.extra ?? {};
  const why = [];
  if (role === "director") why.push("You direct this");
  if (role === "volunteer") why.push("You volunteer");
  if (reason === "team") why.push("Your team plays");
  if (ward) why.push(`${ward}'s`);
  if (item.kind === "match" && item.mine && !ward && reason !== "team")
    why.push("Your team");
  if (item.kind === "match" && !item.mine) {
    const team = [match?.team_1, match?.team_2].find(t =>
      followed.includes(t?.id)
    );
    if (team) why.push(`You follow ${team.name}`);
  }
  if (item.mine && !why.length) why.push("Yours");
  return why;
};

export const asMatch = item => ({
  ...item.extra.match,
  time: item.start,
  duration_mins: (Date.parse(item.end) - Date.parse(item.start)) / 60000,
  ...(item.extra.match?.score && {
    score_team_1: item.extra.match.score[0],
    score_team_2: item.extra.match.score[1]
  })
});

export const matchScore = item => {
  const match = asMatch(item);
  const state = matchState(match);
  return state === "final" || (state === "live" && match.stats)
    ? liveScore(match).join("–")
    : undefined;
};
