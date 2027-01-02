import { globeAlt, shoppingBag } from "solid-heroicons/outline";
import { createEffect } from "solid-js";

import { postTournamentVisit } from "./queries";

export const focusRing =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2";

export const LINKS = {
  website: { label: "Website", icon: globeAlt },
  shop: { label: "Shop", icon: shoppingBag },
  instagram: { label: "Instagram", icon: null }
};

const counted = new Intl.NumberFormat("en-IN");
const share = digits =>
  new Intl.NumberFormat("en-IN", {
    style: "percent",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  });

export const count = n => counted.format(n);
export const percent = (rate, digits = 1) => share(digits).format(rate);

const indiaToday = () =>
  new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

// One visit per device per day: nothing leaves the device but the tournament id.
export const countVisit = tournamentId => {
  const key = `partners:visit:${tournamentId}`;
  const day = indiaToday();
  try {
    if (localStorage.getItem(key) === day) return;
    localStorage.setItem(key, day);
  } catch {
    // Storage is blocked: count the visit anyway.
  }
  postTournamentVisit(tournamentId).catch(() => {});
};

export const useVisitCount = id => {
  let counted;
  createEffect(() => {
    if (id() && id() !== counted) {
      counted = id();
      countVisit(counted);
    }
  });
};
