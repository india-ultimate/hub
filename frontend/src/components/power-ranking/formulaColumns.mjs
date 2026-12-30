import { signed } from "../../powerRating.js";

// One formula value, or an en dash before the pool has a result.
export const shown = value => (value === undefined ? "–" : signed(value));

// The second term of "opp + diff": the operator stays "+", so a negative value
// goes in brackets and a positive one drops its own "+".
export const addend = value => {
  const text = shown(value);
  return text.startsWith("−") ? `(${text})` : text.replace("+", "");
};

// The opponent part as shown: what the rounded rating leaves after the rounded
// differential, so the three columns always add up, as the server's do.
export const oppPart = (opp, diff, rating) =>
  rating === undefined || diff === undefined
    ? opp
    : Number(rating.toFixed(2)) - Number(diff.toFixed(2));
