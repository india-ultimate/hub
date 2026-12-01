import { readFileSync } from "node:fs";

const code = readFileSync(
  new URL("../frontend/src/bracketModel.js", import.meta.url),
  "utf8",
);
const model = await import(
  `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`
);

const { matches } = JSON.parse(readFileSync(0, "utf8"));
const rounds = model.roundsOf(matches);
const { start, end } = model.spanOf(matches);
const size = end - start + 1;
process.stdout.write(
  JSON.stringify({
    rounds: rounds.map((r) =>
      r.matches.map((m) => [m.placeholder_seed_1, m.placeholder_seed_2]),
    ),
    labels: rounds.map((_, i) => model.roundLabel(rounds, i, start)),
    clean: model.isClean(matches),
    losers: rounds.map((r, i) =>
      r.matches.map((m) => model.loserRange(m, i, start, size)),
    ),
    places: model.places(matches).map(({ place, final }) => ({ place, final })),
    rows: model
      .placeRows(matches)
      .map((r) => ({ places: r.places, final: r.final })),
    first: model.defaultRound(rounds, () => false),
  }),
);
