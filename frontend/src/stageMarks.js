import { matchState } from "./homeTones.js";

// "live" while a game of the stage is being played at `now`, "done" once every
// game is final, else null.
export const stageStatus = (games, now) => {
  if (games.length === 0) return null;
  if (games.some(m => matchState(m, now) === "live")) return "live";
  return games.every(m => m.status === "COM") ? "done" : null;
};

// Keep the chosen stage while it has a tab; otherwise the inferred one, else the first.
export const pickStage = (active, tabIds, inferred) => {
  if (tabIds.includes(active)) return active;
  return tabIds.includes(inferred) ? inferred : (tabIds[0] ?? null);
};
