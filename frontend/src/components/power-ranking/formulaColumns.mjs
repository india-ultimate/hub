import { roundHalfUp, signed } from "../../powerRating.js";

// One formula value, or an en dash before the pool has a result.
export const shown = (value, digits = 2) =>
  value === undefined ? "–" : signed(value, digits);

// Why a team sits just above the next one it tied with on Power Rating.
const STEPS = {
  "head-to-head": "head-to-head",
  "win percentage": "win percentage",
  "strength of schedule": "strength of schedule (average opponent rating)",
  "points scored": "average points scored"
};
export const tieReason = (step, lotAbove, lotBelow) =>
  step === "lot"
    ? `the lot drawn when the pool was made (${lotAbove} v ${lotBelow})`
    : (STEPS[step] ?? step);

// How many decimals to show each rating, in table order: 2, or more where a
// neighbour rounds the same, until the two differ. 6 at most: the server ranks
// ratings equal to 6 places as tied.
export const ratingDecimals = ratings =>
  ratings.map((rating, i) => {
    if (rating === undefined) return 2;
    const near = [ratings[i - 1], ratings[i + 1]].filter(r => r !== undefined);
    let digits = 2;
    while (
      digits < 6 &&
      near.some(r => signed(r, digits) === signed(rating, digits))
    )
      digits += 1;
    return digits;
  });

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
    : roundHalfUp(rating) - roundHalfUp(diff);
