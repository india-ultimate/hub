import { useNavigate, useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { userGroup } from "solid-heroicons/solid";
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  on,
  Show
} from "solid-js";

import { PlayerLink } from "../../playerLinks";
import {
  fetchTeamProfile,
  fetchUser,
  teamProfileQueryKey
} from "../../queries";
import ErrorAlert from "../alerts/Error";
import Breadcrumbs from "../Breadcrumbs";
import Modal from "../Modal";
import ShareButton from "../player-profile/ShareButton";
import HeadToHead from "../team-profile/HeadToHead";
import Leaders from "../team-profile/Leaders";
import OtherVideos from "../team-profile/OtherVideos";
import RecentForm from "../team-profile/RecentForm";
import SeasonRoster from "../team-profile/SeasonRoster";
import TeamHero from "../team-profile/TeamHero";
import TeamProfileSkeleton from "../team-profile/TeamProfileSkeleton";
import TeamStats from "../team-profile/TeamStats";
import TeamTournamentCard from "../team-profile/TeamTournamentCard";
import Button from "../ui/Button";
import Dot from "../ui/Dot";
import EmptyState from "../ui/EmptyState";
import NotFound from "../ui/NotFound";
import EditTeamNameForm from "./EditTeamNameForm";

const FIRST_SHOWN = 6;

const EditNameModal = props => {
  let modalRef;
  return (
    <>
      <Button variant="ghost" size="sm" onClick={() => modalRef.showModal()}>
        Edit name
      </Button>
      <Modal
        ref={modalRef}
        title={<span class="text-md font-semibold">Edit name</span>}
        close={() => modalRef.close()}
      >
        {props.children}
      </Modal>
    </>
  );
};

const View = () => {
  const params = useParams();

  const query = createQuery(
    () => teamProfileQueryKey(params.slug),
    () => fetchTeamProfile(params.slug)
  );
  const userQuery = createQuery(() => ["me"], fetchUser);

  // A merged team's old slug: show the kept team's own address, without a history entry.
  const navigate = useNavigate();
  createEffect(() => {
    const to = query.data?.redirect_to_slug;
    if (to && to !== params.slug) navigate(`/team/${to}`, { replace: true });
  });

  const [showAll, setShowAll] = createSignal(false);
  createEffect(
    on(
      () => params.slug,
      () => setShowAll(false),
      { defer: true }
    )
  );
  const tournaments = () => query.data?.tournaments ?? [];
  // Each tournament card holds the team's match videos from that tournament.
  const videosBySlug = createMemo(() => {
    const by = new Map();
    for (const m of query.data?.videos ?? [])
      if (m.tournament_slug)
        by.set(m.tournament_slug, [...(by.get(m.tournament_slug) ?? []), m]);
    return by;
  });
  const otherVideos = () =>
    (query.data?.videos ?? []).filter(m => !m.tournament_slug);
  const visible = () =>
    showAll() ? tournaments() : tournaments().slice(0, FIRST_SHOWN);
  const hidden = () => tournaments().length - visible().length;
  const yearOf = t => Number(t.start_date.slice(0, 4));
  const years = createMemo(() => [...new Set(visible().map(yearOf))]);
  const showEarlier = () => {
    setShowAll(true);
    queueMicrotask(() => document.querySelector("[data-first-new] a")?.focus());
  };
  const isAdmin = () =>
    userQuery.isSuccess &&
    userQuery.data?.admin_teams?.some(team => team.id === query.data?.id);
  const hasLeaders = team =>
    Object.values(team.leaders).some(list => list.length);

  return (
    <Show
      when={!query.isError || query.error?.status !== 404}
      fallback={
        <NotFound
          title="We couldn't find that team"
          body="The link may be old or mistyped."
          action={<Button href="/teams">Browse teams</Button>}
        />
      }
    >
      <Show
        when={query.data}
        fallback={
          <Show when={query.isError} fallback={<TeamProfileSkeleton />}>
            <div class="mx-auto max-w-xl py-10">
              <ErrorAlert text="We couldn't load this team. Check your connection and try again." />
              <Button onClick={() => query.refetch()}>Try again</Button>
            </div>
          </Show>
        }
      >
        {team => (
          <div class="mx-auto max-w-5xl pb-10">
            <Breadcrumbs
              icon={userGroup}
              pageList={[
                { url: "/teams", name: "Teams" },
                { name: team().name }
              ]}
            />

            <TeamHero
              team={team()}
              isAdmin={isAdmin()}
              actions={
                <>
                  <EditNameModal>
                    <EditTeamNameForm
                      teamId={team().id}
                      teamName={team().name}
                    />
                  </EditNameModal>
                  <Button
                    variant="ghost"
                    size="sm"
                    href={`/team/${params.slug}/edit`}
                  >
                    Edit details
                  </Button>
                </>
              }
            />
            <TeamStats team={team()} />
            <RecentForm form={team().form} />

            <Show when={team().rosters.length || hasLeaders(team())}>
              <div class="mt-7 grid gap-7 md:grid-cols-2 md:items-start md:gap-6">
                <Show when={team().rosters.length}>
                  <SeasonRoster rosters={team().rosters} team={team()} />
                </Show>
                <Leaders leaders={team().leaders} team={team()} />
              </div>
            </Show>

            <Show
              when={tournaments().length}
              fallback={
                <EmptyState
                  title="No tournaments yet"
                  body={`Tournaments ${team().name} plays on the hub will show up here.`}
                />
              }
            >
              <section aria-labelledby="history-heading">
                <h2
                  id="history-heading"
                  class="mt-7 font-display text-xl font-extrabold text-gray-900"
                >
                  Tournament history
                  <Dot tone="saffron" />
                </h2>
                <For each={years()}>
                  {year => (
                    <>
                      <h3 class="mt-4 font-display text-lg font-bold text-gray-900">
                        {year}
                      </h3>
                      <div class="stagger mt-2 grid gap-3 md:grid-cols-2 md:items-start md:gap-4">
                        <For each={visible().filter(t => yearOf(t) === year)}>
                          {t => (
                            <TeamTournamentCard
                              tournament={t}
                              team={team()}
                              videos={videosBySlug().get(t.slug)}
                              firstNew={t === tournaments()[FIRST_SHOWN]}
                            />
                          )}
                        </For>
                      </div>
                    </>
                  )}
                </For>
                <Show when={hidden() > 0}>
                  <Button
                    variant="ghost"
                    onClick={showEarlier}
                    class="mt-5 w-full border-dashed !text-field-indigo-700"
                  >
                    Show {hidden()} earlier{" "}
                    {hidden() === 1 ? "tournament" : "tournaments"}
                  </Button>
                </Show>
              </section>
            </Show>

            <OtherVideos
              videos={otherVideos()}
              teamId={team().id}
              only={!tournaments().length}
            />

            <HeadToHead rivals={team().rivals} />

            <Show when={team().admins.length}>
              <div class="mt-7 flex flex-wrap items-center gap-x-1 text-sm text-gray-600">
                <span>{team().admins.length === 1 ? "Admin" : "Admins"}:</span>
                <ul role="list" class="flex flex-wrap">
                  <For each={team().admins}>
                    {admin => (
                      <li class="after:mr-1 after:content-[','] last:after:content-none">
                        <PlayerLink
                          slug={admin.slug}
                          from={{ label: team().name }}
                          class="inline-flex min-h-[44px] items-center rounded font-bold text-gray-900 hover:text-field-indigo-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                        >
                          {admin.full_name}
                        </PlayerLink>
                      </li>
                    )}
                  </For>
                </ul>
              </div>
            </Show>

            <ShareButton name={team().name} label="Share team" />
          </div>
        )}
      </Show>
    </Show>
  );
};

export default View;
