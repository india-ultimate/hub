import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { trophy } from "solid-heroicons/solid";
import { createMemo, For, Show } from "solid-js";

import { liveScore, matchWeekday, shortDate } from "../homeTones";
import {
  fetchMatchesBySlug,
  fetchTournamentBySlug,
  fetchTournamentVideos
} from "../queries";
import { Bar, Loading, PageHeaderSkeleton } from "../skeletons/primitives";
import { getTournamentBreadcrumbName } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import EmptyState from "./ui/EmptyState";
import FetchNotFound from "./ui/FetchNotFound";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
import { groupVideos, stageLabel } from "./videos/groupVideos.mjs";
import VideoCard from "./videos/VideoCard";

const DAY_MS = 86_400_000;

const teams = match =>
  `${match.team_1?.name ?? "TBD"} v ${match.team_2?.name ?? "TBD"}`;

const score = match =>
  match.status === "COM" || match.stats ? liveScore(match).join("–") : null;

const MatchVideoCard = props => (
  <VideoCard
    video={props.videos[0]}
    parts={props.videos.slice(1)}
    title={props.match ? teams(props.match) : props.videos[0].title || "Video"}
    line={
      props.match &&
      [stageLabel(props.match), props.match.field?.name, score(props.match)]
        .filter(Boolean)
        .join(" · ")
    }
  />
);

const Grid = props => (
  <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{props.children}</div>
);

const Heading = props => (
  <h2 class="mb-3 font-display text-2xl font-extrabold text-gray-900">
    {props.children}
  </h2>
);

const TournamentVideos = () => {
  const params = useParams();
  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug)
  );
  // While play is on, new streams and scores turn up every minute.
  const playing = () => tournamentQuery.data?.status === "LIV";
  const videosQuery = createQuery({
    queryKey: () => ["videos", params.slug],
    queryFn: () => fetchTournamentVideos(params.slug),
    refetchInterval: data => (data?.live?.length || playing() ? 60_000 : false),
    refetchIntervalInBackground: false
  });
  const matchesQuery = createQuery({
    queryKey: () => ["matches", params.slug],
    queryFn: () => fetchMatchesBySlug(params.slug),
    get refetchInterval() {
      return playing() ? 60_000 : false;
    },
    refetchIntervalInBackground: false
  });

  const grouped = createMemo(() =>
    groupVideos(
      Array.isArray(matchesQuery.data) ? matchesQuery.data : [],
      videosQuery.data,
      tournamentQuery.data?.status
    )
  );
  const empty = () =>
    !grouped().live.length && !grouped().days.length && !grouped().more.length;

  const dayLabel = day => {
    if (!day) return "Time to be announced";
    const start = tournamentQuery.data?.event?.start_date;
    const n =
      start && Math.round((Date.parse(day) - Date.parse(start)) / DAY_MS);
    const date = `${matchWeekday(day)}, ${shortDate(day)}`;
    return n >= 0 ? `Day ${n + 1} · ${date}` : date;
  };

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={
        <Loading label="Loading videos">
          <PageHeaderSkeleton breadcrumbs title={false} />
          <Bar class="mt-6 h-7 w-1/3" />
          <Bar class="mt-4 aspect-video w-full sm:w-1/2" />
        </Loading>
      }
    >
      <Show
        when={
          !tournamentQuery.data?.message &&
          !(tournamentQuery.isError && !tournamentQuery.data)
        }
        fallback={
          <FetchNotFound
            message={tournamentQuery.data?.message}
            error={!tournamentQuery.data && tournamentQuery.error}
            onRetry={() => tournamentQuery.refetch()}
          />
        }
      >
        <Breadcrumbs
          icon={trophy}
          pageList={[
            { url: "/tournaments", name: "All Tournaments" },
            {
              url: `/tournament/${params.slug}`,
              name: getTournamentBreadcrumbName(
                tournamentQuery.data?.event?.slug || "",
                tournamentQuery.data?.event?.title
              )
            }
          ]}
        />
        <PageTitle eyebrow={tournamentQuery.data?.event?.title} title="Watch" />

        {/* A failed background refetch keeps its data, so the page stays up. */}
        <Show
          when={videosQuery.data && Array.isArray(matchesQuery.data)}
          fallback={
            <Show
              when={
                (videosQuery.isError && !videosQuery.data) ||
                (matchesQuery.isError && !matchesQuery.data)
              }
              fallback={
                <Loading label="Loading videos">
                  <Bar class="aspect-video w-full sm:w-1/2" />
                </Loading>
              }
            >
              <LoadError
                role="alert"
                message="Couldn't load the videos"
                error={
                  videosQuery.data ? matchesQuery.error : videosQuery.error
                }
                onRetry={() =>
                  [videosQuery, matchesQuery].forEach(
                    q => q.isError && q.refetch()
                  )
                }
              />
            </Show>
          }
        >
          <div class="space-y-10">
            <Show when={empty()}>
              <EmptyState
                title="No videos yet"
                body="Match videos show up here once they are on YouTube."
              />
            </Show>

            <Show when={grouped().live.length}>
              <section>
                <Heading>Live now</Heading>
                <Grid>
                  <For each={grouped().live}>
                    {item => (
                      <MatchVideoCard
                        match={item.match}
                        videos={[item.video]}
                      />
                    )}
                  </For>
                </Grid>
              </section>
            </Show>

            <Show when={grouped().days.length}>
              <section>
                <Heading>Matches</Heading>
                <For each={grouped().days}>
                  {day => (
                    <>
                      <h3 class="mb-2 mt-6 font-display text-lg font-bold text-gray-900">
                        {dayLabel(day.day)}
                      </h3>
                      {/* One grid a day: each card names its stage, so short stages share rows. */}
                      <Grid>
                        <For each={day.items}>
                          {item => (
                            <MatchVideoCard
                              match={item.match}
                              videos={item.videos}
                            />
                          )}
                        </For>
                      </Grid>
                    </>
                  )}
                </For>
              </section>
            </Show>

            <Show when={grouped().more.length}>
              <section>
                <Heading>More videos</Heading>
                <Grid>
                  <For each={grouped().more}>
                    {video => <MatchVideoCard videos={[video]} />}
                  </For>
                </Grid>
              </section>
            </Show>
          </div>
        </Show>
      </Show>
    </Show>
  );
};

export default TournamentVideos;
