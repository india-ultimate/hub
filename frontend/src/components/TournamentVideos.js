import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { play, trophy } from "solid-heroicons/solid";
import { createMemo, For, Show } from "solid-js";

import { liveScore, matchWeekday, shortDate } from "../homeTones";
import {
  fetchMatchesBySlug,
  fetchTournamentBySlug,
  fetchTournamentVideos
} from "../queries";
import { Bar, Loading, PageHeaderSkeleton } from "../skeletons/primitives";
import { chip } from "../ui";
import { getTournamentBreadcrumbName } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import Button from "./ui/Button";
import EmptyState from "./ui/EmptyState";
import FetchNotFound from "./ui/FetchNotFound";
import LoadError from "./ui/LoadError";
import PageTitle from "./ui/PageTitle";
import { groupVideos, stageLabel } from "./videos/groupVideos.mjs";

const DAY_MS = 86_400_000;

const teams = match =>
  `${match.team_1?.name ?? "TBD"} v ${match.team_2?.name ?? "TBD"}`;

const score = match =>
  match.status === "COM" || match.stats ? liveScore(match).join("–") : null;

// Live streams get the full-width picture; the rest sit in rows on a phone.
const VideoCard = props => {
  const live = () => props.video.status === "live";
  return (
    <div class="overflow-hidden rounded-2xl border border-gray-200 bg-white transition duration-150 ease-out hover:shadow-lg">
      <a
        href={props.video.watch_url}
        target="_blank"
        rel="noopener noreferrer"
        class={`${live() ? "block" : "flex sm:block"} focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30`}
      >
        <div
          class={`relative aspect-video bg-gray-100 ${live() ? "" : "w-36 shrink-0 sm:w-auto"}`}
        >
          <Show
            when={props.video.thumbnail_url}
            fallback={
              <Icon
                path={play}
                aria-hidden="true"
                class="absolute inset-0 m-auto h-10 w-10 text-gray-400"
              />
            }
          >
            <img
              src={props.video.thumbnail_url}
              loading="lazy"
              alt=""
              class="h-full w-full object-cover"
            />
          </Show>
          <Show when={live()}>
            <span class={`${chip} absolute left-2 top-2 bg-red-700 text-white`}>
              <span
                aria-hidden="true"
                class="h-1.5 w-1.5 rounded-full bg-white motion-safe:animate-pulse"
              />
              LIVE
            </span>
          </Show>
        </div>
        <div class="min-w-0 p-3 md:p-4">
          <p class="font-display font-bold text-gray-900 [overflow-wrap:anywhere]">
            {props.title}
          </p>
          <Show when={props.line}>
            <p class="mt-0.5 text-sm text-gray-600">{props.line}</p>
          </Show>
          <span class="sr-only"> (opens in a new tab)</span>
        </div>
      </a>
      <Show when={props.parts?.length}>
        <div
          class={`flex flex-wrap gap-2 px-3 pb-3 md:px-4 md:pb-4 ${live() ? "" : "pl-[9.75rem] sm:pl-3"}`}
        >
          <For each={props.parts}>
            {(part, i) => (
              <Button
                as="a"
                variant="ghost"
                size="sm"
                href={part.watch_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <Icon path={play} aria-hidden="true" class="h-4 w-4" />
                Part {i() + 2}
                <span class="sr-only">
                  , {props.title} (opens in a new tab)
                </span>
              </Button>
            )}
          </For>
        </div>
      </Show>
    </div>
  );
};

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
                      <For each={day.stages}>
                        {stage => (
                          <>
                            <h4 class="mb-2 mt-4 text-xs font-bold uppercase tracking-wider text-gray-600">
                              {stage.stage}
                            </h4>
                            <Grid>
                              <For each={stage.items}>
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
