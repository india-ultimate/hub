import { useQueryClient } from "@tanstack/solid-query";
import { createComputed, createSignal, onCleanup } from "solid-js";
import { createStore, reconcile } from "solid-js/store";

// solid-query reads `query.data` through a resource, so a read inside a
// Suspense boundary suspends again on every refetch and detaches whatever
// the boundary shows, open dialogs included. This reads the cache instead.
export const useQueryData = (query, key) => {
  const queryClient = useQueryClient();
  return () => {
    query.dataUpdatedAt;
    return queryClient.getQueryData(key());
  };
};

const clone = value =>
  typeof structuredClone === "function"
    ? structuredClone(value)
    : JSON.parse(JSON.stringify(value));

// A query whose `data` keeps object identity across refetches, so lists
// keyed by reference keep their rows, and the dialogs open in them. Once
// there is data, a failed refresh is not an error state: the list stays.
export const useStableQuery = (query, key) => {
  const data = useQueryData(query, key);
  const [store, setStore] = createStore({ data: undefined });
  createComputed(() => {
    const next = data();
    setStore(
      "data",
      next === undefined ? undefined : reconcile(clone(next), { key: "id" })
    );
  });
  const loaded = () => store.data !== undefined;
  // For a tick after the key changes (another team's or tournament's page),
  // the query's own flags still describe the old key: ask the new key's entry.
  // Callers read data once it says "success", so only data makes it one.
  const queryClient = useQueryClient();
  const failed = () => {
    // getQueryState isn't reactive: re-read when the status moves, and on a new
    // error time in case a refetch's loading and error updates land together.
    query.status;
    query.errorUpdatedAt;
    return queryClient.getQueryState(key())?.status === "error";
  };
  const status = () => (loaded() ? "success" : failed() ? "error" : "loading");
  const own = {
    data: () => store.data,
    isSuccess: loaded,
    isLoading: () => status() === "loading",
    isError: () => status() === "error",
    status
  };
  return new Proxy(query, {
    get: (target, prop) => (prop in own ? own[prop]() : target[prop])
  });
};

// The cached tournament's status, right from the first read: a page's
// queries pick their freshness (createLiveOptions) before they mount.
export const useTournamentStatus = slug => {
  const queryClient = useQueryClient();
  const read = () => queryClient.getQueryData(["tournaments", slug()])?.status;
  const [status, setStatus] = createSignal(read());
  onCleanup(queryClient.getQueryCache().subscribe(() => setStatus(read())));
  return status;
};
