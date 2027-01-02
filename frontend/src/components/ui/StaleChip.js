import clsx from "clsx";
import { createEffect, createSignal, onCleanup, Show } from "solid-js";

import { staleNotice } from "../../tournamentStats";
import { chip, chipTone } from "../../ui";

// Says when a live page's scores may have stopped updating: useStableQuery
// keeps the last good list through a failed refetch, so it looks current.
const StaleChip = props => {
  const [online, setOnline] = createSignal(navigator.onLine);
  // The query's times when the browser went offline. Back online, it stays
  // "Offline" until newer scores arrive, or a refetch fails.
  const times = () => ({
    data: props.query.dataUpdatedAt,
    error: props.query.errorUpdatedAt
  });
  const [lost, setLost] = createSignal(navigator.onLine ? null : times());
  const [now, setNow] = createSignal(Date.now());
  const sync = () => {
    setOnline(navigator.onLine);
    if (!navigator.onLine && !lost()) setLost(times());
    // Scores still fresh by staleTime don't refetch on reconnect by themselves.
    else if (navigator.onLine && lost() && props.live)
      props.query.refetch({ cancelRefetch: false });
  };
  createEffect(() => {
    if (lost() && props.query.dataUpdatedAt > lost().data) setLost(null);
  });
  const offline = () =>
    !online() || (!!lost() && props.query.errorUpdatedAt <= lost().error);
  // A backgrounded tab's interval is throttled: catch up when it's back.
  const wake = () => setNow(Date.now());
  window.addEventListener("online", sync);
  window.addEventListener("offline", sync);
  document.addEventListener("visibilitychange", wake);
  const tick = setInterval(wake, 30_000);
  onCleanup(() => {
    window.removeEventListener("online", sync);
    window.removeEventListener("offline", sync);
    document.removeEventListener("visibilitychange", wake);
    clearInterval(tick);
  });

  const notice = () =>
    props.live && props.query.dataUpdatedAt
      ? staleNotice({
          online: !offline(),
          failed: props.query.isRefetchError,
          updatedAt: props.query.dataUpdatedAt,
          now: now()
        })
      : null;
  // Once a notice has shown, its clearing is announced too.
  const [shown, setShown] = createSignal(false);
  createEffect(() => notice() && setShown(true));
  const at = () =>
    new Date(props.query.dataUpdatedAt).toLocaleTimeString([], {
      hour: "numeric",
      minute: "2-digit"
    });

  let landing;
  return (
    <>
      {/* Where a focused Retry hands focus when it goes: empty, so a screen
          reader doesn't read the status out twice. */}
      <span ref={landing} data-stale-focus tabindex="-1" class="sr-only" />
      {/* Always mounted, and without the ticking time, so screen readers
          hear it once when it appears rather than every minute. */}
      <span role="status" class="sr-only">
        {notice()
          ? `${notice().reason}. Last updated at ${at()}.`
          : shown() && props.live
            ? "Scores updating again."
            : ""}
      </span>
      <Show when={notice()}>
        {n => (
          <Show
            when={!offline()}
            fallback={
              <span
                aria-hidden="true"
                class={clsx(chip, chipTone.red, props.class)}
              >
                {n().reason} · {n().ago}
              </span>
            }
          >
            <button
              ref={el =>
                onCleanup(
                  () => document.activeElement === el && landing.focus()
                )
              }
              type="button"
              aria-disabled={props.query.isFetching ? "true" : undefined}
              class={clsx(
                chip,
                chipTone.red,
                "min-h-[44px] px-4 hover:bg-red-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2",
                props.class
              )}
              onClick={() => props.query.isFetching || props.query.refetch()}
            >
              <span>
                {n().reason} · {n().ago} ·{" "}
                <span class="underline">
                  {props.query.isFetching ? "Retrying…" : "Retry"}
                </span>
              </span>
            </button>
          </Show>
        )}
      </Show>
    </>
  );
};

export default StaleChip;
