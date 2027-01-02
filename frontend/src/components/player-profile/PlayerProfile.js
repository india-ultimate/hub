import { useLocation, useNavigate, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { arrowLeft, home } from "solid-heroicons/solid";
import { createMemo, createSignal, For, Show } from "solid-js";

import { profileQueryKey } from "../../playerLinks";
import { fetchPlayerProfile } from "../../queries";
import ErrorAlert from "../alerts/Error";
import Breadcrumbs from "../Breadcrumbs";
import Button from "../ui/Button";
import Dot from "../ui/Dot";
import EmptyState from "../ui/EmptyState";
import NotFound from "../ui/NotFound";
import CareerStrip from "./CareerStrip";
import Hero from "./Hero";
import ProfileSkeleton from "./ProfileSkeleton";
import ShareButton from "./ShareButton";
import TournamentCard from "./TournamentCard";

const FIRST_SHOWN = 4;

const PlayerProfile = () => {
  const params = useParams();
  const location = useLocation();
  const from = () => location.state?.from;

  const query = createQuery(
    () => profileQueryKey(params.slug),
    () => fetchPlayerProfile(params.slug)
  );

  const [showAll, setShowAll] = createSignal(false);
  const pinned = createMemo(() =>
    query.data?.tournaments.find(
      t => from()?.tournamentSlug && t.slug === from().tournamentSlug
    )
  );
  const rest = createMemo(() =>
    (query.data?.tournaments ?? []).filter(t => t !== pinned())
  );
  const visible = () => (showAll() ? rest() : rest().slice(0, FIRST_SHOWN));
  const years = () => {
    const groups = [];
    for (const t of visible()) {
      const year = Number(t.start_date.slice(0, 4));
      const last = groups[groups.length - 1];
      if (last?.year === year) last.items.push(t);
      else groups.push({ year, items: [t] });
    }
    return groups;
  };
  const hidden = () => rest().length - visible().length;

  const navigate = useNavigate();

  return (
    <Show
      when={!query.isError || query.error?.status !== 404}
      fallback={
        <NotFound
          title="We couldn't find that player"
          body="The link may be old or mistyped."
          action={<Button href="/tournaments">Browse tournaments</Button>}
        />
      }
    >
      <Show
        when={query.data}
        fallback={
          <Show when={query.isError} fallback={<ProfileSkeleton />}>
            <div class="mx-auto max-w-xl py-10">
              <ErrorAlert text="We couldn't load this profile. Check your connection and try again." />
              <Button onClick={() => query.refetch()}>Try again</Button>
            </div>
          </Show>
        }
      >
        {profile => (
          <div class="mx-auto max-w-5xl pb-10">
            <Show
              when={from()}
              fallback={
                <Breadcrumbs
                  icon={home}
                  pageList={[
                    { url: "/", name: "Home" },
                    { name: profile().full_name }
                  ]}
                />
              }
            >
              <button
                type="button"
                data-back-pill
                aria-label={`Back to ${from().label}`}
                onClick={() =>
                  history.length > 1 ? history.back() : navigate("/")
                }
                class="mb-4 inline-flex min-h-[44px] max-w-full items-center gap-2 rounded-full bg-field-indigo-50 px-3 py-1.5 text-sm font-bold text-field-indigo-700 transition duration-150 ease-out hover:bg-field-indigo-50 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:scale-[.98]"
              >
                <Icon class="h-4 w-4 flex-none" path={arrowLeft} />
                <span class="truncate">{from().label}</span>
              </button>
            </Show>

            <Hero profile={profile()} />
            <CareerStrip tournaments={profile().tournaments} />

            <Show
              when={profile().tournaments.length}
              fallback={
                <EmptyState
                  title="No tournaments yet"
                  body={`Tournaments ${profile().full_name.split(" ")[0]} plays on the hub will show up here.`}
                />
              }
            >
              <Show when={pinned()}>
                <h2 class="mt-6 text-xs font-bold uppercase tracking-wider text-field-indigo-700">
                  At {pinned().title}
                  <Dot tone="indigo" />
                </h2>
                <div class="mt-2 md:max-w-[calc(50%-0.5rem)]">
                  <TournamentCard tournament={pinned()} pinned />
                </div>
              </Show>

              <h2 class="mt-7 font-display text-xl font-extrabold text-gray-900">
                Tournament history
                <Dot tone="indigo" />
              </h2>
              <For each={years()}>
                {group => (
                  <>
                    <h3 class="mt-4 font-display text-lg font-bold text-gray-900">
                      {group.year}
                    </h3>
                    <div class="stagger mt-2 grid gap-3 md:grid-cols-2 md:gap-4">
                      <For each={group.items}>
                        {t => <TournamentCard tournament={t} />}
                      </For>
                    </div>
                  </>
                )}
              </For>
              <Show when={hidden() > 0}>
                <Button
                  variant="ghost"
                  onClick={() => setShowAll(true)}
                  class="mt-5 w-full border-dashed !text-field-indigo-700"
                >
                  Show {hidden()} earlier{" "}
                  {hidden() === 1 ? "tournament" : "tournaments"}
                </Button>
              </Show>
            </Show>

            <ShareButton name={profile().full_name} label="Share profile" />
          </div>
        )}
      </Show>
    </Show>
  );
};

export default PlayerProfile;
