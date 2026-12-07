import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import {
  arrowDownTray,
  arrowTopRightOnSquare,
  calendarDays,
  clipboardDocument,
  mapPin,
  plus,
  trophy,
  xMark
} from "solid-heroicons/outline";
import { createSignal, For, onMount, Show } from "solid-js";

import { ink, matchState, tint } from "../../homeTones";
import TeamLogo from "../ui/TeamLogo";
import {
  asMatch,
  followedTeamIdsFromStorage,
  googleEventLink,
  itemDays,
  itemIcs,
  kindOf,
  mapLink,
  matchScore,
  openLabel,
  reasonsFor,
  whenText
} from "./calendarModel";

const btn =
  "lift inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl border border-gray-300 bg-white px-4 text-sm font-bold text-gray-900 hover:bg-gray-50";
const primary =
  "lift inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl border border-field-indigo-500 bg-field-indigo-500 px-4 text-sm font-bold text-white hover:bg-field-indigo-700";

const Side = props => (
  <div class="flex min-w-0 flex-1 flex-col items-center gap-1.5 text-center">
    <TeamLogo
      team={{ ...props.team, image: props.team.logo }}
      class="!h-11 !w-11 !text-[15px]"
    />
    <b class="text-sm text-gray-900 [overflow-wrap:anywhere]">
      {props.team.name}
    </b>
  </div>
);

const Versus = props => {
  const state = () => matchState(asMatch(props.item));
  const score = () => matchScore(props.item);
  return (
    <div class="mb-4 flex items-center gap-2 rounded-2xl bg-gray-100 p-4">
      <Side team={props.item.extra.match.team_1} />
      <div class="flex flex-col items-center text-center">
        <Show
          when={score()}
          fallback={<span class="font-bold text-gray-600">vs</span>}
        >
          <span
            class={clsx(
              "font-display text-3xl font-extrabold tabular-nums text-gray-900",
              state() !== "live" && "medal-in"
            )}
          >
            {score()}
          </span>
        </Show>
        <Show when={state() === "live" || state() === "final"}>
          <small
            class={clsx(
              "text-xs font-bold",
              state() === "live" ? "text-red-700" : "text-gray-600"
            )}
          >
            {state() === "live" ? "LIVE" : "FINAL"}
          </small>
        </Show>
      </div>
      <Side team={props.item.extra.match.team_2} />
    </div>
  );
};

const Fact = props => (
  <li class="flex items-start gap-2.5 text-[15px] text-gray-900">
    <Icon
      path={props.icon}
      aria-hidden="true"
      class="mt-0.5 h-5 w-5 flex-none text-gray-600"
    />
    <span class="min-w-0 [overflow-wrap:anywhere]">{props.children}</span>
  </li>
);

const stampNow = () => new Date().toISOString().replace(/[-:]|\.\d{3}/g, "");

const download = item => {
  const text = itemIcs(item, {
    origin: window.location.origin,
    stamp: stampNow()
  });
  const url = URL.createObjectURL(
    new Blob([text], { type: "text/calendar;charset=utf-8" })
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = `${item.uid}.ics`;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

const Panel = props => {
  let dialog;
  let pressedBackdrop = false;
  // eslint-disable-next-line solid/reactivity -- remounted per item
  const item = props.item;
  const kind = kindOf(item.kind);
  const [copied, setCopied] = createSignal("");
  const day = () =>
    itemDays(item).includes(props.day) ? props.day : itemDays(item)[0];
  const reasons = reasonsFor(item, followedTeamIdsFromStorage());
  const copy = async () => {
    const d = day();
    const url = `${window.location.origin}/calendar?month=${d.slice(0, 7)}&day=${d}#${item.uid}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopied("Copied");
    } catch {
      setCopied("Couldn't copy");
    }
    setTimeout(() => setCopied(""), 2000);
  };
  const titleId = `item-${item.uid}`;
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
      aria-labelledby={titleId}
      onMouseDown={e => (pressedBackdrop = e.target === dialog)}
      onClick={e => {
        if (pressedBackdrop && e.target === dialog) dialog.close();
      }}
      class="m-0 mt-auto max-h-[90dvh] w-full max-w-full overflow-y-auto rounded-t-2xl bg-white p-0 text-gray-900 backdrop:bg-gray-700/90 open:animate-sheet-in motion-reduce:animate-none lg:ml-auto lg:mt-0 lg:h-full lg:max-h-none lg:w-[400px] lg:rounded-none lg:rounded-l-2xl lg:open:animate-drawer-in"
    >
      <div class="p-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
        <div
          aria-hidden="true"
          class="mx-auto mb-3 h-[5px] w-10 rounded-full bg-gray-300 lg:hidden"
        />
        <div class="flex items-start justify-between gap-3">
          <span
            class={clsx(
              "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[13px] font-bold",
              tint[kind.tone],
              ink[kind.tone]
            )}
          >
            <Icon path={kind.icon} aria-hidden="true" class="h-4 w-4" />
            {kind.label}
          </span>
          <button
            type="button"
            aria-label="Close"
            onClick={() => dialog.close()}
            class="lift -mr-1 -mt-1 grid h-11 w-11 flex-none place-items-center rounded-xl text-gray-700 hover:bg-gray-100"
          >
            <Icon path={xMark} aria-hidden="true" class="h-6 w-6" />
          </button>
        </div>
        <h2
          id={titleId}
          class="mb-3 mt-1 font-display text-2xl font-bold leading-tight text-gray-900 [overflow-wrap:anywhere]"
        >
          {item.title}
        </h2>
        <Show when={item.kind === "match" && item.extra.match}>
          <Versus item={item} />
        </Show>
        <ul class="mb-4 flex flex-col gap-2.5">
          <Fact icon={calendarDays}>
            {whenText(item)}
            <br />
            <small class="text-gray-600">India time</small>
          </Fact>
          <Show when={item.location}>
            <Fact icon={mapPin}>
              {item.location} ·{" "}
              <a
                href={mapLink(item)}
                target="_blank"
                rel="noopener"
                class="font-semibold text-field-peacock-700 underline"
              >
                Map
              </a>
            </Fact>
          </Show>
          <Show
            when={
              item.kind !== "tournament" &&
              item.kind !== "form_closes" &&
              (item.extra.tournament?.title ?? item.description)
            }
          >
            {parent => (
              <Fact
                icon={item.kind === "announcement_date" ? kind.icon : trophy}
              >
                {parent()}
              </Fact>
            )}
          </Show>
        </ul>
        <Show when={reasons.length}>
          <div class="mb-4 flex flex-wrap gap-1.5">
            <For each={reasons}>
              {why => (
                <span class="rounded-full bg-field-marigold-50 px-2.5 py-1 text-[13px] font-bold text-field-marigold-700">
                  {why}
                </span>
              )}
            </For>
          </div>
        </Show>
        <div class="grid gap-2">
          <A href={item.link} class={primary}>
            <Icon
              path={arrowTopRightOnSquare}
              aria-hidden="true"
              class="h-5 w-5"
            />
            {openLabel(item.kind, item)}
          </A>
          <Show when={item.extra.role}>
            <A href="/tournament-manager" class={btn}>
              Open tournament manager
            </A>
          </Show>
          <div class="grid grid-cols-2 gap-2 [&>*]:gap-1.5 [&>*]:whitespace-nowrap [&>*]:px-2 [&>*]:text-[15px]">
            <a
              href={googleEventLink(item)}
              target="_blank"
              rel="noopener"
              class={btn}
            >
              <Icon path={plus} aria-hidden="true" class="h-5 w-5" />
              Google Calendar
            </a>
            <button type="button" class={btn} onClick={() => download(item)}>
              <Icon path={arrowDownTray} aria-hidden="true" class="h-5 w-5" />
              Download .ics
            </button>
          </div>
          <button type="button" class={btn} onClick={copy}>
            <Icon path={clipboardDocument} aria-hidden="true" class="h-5 w-5" />
            Copy link
            <span role="status" class="text-gray-600">
              {copied()}
            </span>
          </button>
        </div>
      </div>
    </dialog>
  );
};

const ItemPanel = props => (
  <Show when={props.item} keyed>
    {item => <Panel item={item} day={props.day} onClose={props.onClose} />}
  </Show>
);

export default ItemPanel;
