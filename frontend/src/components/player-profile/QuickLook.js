import { createQuery, useQueryClient } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { chevronRight, star } from "solid-heroicons/solid";
import { For, Show } from "solid-js";

import { careerTotals, PlayerLink, profileQueryKey } from "../../playerLinks";
import { fetchPlayerProfile } from "../../queries";
import Modal from "../Modal";
import Avatar from "../ui/Avatar";
import LoadError from "../ui/LoadError";

const ROLES = {
  CAP: "Captain",
  SCAP: "Spirit Captain",
  COACH: "Coach",
  ACOACH: "Assistant Coach",
  MNGR: "Manager"
};

const AWARD_STYLES = {
  MVP: "bg-field-marigold-50 text-field-marigold-700",
  MSP: "bg-field-green-50 text-field-green-700"
};

const plural = (n, word) => (n === 1 ? word.slice(0, -1) : word);

const QuickLook = props => {
  const queryClient = useQueryClient();
  const query = createQuery(
    () => profileQueryKey(props.player?.slug),
    () => fetchPlayerProfile(props.player.slug),
    {
      staleTime: 60_000,
      get enabled() {
        return !!props.player?.slug;
      }
    }
  );
  const profile = () => {
    query.dataUpdatedAt;
    return props.player?.slug
      ? queryClient.getQueryData(profileQueryKey(props.player.slug))
      : undefined;
  };
  const tournament = () =>
    profile()?.tournaments.find(t => t.slug === props.from?.tournamentSlug);
  const subtitle = () =>
    [
      tournament()?.team.name ?? profile()?.season_team?.team.name,
      profile()?.jersey_number != null && `#${profile().jersey_number}`,
      ROLES[tournament()?.role]
    ]
      .filter(Boolean)
      .join(" · ");
  const career = () => {
    const c = careerTotals(profile().tournaments);
    return [
      ...(c.tracked
        ? ["goals", "assists", "blocks"].map(k => [c[k], plural(c[k], k)])
        : []),
      [c.mvp, "MVP"],
      [c.msp, "MSP"]
    ].filter(([n]) => n > 0);
  };
  const photo = () =>
    props.player?.profile_pic_url ?? profile()?.profile_pic_url;

  return (
    <Modal
      ref={props.ref}
      title={
        <h3 class="font-display text-lg font-extrabold text-gray-900">
          {props.player?.full_name}
        </h3>
      }
    >
      <div class="flex items-center gap-4">
        <Avatar
          src={photo()}
          name={props.player?.full_name}
          px="64"
          class="h-16 w-16 rounded-full text-xl ring-2 ring-gray-200"
        />
        <div class="min-h-5 text-sm text-gray-600">{subtitle()}</div>
      </div>

      <Show when={props.match}>
        <div class="mt-4 text-xs font-semibold uppercase tracking-wide text-gray-600">
          This match
        </div>
        <div class="mt-1 grid grid-cols-3 gap-2 text-center">
          <For
            each={[
              ["Goals", props.match.goals],
              ["Assists", props.match.assists],
              ["Blocks", props.match.blocks]
            ]}
          >
            {([label, value]) => (
              <div
                data-stat={label.toLowerCase()}
                class="rounded-xl bg-field-indigo-50 py-2"
              >
                <div class="font-display text-xl font-extrabold text-field-indigo-700">
                  {value}
                </div>
                <div class="text-xs font-semibold uppercase text-field-indigo-700">
                  {label}
                </div>
              </div>
            )}
          </For>
        </div>
      </Show>
      <Show when={props.award}>
        <div
          class={`mt-4 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold ${AWARD_STYLES[props.award]}`}
        >
          <Icon path={star} class="h-3.5 w-3.5" />
          {props.award} in this match
        </div>
      </Show>

      <Show when={props.player?.slug}>
        <div class="mt-3 flex min-h-5 items-center text-sm text-gray-600">
          <Show
            when={profile()}
            fallback={
              <Show
                when={query.isLoading}
                fallback={
                  <Show when={query.isError}>
                    <LoadError
                      error={query.error}
                      onRetry={() => query.refetch()}
                    />
                  </Show>
                }
              >
                <div class="h-4 w-48 animate-pulse rounded bg-gray-200 motion-reduce:animate-none" />
              </Show>
            }
          >
            <Show when={career().length}>
              <p>
                Career:{" "}
                <For each={career()}>
                  {([n, label], i) => (
                    <>
                      {i() > 0 && " · "}
                      <b>{n}</b> {label}
                    </>
                  )}
                </For>
              </p>
            </Show>
          </Show>
        </div>
      </Show>

      <Show when={props.player?.slug}>
        <PlayerLink
          slug={props.player.slug}
          from={props.from}
          class="mt-4 flex min-h-[48px] touch-manipulation items-center justify-center gap-2 rounded-xl bg-field-indigo-500 text-sm font-bold text-white transition duration-150 ease-out hover:bg-field-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 active:scale-[.98]"
        >
          View full profile <Icon path={chevronRight} class="h-4 w-4" />
        </PlayerLink>
      </Show>
    </Modal>
  );
};

export default QuickLook;
