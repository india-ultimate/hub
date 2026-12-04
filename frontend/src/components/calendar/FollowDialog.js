import { createQuery, useQueryClient } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import {
  calendarDays,
  clipboardDocument,
  devicePhoneMobile,
  inbox,
  xMark
} from "solid-heroicons/outline";
import { createSignal, onMount, Show } from "solid-js";

import { fetchCalendarFeed, resetCalendarFeed } from "../../queries";
import ConfirmDialog from "../ConfirmDialog";
import DiscSpinner from "../ui/DiscSpinner";
import LoadError from "../ui/LoadError";
import SuccessMoment from "../ui/SuccessMoment";
import { feedLinks } from "./calendarDates";

const KEY = "calendar:followed";
const FEED = ["calendar-feed"];

const tile =
  "lift flex min-h-[84px] flex-col items-start gap-1.5 rounded-2xl border border-gray-300 bg-white p-3.5 text-left font-bold text-gray-900 hover:border-field-indigo-500";

const hasFollowed = () => {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
};

const markFollowed = () => {
  try {
    localStorage.setItem(KEY, "1");
  } catch {
    // storage blocked: the moment just shows again next time
  }
};

const Tile = props => (
  <>
    <Icon
      path={props.icon}
      aria-hidden="true"
      class="h-5 w-5 text-field-indigo-500"
    />
    {props.label}
    <small class="text-[13px] font-medium text-gray-600">{props.sub}</small>
  </>
);

const Content = props => {
  const links = () => feedLinks(props.url);
  const [caught, setCaught] = createSignal(false);
  const [copied, setCopied] = createSignal("");
  const celebrate = () => {
    if (hasFollowed()) return false;
    markFollowed();
    setCaught(true);
    return true;
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(props.url);
    } catch {
      setCopied("Couldn't copy");
      return;
    }
    setCopied(celebrate() ? "" : "Copied");
  };
  return (
    <>
      <div class="mt-4 grid grid-cols-2 gap-2.5">
        <a
          href={links().google}
          target="_blank"
          rel="noopener"
          class={tile}
          onClick={celebrate}
        >
          <Tile
            icon={calendarDays}
            label="Google Calendar"
            sub="Android and web"
          />
        </a>
        <a href={links().apple} class={tile} onClick={celebrate}>
          <Tile
            icon={devicePhoneMobile}
            label="iPhone or Mac"
            sub="Apple Calendar"
          />
        </a>
        <a
          href={links().outlook}
          target="_blank"
          rel="noopener"
          class={tile}
          onClick={celebrate}
        >
          <Tile icon={inbox} label="Outlook" sub="Web and desktop" />
        </a>
        <button type="button" class={tile} onClick={copy}>
          <Tile
            icon={clipboardDocument}
            label="Copy link"
            sub="For any other app"
          />
        </button>
      </div>
      <div class="mt-3 flex items-center gap-2 rounded-xl border border-gray-300 py-1.5 pl-3 pr-1.5 text-[13.5px] text-gray-600">
        <code class="min-w-0 flex-1 truncate font-mono">{props.url}</code>
        <button
          type="button"
          onClick={copy}
          class="lift min-h-[44px] rounded-lg border border-gray-300 bg-white px-4 text-sm font-bold text-gray-900 hover:bg-gray-50"
        >
          Copy
        </button>
      </div>
      <p role="status" class="mt-2 text-sm text-gray-600 empty:mt-0">
        {copied()}
      </p>
      <Show when={caught()}>
        <div class="mt-2">
          <SuccessMoment celebrate text="You're following your Hub calendar" />
        </div>
      </Show>
    </>
  );
};

const Note = () => (
  <p class="mt-3.5 rounded-xl bg-field-peacock-50 px-3.5 py-3 text-sm text-field-peacock-700">
    Google updates followed calendars about once a day, so on match day check
    Hub for changes.
  </p>
);

const FollowDialog = props => {
  let dialog;
  let pressedBackdrop = false;
  const queryClient = useQueryClient();
  const own = () => props.signedIn && !props.feedUrl;
  const feed = createQuery(() => FEED, fetchCalendarFeed, {
    enabled: own()
  });
  const [request, setRequest] = createSignal(null);
  const [fresh, setFresh] = createSignal(false);
  const [resetError, setResetError] = createSignal("");
  const url = () =>
    props.feedUrl ??
    (props.signedIn
      ? feed.data?.url
      : `${window.location.origin}/api/calendar/feeds/all.ics`);
  const title = () => props.title ?? "Follow in your calendar";
  const confirmReset = () =>
    setRequest({
      title: "Reset your calendar link?",
      message:
        "Your old link stops working. Calendars that follow it stop updating.",
      confirm: "Reset link",
      danger: true,
      run: async () => {
        setResetError("");
        setFresh(false);
        try {
          queryClient.setQueryData(FEED, await resetCalendarFeed());
          setFresh(true);
        } catch {
          setResetError("Couldn't reset the link. Try again.");
        }
      }
    });
  onMount(() => {
    const top = window.scrollY;
    dialog.showModal();
    window.scrollTo({ top, behavior: "instant" });
    dialog.addEventListener("close", () => {
      window.scrollTo({ top, behavior: "instant" });
      props.onClose();
    });
  });
  return (
    <dialog
      ref={dialog}
      aria-labelledby="follow-title"
      onMouseDown={e => (pressedBackdrop = e.target === dialog)}
      onClick={e => {
        if (pressedBackdrop && e.target === dialog) dialog.close();
      }}
      class="m-0 mt-auto max-h-[90dvh] w-full max-w-full overflow-y-auto rounded-t-2xl bg-white p-0 text-gray-900 backdrop:bg-gray-700/90 open:animate-sheet-in motion-reduce:animate-none sm:m-auto sm:w-[520px] sm:rounded-2xl"
    >
      <div class="p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] sm:p-6">
        <div
          aria-hidden="true"
          class="mx-auto mb-3 h-[5px] w-10 rounded-full bg-gray-300 sm:hidden"
        />
        <div class="flex items-start justify-between gap-3">
          <h2
            id="follow-title"
            class="mt-1 font-display text-2xl font-bold leading-tight text-gray-900"
          >
            {title()}
          </h2>
          <button
            type="button"
            aria-label="Close"
            onClick={() => dialog.close()}
            class="lift -mr-1 -mt-1 grid h-11 w-11 flex-none place-items-center rounded-xl text-gray-700 hover:bg-gray-100"
          >
            <Icon path={xMark} aria-hidden="true" class="h-6 w-6" />
          </button>
        </div>
        <p class="mt-2 text-gray-600">
          {props.intro ??
            (props.signedIn || props.feedUrl
              ? "Your matches, deadlines and expiry dates show up in the calendar app on your phone, and update by themselves."
              : "Every tournament, deadline and election on Hub shows up in the calendar app on your phone, and updates by itself.")}
        </p>
        <Show
          when={url()}
          fallback={
            <Show
              when={feed.isError}
              fallback={
                <div class="grid place-items-center py-10">
                  <DiscSpinner standalone size={28} />
                </div>
              }
            >
              <LoadError onRetry={() => feed.refetch()} />
            </Show>
          }
        >
          <Show when={url()} keyed>
            {current => <Content url={current} />}
          </Show>
          <Note />
          <Show when={fresh()}>
            <p
              role="status"
              class="mt-2 text-sm font-semibold text-field-green-700"
            >
              New link ready
            </p>
          </Show>
          <Show when={resetError()}>
            <p role="alert" class="mt-2 text-sm text-red-700">
              {resetError()}
            </p>
          </Show>
          <Show when={own()}>
            <button
              type="button"
              onClick={confirmReset}
              class="lift mt-3 min-h-[44px] text-sm font-semibold text-gray-600 underline"
            >
              Reset link
            </button>
          </Show>
          <Show when={!props.signedIn && !props.feedUrl}>
            <p class="mt-3 text-sm">
              <a
                href={`/login?redirect=${encodeURIComponent(
                  window.location.pathname + window.location.search
                )}`}
                class="font-semibold text-field-peacock-700 underline"
              >
                Sign in to follow your own matches and dates
              </a>
            </p>
          </Show>
        </Show>
      </div>
      <ConfirmDialog request={request} close={() => setRequest(null)} />
    </dialog>
  );
};

export default FollowDialog;
