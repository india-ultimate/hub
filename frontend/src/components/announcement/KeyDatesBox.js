import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowRight, calendarDays, link } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import Card from "../ui/Card";
import { dayLine, indiaToday, nextIndex, relativeDay } from "./keyDates.js";

const MONTHS_SHORT = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(
  " "
);
const MONTHS = MONTHS_SHORT.map(month => month.toUpperCase());

export default function KeyDatesBox(props) {
  const today = () => props.today ?? indiaToday();
  const next = () => nextIndex(props.rows, today());
  const target = () =>
    props.rows[next() === -1 ? props.rows.length - 1 : next()];
  const calendarUrl = () =>
    `/calendar?month=${target().date.slice(0, 7)}&day=${target().date}`;

  return (
    <Card
      as="section"
      aria-labelledby="key-dates-heading"
      class="mb-6 overflow-hidden !p-0"
    >
      <header class="flex items-center gap-2 border-b border-gray-200 px-3.5 py-1">
        <Icon path={calendarDays} class="h-5 w-5 text-field-indigo-500" />
        <h2
          id="key-dates-heading"
          class="font-display text-[17px] font-extrabold text-gray-900"
        >
          Key dates
        </h2>
        <A
          href={calendarUrl()}
          class="ml-auto flex min-h-11 items-center gap-1 text-sm font-bold text-field-indigo-500 hover:underline"
        >
          On calendar
          <Icon path={arrowRight} class="h-4 w-4" />
        </A>
      </header>
      <ol class="py-1.5">
        <For each={props.rows}>
          {(row, i) => {
            const past = () => row.date < today();
            const isNext = () => i() === next();
            return (
              <li
                class={clsx(
                  "relative flex items-center gap-3 px-3.5 py-2",
                  isNext() && "bg-field-indigo-50"
                )}
              >
                <Show when={isNext()}>
                  <span
                    aria-hidden="true"
                    class="absolute bottom-1.5 left-0 top-1.5 w-1 rounded-r bg-field-indigo-500"
                  />
                </Show>
                <div
                  aria-hidden="true"
                  class={clsx(
                    "w-[46px] flex-none overflow-hidden rounded-[10px] border bg-white text-center",
                    past() ? "border-gray-100" : "border-gray-200"
                  )}
                >
                  <span
                    class={clsx(
                      "block py-px text-[11px] font-extrabold tracking-wider text-white",
                      past() ? "bg-gray-500" : "bg-field-indigo-500"
                    )}
                  >
                    {MONTHS[Number(row.date.slice(5, 7)) - 1]}
                  </span>
                  <b
                    class={clsx(
                      "block pt-0.5 font-display text-[19px] leading-tight",
                      past() && "text-gray-500"
                    )}
                  >
                    {Number(row.date.slice(8))}
                  </b>
                </div>
                <div
                  class={clsx(
                    "min-w-0 flex-1 text-[15px] leading-snug [overflow-wrap:anywhere]",
                    past()
                      ? "font-medium text-gray-500"
                      : "font-semibold text-gray-900"
                  )}
                >
                  <Show when={isNext()}>
                    <span class="sr-only">Next up: </span>
                  </Show>
                  {row.label}
                  <span class="sr-only">
                    , {Number(row.date.slice(8))}{" "}
                    {MONTHS_SHORT[Number(row.date.slice(5, 7)) - 1]}{" "}
                    {row.date.slice(0, 4)}
                  </span>
                  <small class="block text-[13px] font-medium text-gray-600">
                    {dayLine(row.date, today())}
                  </small>
                  <Show when={row.from_form}>
                    <span class="mt-0.5 inline-flex items-center gap-1 rounded-full bg-field-marigold-50 px-2 text-xs font-bold text-field-marigold-700">
                      <Icon path={link} class="h-3 w-3" />
                      Form
                    </span>
                  </Show>
                </div>
                <span
                  class={clsx(
                    "whitespace-nowrap text-[13px] font-bold",
                    isNext() ? "text-field-indigo-500" : "text-gray-500"
                  )}
                >
                  {relativeDay(row.date, today())}
                </span>
              </li>
            );
          }}
        </For>
      </ol>
    </Card>
  );
}
