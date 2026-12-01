import { A } from "@solidjs/router";

import HeroShell from "./HeroShell";

const Hero = () => (
  <HeroShell handsClass="max-w-[280px]">
    <h1 class="mt-2 font-display text-[2.35rem] font-extrabold leading-none text-gray-900 dark:text-white md:mt-4 md:text-[3.4rem] md:leading-[.98]">
      Your home for <br class="hidden md:block" />
      <span class="bg-gradient-to-r from-field-saffron-500 via-field-peacock-500 to-field-green-500 bg-clip-text text-transparent">
        Ultimate in India.
      </span>
    </h1>
    <p class="mt-2 text-sm font-semibold md:mt-4 md:text-lg">
      Tournaments, teams, scores and stats.
    </p>
    <div class="mt-4 grid grid-cols-2 gap-2 md:mt-6 md:flex md:gap-3">
      <A
        href="/dashboard"
        class="lift rounded-xl bg-field-indigo-500 px-6 py-3.5 text-center text-sm font-bold text-white"
      >
        Register
      </A>
      <A
        href="/teams"
        class="lift rounded-xl bg-field-marigold-500 px-6 py-3.5 text-center text-sm font-bold text-field-indigo-500"
      >
        Find a team
      </A>
    </div>
  </HeroShell>
);

export default Hero;
