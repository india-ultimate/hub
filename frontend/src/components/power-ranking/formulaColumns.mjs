import { signed } from "../../powerRating.js";

// One formula value, or an en dash before the pool has a result.
export const shown = value => (value === undefined ? "–" : signed(value));

// The second term of "opp + diff": the operator stays "+", so a negative value
// goes in brackets and a positive one drops its own "+".
export const addend = value => {
  const text = shown(value);
  return text.startsWith("−") ? `(${text})` : text.replace("+", "");
};
