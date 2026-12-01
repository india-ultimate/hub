import { createQuery } from "@tanstack/solid-query";
import { createContext, createMemo, useContext } from "solid-js";

import {
  fetchMatchesBySlug,
  fetchPoolsBySlug,
  fetchSwissRoundsBySlug
} from "./queries";
import { useQueryData } from "./queryData";
import { groupsOf, origin } from "./seedSource";

const SeedContext = createContext();

// One set of queries and one index per page, on the same keys and fetchers the
// standings and schedule pages use, so it reads the warm cache.
export const SeedProvider = props => {
  const read = (key, fetcher) => {
    const query = createQuery(
      () => [key, props.slug],
      () => fetcher(props.slug)
    );
    return useQueryData(query, () => [key, props.slug]);
  };
  const matches = read("matches", fetchMatchesBySlug);
  const pools = read("pools", fetchPoolsBySlug);
  const swiss = read("swiss-rounds", fetchSwissRoundsBySlug);
  const index = createMemo(() =>
    [matches(), pools(), swiss()].every(Array.isArray)
      ? {
          groups: groupsOf(pools(), swiss()),
          matches: matches(),
          labels: new Map()
        }
      : null
  );
  const labelOf = (match, teamNo, long) => {
    const ix = index();
    if (!ix) return null;
    const key = `${match.id}:${teamNo}:${long}`;
    if (!ix.labels.has(key))
      ix.labels.set(key, origin(match, teamNo, ix.groups, ix.matches, long));
    return ix.labels.get(key);
  };
  return (
    <SeedContext.Provider value={labelOf}>
      {props.children}
    </SeedContext.Provider>
  );
};

export const useOrigin = () => useContext(SeedContext) ?? (() => null);
