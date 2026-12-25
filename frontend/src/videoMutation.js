import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { createSignal } from "solid-js";

import { fetchUnmatchedVideos } from "./queries";
import { errorText } from "./utils";

export const field =
  "min-h-11 rounded-lg border border-gray-300 bg-gray-50 p-2 text-sm text-gray-900 dark:border-gray-600 dark:bg-gray-700 dark:text-white";
export const button =
  "min-h-11 rounded-lg bg-blue-700 px-4 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400";

// Every video change refreshes the manager's lists and the public Watch page.
export const useVideoMutation = (props, mutationFn, onDone) => {
  const queryClient = useQueryClient();
  const [error, setError] = createSignal("");
  const mutation = createMutation({
    mutationFn,
    onSuccess: () => {
      setError("");
      onDone?.();
      queryClient.invalidateQueries({
        queryKey: ["matches", props.tournamentId]
      });
      queryClient.invalidateQueries({ queryKey: ["videos", props.slug] });
      queryClient.invalidateQueries({
        queryKey: ["videos-unmatched", props.tournamentId]
      });
    },
    onError: e => setError(errorText(e))
  });
  return [mutation, error];
};

export const label = video => video.title || video.watch_url;

// Shared by the matches' rows and the unmatched list: one request, one cache entry.
export const useUnmatchedVideos = props => {
  const query = createQuery({
    queryKey: () => ["videos-unmatched", props.tournamentId],
    queryFn: () => fetchUnmatchedVideos(props.tournamentId),
    get enabled() {
      return Boolean(props.tournamentId);
    }
  });
  return [query, () => (Array.isArray(query.data) ? query.data : [])];
};
