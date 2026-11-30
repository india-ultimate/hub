import { Show } from "solid-js";

import { ink } from "../../homeTones";
import Dot from "./Dot";

const reduced = () =>
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const FILL = {
  peacock: "#0B9BD7",
  green: "#0A8A4E",
  saffron: "#F7941D",
  marigold: "#FFC20E",
  indigo: "#21388E"
};

const Disc = props => (
  <svg
    class="page-disc absolute bottom-[.136em] left-[.08em] h-[.24em] w-[.24em] overflow-visible"
    viewBox="0 0 10 10"
    aria-hidden="true"
  >
    <ellipse cx="5" cy="5" rx="5" ry="5" fill={FILL[props.tone]} />
    <ellipse cx="5" cy="5" rx="3" ry="3" fill="none" stroke="#FFC20E" />
  </svg>
);

const PageTitle = props => {
  const tone = () => props.tone ?? "saffron";
  return (
    <header
      class={`mb-6 flex flex-col gap-4 ${props.center ? "items-center text-center" : "md:flex-row md:items-end md:justify-between"}`}
    >
      <div class="min-w-0">
        <Show when={props.eyebrow}>
          <p
            class={`mb-1 text-xs font-bold uppercase tracking-wider ${ink[tone()]}`}
          >
            {props.eyebrow}
          </p>
        </Show>
        <h1 class="font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
          {props.title}
          <span class="relative inline-block leading-none">
            <Dot tone={tone()} />
            <Show when={!props.quiet && !reduced()}>
              <Disc tone={tone()} />
            </Show>
          </span>
        </h1>
        <Show when={props.sub}>
          <p class="mt-1 text-gray-600 [text-wrap:balance]">{props.sub}</p>
        </Show>
      </div>
      <Show when={props.actions}>
        <div class="flex shrink-0 flex-wrap items-center gap-2">
          {props.actions}
        </div>
      </Show>
    </header>
  );
};

export default PageTitle;
