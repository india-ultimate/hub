import { A } from "@solidjs/router";
import { createEffect, For, Show } from "solid-js";

import { countVisit, focusRing } from "../../partners";
import PartnerLogo from "./PartnerLogo";

const FITS = [2, 4, 6];
const shown = i =>
  i < FITS[0]
    ? "flex"
    : i < FITS[1]
      ? "hidden sm:flex"
      : i < FITS[2]
        ? "hidden lg:flex"
        : "hidden";
const moreAt = [
  "inline sm:hidden",
  "hidden sm:inline lg:hidden",
  "hidden lg:inline"
];

const PartnerRow = props => {
  const partners = () => props.tournament?.partners ?? [];
  let counted;
  createEffect(() => {
    const id = props.tournament?.id;
    if (id && id !== counted) {
      counted = id;
      countVisit(id);
    }
  });

  return (
    <Show when={partners().length}>
      <section
        aria-labelledby="partner-row-title"
        class={`flex h-11 items-center gap-2 border-y border-gray-100 ${props.class ?? "mb-5"}`}
      >
        <h2
          id="partner-row-title"
          class="shrink-0 text-xs font-bold uppercase tracking-wider text-gray-600"
        >
          Partners
        </h2>
        <ul class="flex min-w-0 flex-1 items-center gap-2 overflow-hidden lg:gap-4">
          <For each={partners()}>
            {(partner, i) => (
              <li class={shown(i())}>
                <a
                  href={partner.main}
                  target="_blank"
                  rel="sponsored noopener"
                  aria-label={`${partner.name}, ${partner.role} (opens in a new tab)`}
                  title={partner.name}
                  class={`flex h-11 min-w-[44px] max-w-[5.5rem] items-center justify-center overflow-hidden rounded-lg px-1 transition-colors duration-150 hover:bg-gray-50 motion-reduce:transition-none sm:max-w-[7rem] sm:px-2 ${focusRing}`}
                >
                  <PartnerLogo
                    partner={partner}
                    class="h-6 w-auto max-w-full object-contain sm:h-7"
                  />
                </a>
              </li>
            )}
          </For>
        </ul>
        <A
          href={`/tournament/${props.tournament.event.slug}#partners`}
          aria-label={`All ${partners().length} partners`}
          class={`inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-lg px-2 text-sm font-bold text-field-indigo-500 hover:underline ${focusRing}`}
        >
          <For each={FITS}>
            {(fits, i) => (
              <span class={moreAt[i()]}>
                {partners().length > fits
                  ? `+${partners().length - fits}`
                  : "All →"}
              </span>
            )}
          </For>
        </A>
      </section>
    </Show>
  );
};

export default PartnerRow;
