// Labels for chart dots: each takes the first spot beside its dot (right, then
// left, then a line up or down) that stays inside the plot and covers no dot
// and no label placed before it; failing that, the spot covering the fewest.
// dots: [{ x, y }]; labels: [{ x, y, width }]; returns each label with the
// left edge `x0` and middle `cy` of its text.
const R = 6; // a dot's radius plus its ring
const HALF = 6; // half a label's height

export const placeLabels = (dots, labels, plot) => {
  const boxes = [];
  const overlaps = (a, b) =>
    a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
  return labels.map(label => {
    const spots = [0, -12, 12, -24, 24].flatMap(dy =>
      [1, -1].map(side => {
        const x0 = side > 0 ? label.x + 9 : label.x - 9 - label.width;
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
    const hits = s =>
      dots.filter(d =>
        overlaps(s, { x0: d.x - R, x1: d.x + R, y0: d.y - R, y1: d.y + R })
      ).length + boxes.filter(b => overlaps(s, b)).length;
    let best = inside.find(s => hits(s) === 0);
    if (!best && inside.length)
      best = inside.reduce((a, b) => (hits(b) < hits(a) ? b : a));
    if (!best) {
      // Wider than the room on either side: keep it inside the plot.
      const x0 = Math.max(
        plot.left,
        Math.min(label.x - label.width / 2, plot.right - label.width)
      );
      best = {
        x0,
        x1: x0 + label.width,
        y0: label.y + 12 - HALF,
        y1: label.y + 12 + HALF,
        cy: label.y + 12
      };
    }
    boxes.push(best);
    return { ...label, x0: best.x0, cy: best.cy };
  });
};
