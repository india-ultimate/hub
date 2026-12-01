import { readFileSync } from "node:fs";

const code = readFileSync(
  new URL("../frontend/src/seedSource.js", import.meta.url),
  "utf8",
);
const { destination, groupsOf, origin, routes, source } = await import(
  `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`
);

const { pools, swiss, matches } = JSON.parse(readFileSync(0, "utf8"));
const groups = groupsOf(pools, swiss);
const seeds = [
  ...new Set(
    matches.flatMap((m) => [m.placeholder_seed_1, m.placeholder_seed_2]),
  ),
];
process.stdout.write(
  JSON.stringify({
    source: Object.fromEntries(seeds.map((s) => [s, source(s, groups)])),
    destination: Object.fromEntries(
      seeds.map((s) => [s, destination(s, matches)]),
    ),
    routes: Object.fromEntries(
      groups.map((g) => [`${g.kind} ${g.name}`, routes(g, matches)]),
    ),
    origins: matches.map((m) => ({
      id: m.id,
      one: origin(m, 1, groups, matches),
      two: origin(m, 2, groups, matches, true),
    })),
  }),
);
