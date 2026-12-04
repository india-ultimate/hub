import { A } from "@solidjs/router";
import { For } from "solid-js";

import { ink, tint } from "../../homeTones";
import { useStore } from "../../store";
import Dot from "../ui/Dot";

const CARDS = [
  [
    "Tournaments",
    "Scores, brackets, Spirit",
    "peacock",
    "M3 4h14v3H3zM5 9h10v7H5z",
    "/tournaments"
  ],
  [
    "Calendar",
    "Every date in one place",
    "indigo",
    "M3 5h14v12H3zM3 9h14M7 3v4M13 3v4",
    "/calendar"
  ],
  [
    "Teams",
    "Rosters and invites",
    "green",
    "M7 8a3 3 0 100-6 3 3 0 000 6zm6 0a3 3 0 100-6 3 3 0 000 6zM1 17a6 6 0 0112 0zm12 0a6 6 0 00-2.4-4.8A6 6 0 0119 17z",
    "/teams"
  ],
  [
    "Series",
    "Season events and rosters",
    "marigold",
    "M5 3h10v4a5 5 0 01-10 0zM10 12v4M6 17h8",
    "/series"
  ],
  [
    "Membership",
    "Pay for your season",
    "saffron",
    "M2 5h16v10H2zM2 8h16",
    "membership"
  ],
  [
    "Accreditation",
    "Add your WFDF certificate",
    "green",
    "M10 2l2.4 4.9 5.4.8-3.9 3.8.9 5.4L10 14.3 5.2 16.9l.9-5.4L2.2 7.7l5.4-.8z",
    "accreditation"
  ],
  [
    "Announcements",
    "From India Ultimate",
    "peacock",
    "M3 8v4h3l6 4V4L6 8zM15 7a4 4 0 010 6",
    "/announcements"
  ],
  [
    "Elections",
    "Vote when polls open",
    "saffron",
    "M3 10h14v7H3zM6 10V3h8v7M8 6.5l1.5 1.5L12.5 5",
    "/elections"
  ],
  [
    "Wrapped",
    "Your year in Ultimate",
    "marigold",
    "M3 8h14v9H3zM2 5h16v3H2zM10 5v12M10 5C8 1.5 5 2.5 6.5 5M10 5c2-3.5 5-2.5 3.5 0",
    "/wrapped"
  ],
  [
    "Help",
    "Ask us anything",
    "indigo",
    "M10 2a8 8 0 100 16 8 8 0 000-16zm0 11v1m0-8a2 2 0 012 2c0 1.5-2 1.5-2 3",
    "/tickets"
  ],
  [
    "Email",
    "Choose your reminders",
    "peacock",
    "M2 4h16v12H2zM2 5l8 6 8-6",
    "/settings/emails"
  ],
  [
    "MCP",
    "Connect your AI agent",
    "indigo",
    "M7 2v4M13 2v4M5 6h10v3a5 5 0 01-10 0zM10 14v4",
    "/dashboard#connected-apps"
  ]
];

const EverythingGrid = props => {
  const [store] = useStore();
  const href = to => {
    const id = store.data.player?.id;
    if (to === "membership") return id ? `/subscription/${id}` : "/login";
    if (to === "accreditation") return id ? `/accreditation/${id}` : "/login";
    return to;
  };
  const cards = () =>
    CARDS.filter(c => c[0] !== "MCP" || props.stats?.mcp_enabled !== false);

  return (
    <section class="mt-10 md:mt-12">
      <h2 class="font-display text-2xl font-extrabold text-gray-900 [text-wrap:balance] md:text-3xl">
        Everything you need to play
        <Dot tone="green" />
      </h2>
      <p class="mt-1 text-sm font-semibold text-gray-600">
        Membership, tournaments, votes and help.
      </p>
      <div class="mt-4 grid grid-cols-2 gap-2 md:gap-3 lg:grid-cols-5">
        <For each={cards()}>
          {([title, line, tone, path, to]) => (
            <A
              href={href(to)}
              class={`lift block min-h-[44px] rounded-2xl p-3 md:p-5 ${tint[tone]}`}
            >
              <svg
                class={`h-5 w-5 md:h-7 md:w-7 ${ink[tone]}`}
                viewBox="0 0 20 20"
                fill="none"
                stroke="currentColor"
                stroke-width="1.7"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d={path} />
              </svg>
              <div class="mt-2 font-display font-extrabold text-gray-900 md:mt-4 md:text-lg">
                {title}
              </div>
              <div class={`text-xs font-bold md:text-sm ${ink[tone]}`}>
                {line}
              </div>
            </A>
          )}
        </For>
      </div>
    </section>
  );
};

export default EverythingGrid;
