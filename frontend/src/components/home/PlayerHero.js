import Greeting from "./Greeting";
import HeroShell from "./HeroShell";

const KEY = "home-hero-played";

const alreadyPlayed = () => {
  try {
    const seen = sessionStorage.getItem(KEY);
    sessionStorage.setItem(KEY, "1");
    return !!seen;
  } catch {
    return false;
  }
};

const PlayerHero = props => {
  const plays = alreadyPlayed() ? 0 : undefined;
  return (
    <HeroShell handsClass="max-w-[150px]" plays={plays}>
      <Greeting hero name={props.name} class="mt-2 md:mt-4" />
      {props.children}
    </HeroShell>
  );
};

export default PlayerHero;
