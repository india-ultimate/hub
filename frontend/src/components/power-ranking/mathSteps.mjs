// Baselines for rows of squares stacked down from `top`: each row is as tall
// as its square (at least `min`), with `gap` under it for the square's side.
export const rowBaselines = (sides, top, min = 12, gap = 18) => {
  let y = top;
  return sides.map(side => {
    y += Math.max(min, side);
    const baseline = y;
    y += gap;
    return baseline;
  });
};
