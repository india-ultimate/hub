import { A } from "@solidjs/router";
import { createEffect, For, Show } from "solid-js";

import { countVisit, focusRing } from "../../partners";
import PartnerLogo from "./PartnerLogo";

// Phones and sm show 4 logos, lg shows 6.
const shown = i => (i < 4 ? "flex" : i < 6 ? "hidden lg:flex" : "hidden");
const linkClass = `inline-flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-lg px-2 text-sm font-bold text-field-indigo-500 hover:underline ${focusRing}`;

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

  const label = fits =>
    partners().length > fits ? `All ${partners().length} →` : "All →";
  const AllLink = linkProps => (
    <A
      href={`/tournament/${props.tournament.event.slug}#partners`}
      aria-label={`All ${partners().length} partners`}
      class={`${linkClass} ${linkProps.class}`}
    >
      {linkProps.children}
    </A>
  );

  return (
    <Show when={partners().length}>
      <section
        aria-labelledby="partner-row-title"
        class={`border-y border-gray-100 pb-1 sm:flex sm:h-11 sm:items-center sm:gap-2 sm:pb-0 ${props.class ?? "mb-5"}`}
      >
        <div class="flex h-9 items-center justify-between sm:contents">
          <h2
            id="partner-row-title"
            class="shrink-0 text-xs font-bold uppercase tracking-wider text-gray-600"
          >
            Partners
          </h2>
          <AllLink class="-mr-2 sm:hidden">{label(4)}</AllLink>
        </div>
        <ul class="grid grid-cols-4 gap-2 sm:flex sm:min-w-0 sm:flex-1 sm:items-center sm:overflow-hidden lg:gap-4">
          <For each={partners()}>
            {(partner, i) => (
              <li class={shown(i())}>
                <a
                  href={partner.main}
                  target="_blank"
                  rel="sponsored noopener"
                  aria-label={`${partner.name}, ${partner.role} (opens in a new tab)`}
                  title={partner.name}
                  class={`flex h-11 w-full min-w-[44px] items-center justify-center overflow-hidden rounded-lg px-1 transition-colors duration-150 hover:bg-gray-50 motion-reduce:transition-none sm:w-auto sm:max-w-[7rem] sm:px-2 ${focusRing}`}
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
        <AllLink class="hidden sm:inline-flex">
          <span class="lg:hidden">{label(4)}</span>
          <span class="hidden lg:inline">{label(6)}</span>
        </AllLink>
      </section>
    </Show>
  );
};

export default PartnerRow;
