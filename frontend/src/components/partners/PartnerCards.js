import { Icon } from "solid-heroicons";
import { For, Show } from "solid-js";

import { focusRing, LINKS } from "../../partners";
import Dot from "../ui/Dot";
import InstagramIcon from "./InstagramIcon";
import PartnerLogo from "./PartnerLogo";

const LinkIcon = props => (
  <Show
    when={LINKS[props.kind]?.icon}
    fallback={<InstagramIcon class="h-5 w-5" />}
  >
    {icon => <Icon path={icon()} aria-hidden="true" class="h-5 w-5" />}
  </Show>
);

const PartnerCards = props => (
  <Show when={props.partners?.length}>
    <section
      id="partners"
      tabindex="-1"
      aria-labelledby="partners-title"
      class="scroll-mt-24 focus:outline-none"
    >
      <h2
        id="partners-title"
        class="mt-10 font-display text-2xl font-extrabold text-gray-900 md:text-3xl"
      >
        Partners
        <Dot tone="saffron" />
      </h2>
      <ul class="mt-4 grid gap-3 md:grid-cols-2">
        <For each={props.partners}>
          {partner => (
            <li class="rounded-2xl border border-gray-200 bg-white p-4">
              <div class="flex items-center gap-4">
                <div class="flex h-16 w-28 shrink-0 items-center justify-center rounded-xl border border-gray-100 bg-white p-2 md:w-32">
                  <PartnerLogo
                    partner={partner}
                    class="max-h-12 max-w-full object-contain"
                  />
                </div>
                <div class="min-w-0">
                  <p class="text-xs font-bold uppercase tracking-wider text-gray-600">
                    {partner.role}
                  </p>
                  <p class="font-display text-lg font-extrabold text-gray-900 [overflow-wrap:anywhere]">
                    {partner.name}
                  </p>
                  <Show when={partner.note}>
                    <p class="text-sm text-gray-600">{partner.note}</p>
                  </Show>
                </div>
              </div>
              <div class="mt-3 flex flex-wrap gap-2">
                <For each={partner.links}>
                  {link => (
                    <a
                      href={link.href}
                      target="_blank"
                      rel="sponsored noopener"
                      class={`inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-xl bg-gray-100 px-4 text-sm font-bold text-gray-900 transition-colors duration-150 hover:bg-gray-200 motion-reduce:transition-none ${focusRing}`}
                    >
                      <LinkIcon kind={link.kind} />
                      {LINKS[link.kind]?.label ?? link.kind}
                      <span class="sr-only">
                        {" "}
                        for {partner.name} (opens in a new tab)
                      </span>
                    </a>
                  )}
                </For>
              </div>
            </li>
          )}
        </For>
      </ul>
    </section>
  </Show>
);

export default PartnerCards;
