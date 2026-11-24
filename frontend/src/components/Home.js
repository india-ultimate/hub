import "./home/home.css";

import { createQuery } from "@tanstack/solid-query";
import { Match, Show, Switch } from "solid-js";

import { fetchHomeStats } from "../queries";
import { Bar, Loading } from "../skeletons/primitives";
import { useStore } from "../store";
import FinishSignup from "./home/FinishSignup";
import Hero from "./home/Hero";
import HeyTiles from "./home/HeyTiles";
import TournamentSection from "./home/TournamentSection";
import WrappedBanner from "./home/WrappedBanner";
import YourSeason from "./home/YourSeason";

const Home = () => {
  const [store, { authPending }] = useStore();
  const stats = createQuery(() => ["home-stats"], fetchHomeStats, {
    refetchOnWindowFocus: false
  });
  const hasPlayers = () => store.data.player || store.data.wards?.length > 0;

  return (
    <div class="font-body lg:-mt-10">
      <Switch>
        <Match when={authPending()}>
          <Loading label="Checking who is signed in" class="py-6 md:py-12">
            <Bar class="h-[440px] w-full !rounded-3xl md:h-[360px]" />
          </Loading>
        </Match>
        <Match when={!store.loggedIn}>
          <Hero />
        </Match>
        <Match when={!hasPlayers()}>
          <FinishSignup />
        </Match>
        <Match when={true}>
          <HeyTiles />
          <Show when={store.data.player}>
            <YourSeason />
          </Show>
        </Match>
      </Switch>
      <WrappedBanner stats={stats.data} />
      <TournamentSection />
    </div>
  );
};

export default Home;
