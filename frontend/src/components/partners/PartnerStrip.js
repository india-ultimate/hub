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
              {/* Logos only: each card below spells out the role and note. */}
              <a
                href={partner.main}
                target="_blank"
                rel="sponsored noopener"
                aria-label={`${partner.name}, ${partner.role} (opens in a new tab)`}
                title={`${partner.name} · ${partner.role}`}
                class={`flex h-16 items-center justify-center rounded-xl px-2 transition-colors duration-150 hover:bg-gray-50 motion-reduce:transition-none ${focusRing}`}
              >
                <PartnerLogo
                  partner={partner}
                  class="max-h-10 max-w-full object-contain"
                />
              </a>
            </li>
          )}
        </For>
      </ul>
    </section>
  </Show>
);

export default PartnerStrip;
