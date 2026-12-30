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

// How far to slide each disc's label sideways so labels on discs closer than
// `gap` don't overlap: close pairs are pushed apart evenly until none is.
export const labelNudges = (xs, gap) => {
  const order = xs.map((x, i) => i).sort((a, b) => xs[a] - xs[b]);
  const at = [...xs];
  for (let pass = 0; pass < 20; pass++) {
    order.slice(1).forEach((i, k) => {
      const short = gap - (at[i] - at[order[k]]);
      if (short > 1e-9) {
        at[i] += short / 2;
        at[order[k]] -= short / 2;
      }
    });
  }
  return at.map((x, i) => x - xs[i]);
};
