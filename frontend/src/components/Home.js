import "./home/home.css";

import { createQuery } from "@tanstack/solid-query";
import { Match, Show, Switch } from "solid-js";

import { fetchHomeStats } from "../queries";
import { Bar, Loading } from "../skeletons/primitives";
import { useStore } from "../store";
import BuiltByPlayers from "./home/BuiltByPlayers";
import ByTheNumbers from "./home/ByTheNumbers";
import EverythingGrid from "./home/EverythingGrid";
import FindTeamCard from "./home/FindTeamCard";
import FinishSignup from "./home/FinishSignup";
import Hero from "./home/Hero";
import HeyTiles from "./home/HeyTiles";
import Leaders from "./home/Leaders";
import PlayerHero from "./home/PlayerHero";
import TournamentsBlock from "./home/TournamentsBlock";
import WrappedBanner from "./home/WrappedBanner";
import YourSeason from "./home/YourSeason";

const Home = () => {
  const [store, { authPending }] = useStore();
  const stats = createQuery(() => ["home-stats"], fetchHomeStats, {
    refetchOnWindowFocus: false
  });
  const firstName = () =>
    store.data.first_name || store.data.player?.first_name;
  const hasPlayers = () => store.data.player || store.data.wards?.length > 0;

  return (
    <div class="font-body lg:pb-16 lg:pt-6">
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
          <PlayerHero name={firstName()}>
            <FinishSignup />
          </PlayerHero>
        </Match>
        <Match when={true}>
          <PlayerHero name={firstName()}>
            <HeyTiles />
          </PlayerHero>
          <Show when={store.data.player}>
            <YourSeason />
          </Show>
        </Match>
      </Switch>
      <WrappedBanner stats={stats.data} />
      <TournamentsBlock />
      <ByTheNumbers
        stats={stats.data}
        error={stats.isError}
        onRetry={() => stats.refetch()}
      />
      <div class="mt-10 grid grid-cols-1 items-stretch gap-4 md:mt-12 lg:grid-cols-2">
        <Leaders />
        <FindTeamCard />
      </div>
      <EverythingGrid stats={stats.data} />
      <BuiltByPlayers />
    </div>
  );
};

export default Home;
