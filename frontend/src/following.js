import { createQuery } from "@tanstack/solid-query";
import { createSignal } from "solid-js";

import { istWallNow, matchState } from "./homeTones";
import {
  fetchUserAccessByTournamentSlug,
  fetchUserRegistrations
} from "./queries";

export const MAX_STARRED = 3;
export const CAP_REASON = `You can follow up to ${MAX_STARRED} teams. Unfollow one first.`;
export const STORAGE_NOTE =
  "Following needs browser storage, which is turned off in this browser.";

export const myTeamIds = (registrations, eventId) =>
  (registrations ?? [])
    .filter(reg => reg.event_id === eventId)
    .map(reg => reg.team.id);

const key = slug => `follow:${slug}`;

// Bumped on every toggle so each reader of the stars updates together.
const [version, setVersion] = createSignal(0);

export const starredTeamIds = slug => {
  version();
  try {
    const ids = JSON.parse(localStorage.getItem(key(slug)));
    return Array.isArray(ids) ? ids.filter(Number.isInteger) : [];
  } catch {
    return [];
  }
};

const [blocked, setBlocked] = createSignal(false);
export const storageBlocked = blocked;

export const toggleStar = (slug, teamId) => {
  try {
    const ids = starredTeamIds(slug);
    const next = ids.includes(teamId)
      ? ids.filter(id => id !== teamId)
      : [...ids, teamId];
    localStorage.setItem(key(slug), JSON.stringify(next));
    setVersion(v => v + 1);
    return true;
  } catch {
    setBlocked(true);
    return false;
  }
};

const inTournament = known => id => !known || known.includes(id);

// Only the first three saved stars count, so stars saved before the cap
// existed never show as followed without a row in the card.
export const followedStars = (slug, known) =>
  starredTeamIds(slug).filter(inTournament(known)).slice(0, MAX_STARRED);

export const starredAtCap = (slug, known) =>
  followedStars(slug, known).length >= MAX_STARRED;

// The user's own teams, then the followed stars.
export const followedTeamIds = (mine, starred, known) => {
  const own = mine.filter(inTournament(known));
  const stars = starred
    .filter(inTournament(known))
    .slice(0, MAX_STARRED)
    .filter(id => !own.includes(id));
  return [...own, ...stars];
};

const plays = (match, teamId) =>
  match.team_1?.id === teamId || match.team_2?.id === teamId;

const byTime = (a, b) => Date.parse(a.time) - Date.parse(b.time);

// What a followed team is doing: its live match, else the next one, else a
// match waiting for its score, else the last result.
export const teamSnapshot = (matches, teamId, now = istWallNow()) => {
  const mine = (matches ?? []).filter(match => plays(match, teamId));
  const inState = state =>
    mine.filter(match => matchState(match, now) === state).sort(byTime);
  const [live] = inState("live");
  if (live) return { kind: "live", match: live };
  const [next] = inState("scheduled");
  if (next) return { kind: "next", match: next };
  const awaiting = inState("awaiting").at(-1);
  if (awaiting) return { kind: "awaiting", match: awaiting };
  const last = inState("final").at(-1);
  if (last) return { kind: "last", match: last };
  return { kind: "none" };
};

export const untilStart = (time, now = istWallNow()) => {
  const minutes = Math.max(0, Math.round((Date.parse(time) - now) / 60000));
  const parts = [
    [Math.floor(minutes / 1440), "d"],
    [Math.floor((minutes % 1440) / 60), "h"],
    [minutes < 1440 ? minutes % 60 : 0, "m"]
  ]
    .filter(([n]) => n)
    .map(([n, unit]) => `${n}${unit}`);
  return `in ${parts.join(" ") || "0m"}`;
};

// Teams on the signed-in user's roster at this event, then the starred ones.
// `tournament` is a function returning the tournament, once it has loaded.
export const createFollowing = (slug, tournament) => {
  const registrations = createQuery(
    () => ["me-registrations"],
    fetchUserRegistrations
  );
  const access = createQuery(
    () => ["user-access", slug()],
    () => fetchUserAccessByTournamentSlug(slug())
  );
  const mine = () => {
    const eventId = tournament()?.event?.id;
    const rostered =
      registrations.isSuccess && eventId
        ? myTeamIds(registrations.data, eventId)
        : [];
    const playing = access.isSuccess ? access.data?.playing_team_id : null;
    return playing ? [...new Set([...rostered, playing])] : rostered;
  };
  const teamIds = () => tournament()?.teams?.map(team => team.id) ?? [];
  const all = () => followedTeamIds(mine(), starredTeamIds(slug()), teamIds());
  const adminTeamIds = () =>
    (access.isSuccess ? access.data?.admin_team_ids : null) ?? [];
  return { mine, all, teamIds, adminTeamIds };
};
