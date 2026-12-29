// The standings' best-fit chart: where each game's dot and label go.
export const PLOT = { left: 44, right: 292, top: 12, bottom: 260 };

// Labels for chart dots: each takes a spot beside its dot (right, left or
// centred, on its line or one or two lines up or down) inside the plot. Covering
// a grey dot is a small cost; covering another label or a labelled dot is a
// large one, so the cheapest spot keeps the labels readable.
// dots: [{ x, y, mine }]; labels: [{ x, y, width }]; returns each label with
// the left edge `x0` and middle `cy` of its text.
const R = 7; // a dot's radius plus its ring
const HALF = 6; // half a label's height
const CLASH = 100;

// Placed one at a time, so the order matters in a crowded corner: try a few
// and keep the cheapest.
export const placeLabels = (dots, labels, plot) => {
  const by = f => [...labels].sort((p, q) => f(p) - f(q));
  const tries = [
    labels,
    by(l => l.y),
    by(l => -l.y),
    by(l => l.x),
    by(l => -l.x)
  ].map(order => placeInOrder(dots, order, plot));
  const best = tries.reduce((a, b) => (b.total < a.total ? b : a));
  return labels.map(l => best.placed.get(l));
};

const placeInOrder = (dots, labels, plot) => {
  const boxes = [];
  let total = 0;
  const overlaps = (a, b) =>
    a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  const cost = spot =>
    dots
      .filter(d =>
        overlaps(spot, { x0: d.x - R, x1: d.x + R, y0: d.y - R, y1: d.y + R })
      )
      .reduce((sum, d) => sum + (d.mine ? CLASH : 1), 0) +
    CLASH * boxes.filter(b => overlaps(spot, b)).length;
  const placed = labels.map(label => {
    const centred = Math.max(
      plot.left,
      Math.min(label.x - label.width / 2, plot.right - label.width)
    );
    // Rows R + HALF apart, so a label a row up or down clears its own dot.
    const spots = [0, -13, 13, -26, 26].flatMap(dy =>
      [label.x + 9, label.x - 9 - label.width, centred].map(x0 => {
        const cy = label.y + dy;
        return { x0, x1: x0 + label.width, y0: cy - HALF, y1: cy + HALF, cy };
      })
    );
    const inside = spots.filter(
      s =>
        s.x0 >= plot.left &&
        s.x1 <= plot.right &&
        s.y0 >= plot.top &&
        s.y1 <= plot.bottom
    );
    // Wider than the plot: start it at the left edge, at some height inside.
    const room = inside.length
      ? inside
      : spots.filter(
          s => s.x0 === centred && s.y0 >= plot.top && s.y1 <= plot.bottom
        );
    // The first spot wins a tie, so a label stays right beside its dot if it can.
    const best = (room.length ? room : spots).reduce((a, b) =>
      cost(b) < cost(a) ? b : a
    );
    total += cost(best);
    boxes.push(best);
    return [label, { ...label, x0: best.x0, cy: best.cy }];
  });
  return { placed: new Map(placed), total };
};

// One dot per game, the score differential the ratings estimate across, the
// actual one up; `team`'s games stand out and are labelled.
// games: [[team1, team2, score1, score2]]; ratings: { team: rating }.
export const fitLayout = (games, ratings, team, name) => {
  const points = games.map(([a, b, x, y]) => {
    // From the picked team's side; otherwise the higher-rated team's.
    const flip = b === team || (a !== team && ratings[b] > ratings[a]);
    const [side, other, scored, conceded] = flip ? [b, a, y, x] : [a, b, x, y];
    return {
      key: `${a}-${b}-${x}-${y}`,
      team: side,
      other,
      scored,
      conceded,
      actual: scored - conceded,
      estimated: ratings[side] - ratings[other],
      mine: side === team
    };
  });
  // One scale both ways, so the perfect-fit line is 45°; from the lowest value
  // shown (games are drawn from the stronger side, so mostly above zero).
  const values = points.flatMap(p => [p.actual, p.estimated]);
  const [low, high] = [Math.min(0, ...values), Math.max(1, ...values)];
  const step = high - low <= 8 ? 2 : high - low <= 30 ? 5 : 10;
  const pad = (high - low) * 0.08;
  const scale = {
    lo: Math.floor((low - (low < 0 ? pad : 0)) / step) * step,
    hi: Math.ceil((high + pad) / step) * step,
    step
  };
  const ticks = [];
  for (let v = scale.lo; v <= scale.hi; v += step) ticks.push(v);
  const share = v => (v - scale.lo) / (scale.hi - scale.lo);
  const sx = v => PLOT.left + share(v) * (PLOT.right - PLOT.left);
  const sy = v => PLOT.bottom - share(v) * (PLOT.bottom - PLOT.top);
  // The picked team's games last, so they sit on top. Games on the exact same
  // point fan out 3px apart, so every game shows as its own dot.
  const seen = {};
  const counted = [...points]
    .sort((p, q) => Number(p.mine) - Number(q.mine))
    .map(p => {
      const at = `${p.estimated.toFixed(3)},${p.actual}`;
      seen[at] = (seen[at] ?? 0) + 1;
      return { ...p, at, nth: seen[at] - 1 };
    });
  const placed = counted.map(p => ({
    ...p,
    x: sx(p.estimated) + (p.nth - (seen[p.at] - 1) / 2) * 3,
    y: sy(p.actual)
  }));
  const labelled = placeLabels(
    placed,
    placed
      .filter(p => p.mine)
      .map(p => {
        const text = `v ${name(p.other)}`;
        return { ...p, text, width: text.length * 6.2 };
      }),
    PLOT
  );
  return { points, scale, ticks, sx, sy, placed, labelled };
};
