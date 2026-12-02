import { For, Show } from "solid-js";

import { focusRing } from "../../partners";
import PartnerLogo from "./PartnerLogo";

const PartnerStrip = props => (
  <Show when={props.partners?.length}>
    <section
      aria-labelledby="partner-strip-title"
      class="mb-6 rounded-2xl border border-gray-200 bg-white px-2 pb-2"
    >
      <div class="flex items-center justify-between px-2">
        <h2
          id="partner-strip-title"
          class="text-xs font-bold uppercase tracking-wider text-gray-600"
        >
          Partners
        </h2>
        <a
          href="#partners"
          onClick={e => {
            const cards = document.getElementById("partners");
            if (!cards) return;
            e.preventDefault();
            cards.scrollIntoView({ block: "start" });
            cards.focus({ preventScroll: true });
          }}
          class={`inline-flex min-h-[44px] items-center rounded-lg px-1 text-sm font-bold text-field-indigo-500 hover:underline ${focusRing}`}
        >
          All partners ↓
        </a>
      </div>
      <ul class="grid grid-cols-4 gap-1 sm:grid-cols-6 lg:grid-cols-8">
        <For each={props.partners}>
          {partner => (
            <li>
              <a
                href={partner.main}
                target="_blank"
                rel="sponsored noopener"
                class={`flex h-20 flex-col items-center justify-center gap-1.5 rounded-xl px-1 transition-colors duration-150 hover:bg-gray-50 motion-reduce:transition-none ${focusRing}`}
              >
                <span class="max-w-full truncate text-[11px] font-bold uppercase tracking-wide text-gray-600">
                  {partner.short_role}
                </span>
                <span class="flex h-9 w-full items-center justify-center">
                  <PartnerLogo
                    partner={partner}
                    class="max-h-9 max-w-full object-contain"
                  />
                </span>
                <span class="sr-only">(opens in a new tab)</span>
              </a>
            </li>
          )}
        </For>
      </ul>
    </section>
  </Show>
);

export default PartnerStrip;
