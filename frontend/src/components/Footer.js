import { A } from "@solidjs/router";
import { For } from "solid-js";
import { Dynamic } from "solid-js/web";

import { WALink } from "../constants";
import { assetURL } from "../utils";

const columns = [
  [
    "Play",
    [
      ["/tournaments", "Tournaments"],
      ["/teams", "Teams"],
      ["/series", "Series"],
      ["/dashboard", "Membership"]
    ]
  ],
  [
    "Support",
    [
      ["/tickets", "Help"],
      ["/contact-us", "Contact us"],
      [WALink, "WhatsApp us"],
      ["/about", "About"]
    ]
  ],
  [
    "Legal",
    [
      ["/terms-and-conditions", "Terms & Conditions"],
      ["/privacy-policy", "Privacy Policy"],
      ["/legal", "Refund Policy"]
    ]
  ]
];

export default function Footer() {
  return (
    <footer class="mt-8 border-t border-gray-200 px-4 py-8 text-gray-500 dark:border-gray-700 dark:text-gray-400">
      <div class="mx-auto grid max-w-screen-xl grid-cols-2 gap-6 md:grid-cols-[1.5fr_1fr_1fr_1fr] md:gap-8">
        <div class="col-span-2 md:col-span-1">
          <div class="flex items-center gap-2">
            <img src={assetURL("iu-mark.png")} class="h-7 w-7" alt="" />
            <span class="text-lg font-bold text-gray-900 dark:text-white">
              India Ultimate Hub
            </span>
          </div>
          <p class="mt-2 text-sm">Tournaments, teams, scores and stats.</p>
          <a
            href="https://github.com/india-ultimate/hub"
            class="mt-3 inline-flex min-h-[44px] items-center gap-2 text-sm font-bold text-gray-900 hover:underline dark:text-white"
          >
            <svg
              class="h-5 w-5"
              viewBox="0 0 20 20"
              fill="currentColor"
              aria-hidden="true"
            >
              <path d="M10 1.5a8.5 8.5 0 00-2.7 16.6c.4 0 .6-.2.6-.4v-1.5c-2.4.5-2.9-1-2.9-1-.4-1-1-1.3-1-1.3-.8-.5 0-.5 0-.5.9 0 1.3.9 1.3.9.8 1.3 2 1 2.5.7 0-.6.3-1 .6-1.2-1.9-.2-3.9-1-3.9-4.2 0-.9.3-1.7.9-2.3-.1-.2-.4-1.1.1-2.3 0 0 .7-.2 2.3.9a8 8 0 014.2 0c1.6-1.1 2.3-.9 2.3-.9.5 1.2.2 2.1.1 2.3.5.6.9 1.4.9 2.3 0 3.3-2 4-3.9 4.2.3.3.6.8.6 1.6v2.3c0 .2.2.5.6.4A8.5 8.5 0 0010 1.5z" />
            </svg>
            GitHub
          </a>
        </div>
        <For each={columns}>
          {([heading, links]) => (
            <nav aria-label={heading}>
              <h3 class="text-xs font-bold uppercase tracking-wider text-gray-900 dark:text-white">
                {heading}
              </h3>
              <ul class="mt-3 text-sm font-medium">
                <For each={links}>
                  {([href, label]) => (
                    <li>
                      <Dynamic
                        component={href.startsWith("/") ? A : "a"}
                        href={href}
                        class="flex min-h-[44px] items-center hover:underline md:min-h-[32px]"
                      >
                        {label}
                      </Dynamic>
                    </li>
                  )}
                </For>
              </ul>
            </nav>
          )}
        </For>
      </div>
      <div class="mx-auto mt-8 max-w-screen-xl border-t border-gray-200 pt-5 text-sm dark:border-gray-700">
        © {new Date().getFullYear()} UPAI & FDSF(I)
      </div>
    </footer>
  );
}
