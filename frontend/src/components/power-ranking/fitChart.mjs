import { signed } from "../../powerRating.js";

// The standings' best-fit chart: where each game's dot and label go.
export const PLOT = { left: 44, right: 292, top: 12, bottom: 260 };

// Labels for chart dots: each takes a spot beside its dot (right, left or
// centred, on its line or one or two lines up or down) inside the plot. Covering
// a grey dot is a small cost; covering another label or a labelled dot is a
// large one, so the cheapest spot keeps the labels readable.
// dots: [{ x, y, mine }]; labels: [{ x, y, width, height?, short? }], where
// `short` is a smaller label for them all to fall back on in a crowd; returns
// each label (or its short form) with the left edge `x0` and middle `cy`.
const R = 7; // a dot's radius plus its ring
const LINE = 12; // one line of label text
const CLASH = 100;
const BESIDE = 12; // from a dot's centre to its label, clear of the ring

// Placed one at a time, so the order matters in a crowded corner: try a few
// and keep the cheapest.
// `fixed`: boxes no label may cover, such as other text on the chart.
export const placeLabels = (dots, labels, plot, fixed = []) => {
  const by = f => [...labels].sort((p, q) => f(p) - f(q));
  const tries = [
    labels,
    by(l => l.y),
    by(l => -l.y),
    by(l => l.x),
    by(l => -l.x)
  ].map(order => placeInOrder(dots, order, plot, fixed));
  const best = tries.reduce((a, b) => (b.total < a.total ? b : a));
  // Too crowded for the full labels: all of them in their short form instead.
  if (best.total >= CLASH && labels.every(l => l.short)) {
    return placeLabels(
      dots,
      labels.map(l => l.short),
      plot,
      fixed
    );
  }
  return labels.map(l => best.placed.get(l));
};

const placeInOrder = (dots, labels, plot, fixed) => {
  const boxes = [...fixed];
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
  const spotFor = label => {
    const centred = Math.max(
      plot.left,
      Math.min(label.x - label.width / 2, plot.right - label.width)
    );
    // Rows R + half a label apart, so a label a row up or down clears its dot.
    const half = (label.height ?? LINE) / 2;
    const spots = [0, -1, 1, -2, 2, -3, 3].flatMap(row =>
      [label.x + BESIDE, label.x - BESIDE - label.width, centred].map(x0 => {
        const cy = label.y + row * (R + half);
        return { x0, x1: x0 + label.width, y0: cy - half, y1: cy + half, cy };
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
    return (room.length ? room : spots).reduce((a, b) =>
      cost(b) < cost(a) ? b : a
    );
  };
  const placed = labels.map(label => {
    const best = spotFor(label);
    total += cost(best);
    boxes.push(best);
    return [label, { ...label, x0: best.x0, cy: best.cy }];
  });
  return { placed: new Map(placed), total };
};

// Each game at the score differential the ratings estimate across and the
// actual one up; `team`'s games stand out, labelled with their difference.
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
  // Where the "Perfect fit" words sit: along the line at 3/4 of the way up,
  // 10px above it (clear of a dot on the line), read at −45°. Three squares
  // cover the slanted words.
  const perfect = scale.lo + (scale.hi - scale.lo) * 0.75;
  const perfectFit = [-22, 0, 22].map(t => {
    const x = sx(perfect) - 10 + t * Math.SQRT1_2;
    const y = sy(perfect) - 10 - t * Math.SQRT1_2;
    return { x0: x - 12, x1: x + 12, y0: y - 12, y1: y + 12 };
  });
  const labelled = placeLabels(
    placed,
    placed
      .filter(p => p.mine)
      .map(p => {
        // Two lines, as in the tour: the opponent, then the difference. In a
        // crowd, just the opponent; the table below still has every difference.
        const text = `v ${name(p.other)}`;
        const difference = signed(p.actual - p.estimated);
        const short = { ...p, text, width: text.length * 6.2 };
        const width = Math.max(text.length, difference.length) * 6.2;
        return { ...short, difference, width, height: 2 * LINE, short };
      }),
    PLOT,
    perfectFit
  );
  return {
    points,
    scale,
    ticks,
    sx,
    sy,
    placed,
    labelled,
    perfect,
    perfectFit
  };
};
