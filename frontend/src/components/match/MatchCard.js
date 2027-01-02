import { A } from "@solidjs/router";
import { createQuery, useQueryClient } from "@tanstack/solid-query";
import { clsx } from "clsx";
import { Icon } from "solid-heroicons";
import {
  arrowRight,
  chevronRight,
  pencil,
  play,
  star
} from "solid-heroicons/solid";
import { createEffect, createSignal, For, Match, Show, Switch } from "solid-js";

import {
  matchCardColorToButtonStyles,
  matchCardColorToRingColorMap
} from "../../colors";
import { matchClock, matchState } from "../../homeTones";
import { useWarmPlayer } from "../../playerLinks";
import { fetchUserAccessByTournamentSlug } from "../../queries";
import { useQueryData } from "../../queryData";
import { useOrigin } from "../../seedContext";
import { needsOrigin } from "../../seedSource";
import { chip, chipTone } from "../../ui";
import { getMatchCardColor, showMatchSeed } from "../../utils";
import QuickLook from "../player-profile/QuickLook";
import MatchScoreForm from "../tournament/MatchScoreForm";
import MatchSpiritScoreForm from "../tournament/MatchSpiritScoreForm";
import SpiritScoreTable from "../tournament/SpiritScoreTable";
import TeamLogo from "../ui/TeamLogo";
import FinalSpiritScores from "./FinalSpiritScores";
import MatchHeader from "./MatchHeader";
import CreateStatsButton from "./stats/CreateStatsButton";
import ViewStatsButton from "./stats/ViewStatsButton";
import SubmitScore from "./SubmitScore";
import SubmitSpiritScore from "./SubmitSpiritScore";

const MatchStatusChip = props => {
  const state = () => matchState(props.match);
  return (
    <Switch>
      <Match when={state() === "final"}>
        <span class={clsx(chip, chipTone.done)}>Final</span>
      </Match>
      <Match when={state() === "live"}>
        <span class={clsx(chip, chipTone.red)}>
          <span class="live-red h-2 w-2 rounded-full bg-red-600" />
          LIVE
        </span>
      </Match>
      <Match when={state() === "awaiting"}>
        <span class={clsx(chip, chipTone.done)}>Awaiting score</span>
      </Match>
      <Match when={state() === "scheduled"}>
        <span class={clsx(chip, chipTone.upcoming)}>Scheduled</span>
      </Match>
    </Switch>
  );
};

const TeamOrigin = props => {
  const origin = useOrigin();
  const text = () => origin(props.match, props.teamNo, true);
  return (
    <Show when={text()} fallback={props.placeholder ? props.fallback : null}>
      <span
        class={
          props.placeholder
            ? undefined
            : "block text-xs font-normal text-gray-600"
        }
        data-testid="team-origin"
      >
        {text()}
      </span>
    </Show>
  );
};

const TeamCell = props => {
  const team = () => props.match[`team_${props.teamNo}`];
  const origin = () => props.slug && needsOrigin(props.match);
  const seedOrTbd = () =>
    props.match?.swiss_round
      ? "TBD"
      : props.match[`placeholder_seed_${props.teamNo}`];
  const left = () => props.side === "left";
  return (
    <div
      class={clsx(
        "flex min-w-0 flex-col items-center gap-1 text-center text-sm sm:gap-2",
        left()
          ? "sm:flex-row-reverse sm:text-right"
          : "sm:flex-row sm:text-left"
      )}
    >
      <Show
        when={team()}
        fallback={
          <span class="w-full font-bold text-gray-900">
            <Show when={origin()} fallback={seedOrTbd()}>
              <TeamOrigin
                match={props.match}
                teamNo={props.teamNo}
                slug={props.slug}
                placeholder
                fallback={seedOrTbd()}
              />
            </Show>
          </span>
        }
      >
        <TeamLogo team={team()} ring={props.ring} />
        <span class="min-w-0 font-semibold text-gray-900 [overflow-wrap:anywhere]">
          <Show when={props.linked} fallback={props.label(props.teamNo)}>
            <A
              class="-my-3.5 inline-block py-3.5 hover:underline focus-visible:underline"
              href={`/tournament/${props.slug}/team/${team().slug}`}
            >
              {props.label(props.teamNo)}
            </A>
          </Show>
          <Show when={origin()}>
            <TeamOrigin
              match={props.match}
              teamNo={props.teamNo}
              slug={props.slug}
            />
          </Show>
        </span>
      </Show>
    </div>
  );
};

const AwardRow = props => {
  const { warm, dwell, cancel } = useWarmPlayer(() => props.player?.slug);
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      class={clsx(
        "flex min-h-[44px] w-full touch-manipulation items-center gap-3 rounded-lg px-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 dark:bg-gray-800 dark:hover:bg-gray-700 dark:active:bg-gray-600",
        props.award === "MVP"
          ? "bg-yellow-50 hover:bg-yellow-100 active:bg-yellow-200"
          : "bg-green-50 hover:bg-green-100 active:bg-green-200"
      )}
      onPointerEnter={dwell}
      onPointerLeave={cancel}
      onTouchStart={warm}
      onFocus={warm}
      onClick={() => props.onOpen(props.player, props.award)}
    >
      <Icon
        path={star}
        class={clsx(
          "h-4 w-4 flex-none",
          props.award === "MVP" ? "text-yellow-600" : "text-green-600"
        )}
      />
      <span class="text-xs uppercase text-gray-600">{props.award}</span>
      <span class="flex-1">
        <span class="block font-semibold text-gray-900 dark:text-white">
          {props.player.full_name}
        </span>
        <span class="block text-sm text-gray-500 dark:text-gray-400">
          {props.team}
        </span>
      </span>
      <Icon path={chevronRight} class="h-5 w-5 flex-none text-gray-400" />
    </button>
  );
};

/**
 * Returns a match block between 2 teams.
 * If a team should appear first, pass `currentTeamNo` = team id in match object (1 or 2).
 * If both team names should link to the team name, pass the `bothTeamsClickable` prop.
 *
 * @param {object} props
 * @param {object} props.match
 * @param {string} props.tournamentSlug
 * @param {number} [props.currentTeamNo]
 * @param {number} [props.opponentTeamNo]
 * @param {boolean} [props.bothTeamsClickable]
 */
const TournamentMatch = props => {
  const queryClient = useQueryClient();

  const [look, setLook] = createSignal({});
  let lookRef;
  const openLook = (player, award) => {
    setLook({ player, award });
    lookRef.showModal();
  };
  const [currTeamNo, setCurrTeamNo] = createSignal(1);
  const [oppTeamNo, setOppTeamNo] = createSignal(2);
  const [startTime, setStartTime] = createSignal("");
  const [endTime, setEndTime] = createSignal("");

  const userAccessQuery = createQuery(
    () => ["user-access", props.tournamentSlug],
    () => fetchUserAccessByTournamentSlug(props.tournamentSlug)
  );

  const access = useQueryData(userAccessQuery, () => [
    "user-access",
    props.tournamentSlug
  ]);

  createEffect(() => {
    setCurrTeamNo(props.currentTeamNo || 1);
    setOppTeamNo(props.opponentTeamNo || 2);
  });

  createEffect(() => {
    if (!props.match.time) {
      setStartTime("");
      setEndTime("");
      return;
    }
    const startTimeObject = new Date(Date.parse(props.match.time));
    const endTimeObject = new Date(
      startTimeObject.getTime() + props.match.duration_mins * 60000
    );

    setStartTime(matchClock(startTimeObject));
    setEndTime(matchClock(endTimeObject));
  });

  const checkIfSuggestedScoresClash = (
    suggested_score_team_1,
    suggested_score_team_2
  ) => {
    if (!suggested_score_team_1 || !suggested_score_team_2) {
      return false;
    }

    return (
      suggested_score_team_1["score_team_1"] !==
        suggested_score_team_2["score_team_1"] ||
      suggested_score_team_1["score_team_2"] !==
        suggested_score_team_2["score_team_2"]
    );
  };

  const isMatchTeamAdmin = () =>
    access()?.admin_team_ids?.length > 0 &&
    (access()?.admin_team_ids.indexOf(props.match["team_1"]?.id) > -1 ||
      access()?.admin_team_ids.indexOf(props.match["team_2"]?.id) > -1);

  const isTeamAdminOf = team_id => {
    return (
      access()?.admin_team_ids?.length > 0 &&
      access()?.admin_team_ids.indexOf(team_id) > -1
    );
  };

  const hasUserNotSubmittedScores = () => {
    return (
      (isTeamAdminOf(props.match["team_1"]?.id) &&
        !props.match["suggested_score_team_1"]) ||
      (isTeamAdminOf(props.match["team_2"]?.id) &&
        !props.match["suggested_score_team_2"])
    );
  };

  const canUserSubmitSpiritScores = () => {
    return (
      (isTeamAdminOf(props.match["team_1"]?.id) &&
        (props.match["suggested_score_team_1"] ||
          props.match.status === "COM")) ||
      (isTeamAdminOf(props.match["team_2"]?.id) &&
        (props.match["suggested_score_team_2"] || props.match.status === "COM"))
    );
  };

  const isStaff = () => {
    return (
      access() &&
      (access().is_staff ||
        access().is_tournament_admin ||
        access().is_tournament_director ||
        access().is_tournament_volunteer)
    );
  };

  const teamLabel = teamNo => {
    const name = props.match[`team_${teamNo}`].name;
    return showMatchSeed(props.match, props.seeded)
      ? `${name} (${props.match[`placeholder_seed_${teamNo}`]})`
      : name;
  };

  const ringClass = () =>
    props.imgRingColor
      ? matchCardColorToRingColorMap[props.imgRingColor]
      : matchCardColorToRingColorMap[getMatchCardColor(props.match)];

  const videos = () =>
    props.match.videos ??
    (props.match.video_url ? [{ watch_url: props.match.video_url }] : []);

  const scoreTone = (mine, theirs) =>
    props.match[`score_team_${mine}`] < props.match[`score_team_${theirs}`]
      ? "text-gray-500"
      : "text-gray-900";

  return (
    <>
      <div class="mb-3">
        <MatchHeader
          match={props.match}
          dontMinimiseMatchName
          matchCardColorOverride={props.matchCardColorOverride}
        />
      </div>
      <div class="mb-3 flex justify-center">
        <MatchStatusChip match={props.match} />
      </div>
      <div class="grid grid-cols-[1fr_auto_1fr] items-start gap-2">
        <TeamCell
          teamNo={currTeamNo()}
          side="left"
          match={props.match}
          label={teamLabel}
          ring={ringClass()}
          slug={props.tournamentSlug}
          linked={props.bothTeamsClickable}
        />
        <Show
          when={props.match.status === "COM"}
          fallback={
            <span class="self-center px-2 text-xs font-bold tracking-wider text-gray-500">
              VS
            </span>
          }
        >
          <p class="self-center whitespace-nowrap px-1 font-display text-2xl font-extrabold tabular-nums">
            <span class={scoreTone(currTeamNo(), oppTeamNo())}>
              {props.match[`score_team_${currTeamNo()}`]}
            </span>
            <span class="text-gray-500">{" - "}</span>
            <span class={scoreTone(oppTeamNo(), currTeamNo())}>
              {props.match[`score_team_${oppTeamNo()}`]}
            </span>
          </p>
        </Show>
        <TeamCell
          teamNo={oppTeamNo()}
          side="right"
          match={props.match}
          label={teamLabel}
          ring={ringClass()}
          slug={props.tournamentSlug}
          linked
        />
      </div>

      <p class="mt-3 text-center text-sm text-gray-600">
        {[
          props.match.field?.name,
          startTime()
            ? `${startTime()} - ${endTime()}`
            : "Time to be announced",
          `${props.match.duration_mins} mins`
        ]
          .filter(Boolean)
          .join(" | ")}
      </p>
      <div class="mt-2 flex flex-wrap items-center justify-center gap-2">
        {/* One video: "Watch". Several: a button per part, "Part 1" and on. */}
        <For each={videos()}>
          {(video, i) => (
            <a
              class="inline-flex min-h-[44px] items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500"
              href={video.watch_url}
              target="_blank"
              rel="noopener noreferrer"
            >
              <span
                class={clsx(
                  "group relative inline-flex items-center justify-center overflow-hidden rounded-full p-0.5 text-xs font-medium",
                  "text-gray-900 focus:outline-none",
                  "transition-all duration-75 ease-in hover:scale-105"
                )}
              >
                <span
                  class={clsx(
                    "relative inline-flex items-center rounded-full px-2 py-1.5 transition-all duration-75 ease-in group-hover:shadow-lg",
                    `bg-${
                      props.buttonColor || getMatchCardColor(props.match)
                    }-100`
                  )}
                >
                  <span
                    class={clsx(
                      "me-2 rounded-full px-2.5 py-0.5 text-white",
                      // A live stream's badge is red, like the LIVE chip on the Watch page.
                      video.status === "live"
                        ? "bg-red-600"
                        : matchCardColorToButtonStyles[
                            props.buttonColor || getMatchCardColor(props.match)
                          ]
                    )}
                  >
                    <Icon path={play} class="w-4" />
                  </span>
                  {videos().length > 1
                    ? `Part ${i() + 1}`
                    : video.status === "live"
                      ? "Watch live"
                      : "Watch"}
                  <Show when={videos().length > 1 && video.status === "live"}>
                    <span class="sr-only"> (live)</span>
                  </Show>
                  <span class="sr-only">
                    , {props.match.team_1?.name ?? "TBD"} vs{" "}
                    {props.match.team_2?.name ?? "TBD"} (opens in a new tab)
                  </span>
                  <Icon path={chevronRight} class="ml-1.5 w-4" />
                </span>
              </span>
            </a>
          )}
        </For>
        {/* Live score buttons */}
        <Show when={props.match.stats}>
          <A
            href={`/tournament/${props.tournamentSlug}/match/${props.match.id}/live`}
            class="inline-flex min-h-[44px] items-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            <ViewStatsButton
              bgColor={`bg-${
                props.buttonColor || getMatchCardColor(props.match)
              }-100`}
              badgeColor={
                props.buttonColor
                  ? matchCardColorToButtonStyles[props.buttonColor]
                  : matchCardColorToButtonStyles[getMatchCardColor(props.match)]
              }
              textColor={props.buttonColor || getMatchCardColor(props.match)}
              match={props.match}
              currTeamNo={currTeamNo()}
              oppTeamNo={oppTeamNo()}
            />
          </A>
        </Show>
        {/* Score buttons */}
        <Show
          when={
            props.match[`spirit_score_team_${currTeamNo()}`] &&
            props.match[`spirit_score_team_${oppTeamNo()}`]
          }
        >
          <FinalSpiritScores
            bgColor={`bg-${
              props.buttonColor || getMatchCardColor(props.match)
            }-100`}
            badgeColor={
              props.buttonColor
                ? matchCardColorToButtonStyles[props.buttonColor]
                : matchCardColorToButtonStyles[getMatchCardColor(props.match)]
            }
            spiritScoreText={
              props.match[`spirit_score_team_${currTeamNo()}`].total +
              " - " +
              props.match[`spirit_score_team_${oppTeamNo()}`].total
            }
          >
            <div class="space-y-2 py-2 pr-2 sm:pl-2 sm:pr-4">
              <h2 class="text-center font-bold text-field-indigo-500">
                Spirit Scores
              </h2>
              <SpiritScoreTable
                team_1={props.match[`team_${currTeamNo()}`]}
                team_2={props.match[`team_${oppTeamNo()}`]}
                spirit_score_team_1={
                  props.match[`spirit_score_team_${currTeamNo()}`]
                }
                spirit_score_team_2={
                  props.match[`spirit_score_team_${oppTeamNo()}`]
                }
              />
              <h2 class="text-center font-bold text-field-indigo-500">
                Spirit Scores - Self
              </h2>
              <SpiritScoreTable
                team_1={props.match[`team_${currTeamNo()}`]}
                team_2={props.match[`team_${oppTeamNo()}`]}
                spirit_score_team_1={
                  props.match[`self_spirit_score_team_${currTeamNo()}`]
                }
                spirit_score_team_2={
                  props.match[`self_spirit_score_team_${oppTeamNo()}`]
                }
              />
              <h2 class="mb-1 text-center font-bold text-field-indigo-500">
                MVPs
              </h2>

              <Switch>
                <Match
                  when={
                    !props.useUCRegistrations &&
                    props.match[`spirit_score_team_${currTeamNo()}`].mvp_v2
                  }
                >
                  <div class="mx-2">
                    <AwardRow
                      award="MVP"
                      player={
                        props.match[`spirit_score_team_${currTeamNo()}`].mvp_v2
                      }
                      team={props.match[`team_${currTeamNo()}`].name}
                      onOpen={openLook}
                    />
                  </div>
                </Match>
                <Match
                  when={
                    props.useUCRegistrations &&
                    props.match[`spirit_score_team_${currTeamNo()}`].mvp
                  }
                >
                  <div class="mx-2 flex items-center space-x-4">
                    <img
                      class="h-10 w-10 rounded-full p-1 ring-2 ring-gray-300 dark:ring-gray-500"
                      src={
                        props.match[`spirit_score_team_${currTeamNo()}`].mvp
                          ?.image_url
                      }
                      alt="Image"
                    />
                    <div class="font-medium dark:text-white">
                      <div>
                        {props.match[`spirit_score_team_${currTeamNo()}`].mvp
                          ?.first_name +
                          " " +
                          props.match[`spirit_score_team_${currTeamNo()}`].mvp
                            ?.last_name}
                      </div>
                      <div class="text-sm text-gray-500 dark:text-gray-400">
                        {props.match[`team_${currTeamNo()}`].name}
                      </div>
                    </div>
                  </div>
                </Match>
              </Switch>

              <Switch>
                <Match
                  when={
                    !props.useUCRegistrations &&
                    props.match[`spirit_score_team_${oppTeamNo()}`].mvp_v2
                  }
                >
                  <div class="mx-2">
                    <AwardRow
                      award="MVP"
                      player={
                        props.match[`spirit_score_team_${oppTeamNo()}`].mvp_v2
                      }
                      team={props.match[`team_${oppTeamNo()}`].name}
                      onOpen={openLook}
                    />
                  </div>
                </Match>
                <Match
                  when={
                    props.useUCRegistrations &&
                    props.match[`spirit_score_team_${oppTeamNo()}`].mvp
                  }
                >
                  <div class="mx-2 flex items-center space-x-4">
                    <img
                      class="h-10 w-10 rounded-full p-1 ring-2 ring-gray-300 dark:ring-gray-500"
                      src={
                        props.match[`spirit_score_team_${oppTeamNo()}`].mvp
                          ?.image_url
                      }
                      alt="Image"
                    />
                    <div class="font-medium dark:text-white">
                      <div>
                        {props.match[`spirit_score_team_${oppTeamNo()}`].mvp
                          ?.first_name +
                          " " +
                          props.match[`spirit_score_team_${oppTeamNo()}`].mvp
                            ?.last_name}
                      </div>
                      <div class="text-sm text-gray-500 dark:text-gray-400">
                        {props.match[`team_${oppTeamNo()}`].name}
                      </div>
                    </div>
                  </div>
                </Match>
              </Switch>

              <h2 class="mb-1 mt-3 text-center font-bold text-field-indigo-500">
                MSPs
              </h2>
              <Switch>
                <Match
                  when={
                    !props.useUCRegistrations &&
                    props.match[`spirit_score_team_${currTeamNo()}`].msp_v2
                  }
                >
                  <div class="mx-2">
                    <AwardRow
                      award="MSP"
                      player={
                        props.match[`spirit_score_team_${currTeamNo()}`].msp_v2
                      }
                      team={props.match[`team_${currTeamNo()}`].name}
                      onOpen={openLook}
                    />
                  </div>
                </Match>
                <Match
                  when={
                    props.useUCRegistrations &&
                    props.match[`spirit_score_team_${currTeamNo()}`].msp
                  }
                >
                  <div class="mx-2 flex items-center space-x-4">
                    <img
                      class="h-10 w-10 rounded-full p-1 ring-2 ring-gray-300 dark:ring-gray-500"
                      src={
                        props.match[`spirit_score_team_${currTeamNo()}`].msp
                          ?.image_url
                      }
                      alt="Image"
                    />
                    <div class="font-medium dark:text-white">
                      <div>
                        {props.match[`spirit_score_team_${currTeamNo()}`].msp
                          ?.first_name +
                          " " +
                          props.match[`spirit_score_team_${currTeamNo()}`].msp
                            ?.last_name}
                      </div>
                      <div class="text-sm text-gray-500 dark:text-gray-400">
                        {props.match[`team_${currTeamNo()}`].name}
                      </div>
                    </div>
                  </div>
                </Match>
              </Switch>
              <Switch>
                <Match
                  when={
                    !props.useUCRegistrations &&
                    props.match[`spirit_score_team_${oppTeamNo()}`].msp_v2
                  }
                >
                  <div class="mx-2">
                    <AwardRow
                      award="MSP"
                      player={
                        props.match[`spirit_score_team_${oppTeamNo()}`].msp_v2
                      }
                      team={props.match[`team_${oppTeamNo()}`].name}
                      onOpen={openLook}
                    />
                  </div>
                </Match>
                <Match
                  when={
                    props.useUCRegistrations &&
                    props.match[`spirit_score_team_${oppTeamNo()}`].msp
                  }
                >
                  <div class="mx-2 flex items-center space-x-4">
                    <img
                      class="h-10 w-10 rounded-full p-1 ring-2 ring-gray-300 dark:ring-gray-500"
                      src={
                        props.match[`spirit_score_team_${oppTeamNo()}`].msp
                          ?.image_url
                      }
                      alt="Image"
                    />
                    <div class="font-medium dark:text-white">
                      <div>
                        {props.match[`spirit_score_team_${oppTeamNo()}`].msp
                          ?.first_name +
                          " " +
                          props.match[`spirit_score_team_${oppTeamNo()}`].msp
                            ?.last_name}
                      </div>
                      <div class="text-sm text-gray-500 dark:text-gray-400">
                        {props.match[`team_${oppTeamNo()}`].name}
                      </div>
                    </div>
                  </div>
                </Match>
              </Switch>

              <Show
                when={
                  props.match[`self_spirit_score_team_${currTeamNo()}`]
                    ?.comments ||
                  props.match[`self_spirit_score_team_${oppTeamNo()}`]?.comments
                }
              >
                <h2 class="text-center font-bold text-field-indigo-500">
                  Comments
                </h2>
                <Show
                  when={
                    props.match[`self_spirit_score_team_${currTeamNo()}`]
                      ?.comments
                  }
                >
                  <div class="mx-2 flex items-center space-x-4">
                    <div class="font-medium dark:text-white">
                      <div>
                        {
                          props.match[`self_spirit_score_team_${currTeamNo()}`]
                            ?.comments
                        }
                      </div>
                      <div class="text-sm text-gray-500 dark:text-gray-400">
                        {props.match[`team_${currTeamNo()}`].name}
                      </div>
                    </div>
                  </div>
                </Show>
                <Show
                  when={
                    props.match[`self_spirit_score_team_${oppTeamNo()}`]
                      ?.comments
                  }
                >
                  <div class="mx-2 flex items-center space-x-4">
                    <div class="font-medium dark:text-white">
                      <div>
                        {
                          props.match[`self_spirit_score_team_${oppTeamNo()}`]
                            ?.comments
                        }
                      </div>
                      <div class="text-sm text-gray-500 dark:text-gray-400">
                        {props.match[`team_${oppTeamNo()}`].name}
                      </div>
                    </div>
                  </div>
                </Show>
              </Show>
            </div>
            <QuickLook
              ref={lookRef}
              player={look().player}
              award={look().award}
              from={{
                label: `${props.match.team_1?.name ?? "TBD"} vs ${props.match.team_2?.name ?? "TBD"}`,
                tournamentSlug: props.tournamentSlug
              }}
            />
          </FinalSpiritScores>
        </Show>
      </div>

      {/*Team Admin Actions*/}

      <Show
        when={
          !props.compact &&
          props.match.status === "SCH" &&
          (isMatchTeamAdmin() || isStaff())
        }
      >
        <div class="inline-flex w-full items-center justify-center">
          <hr class="my-6 h-px w-64 border-0 bg-gray-200 dark:bg-gray-700" />
          <span class="absolute left-1/2 -translate-x-1/2 bg-white px-3 text-sm dark:bg-gray-800">
            Match Scores
          </span>
        </div>
        <div class="flex flex-wrap justify-center">
          <Show
            when={checkIfSuggestedScoresClash(
              props.match["suggested_score_team_1"],
              props.match["suggested_score_team_2"]
            )}
          >
            <p class="mb-3 mr-2 rounded bg-red-100 px-2.5 py-0.5 text-xs font-medium text-red-800 dark:bg-red-900 dark:text-red-300">
              Scores Clashing
            </p>
          </Show>
          <Show when={props.match[`suggested_score_team_${currTeamNo()}`]}>
            <p class="mb-2 w-full text-center text-sm">
              {
                props.match[`suggested_score_team_${currTeamNo()}`][
                  "entered_by"
                ]["full_name"].split(" ")[0]
              }
              {" | "}
              {props.match[`team_${currTeamNo()}`].name}
              {": "}
              {
                props.match[`suggested_score_team_${currTeamNo()}`][
                  `score_team_${currTeamNo()}`
                ]
              }{" "}
              -{" "}
              {
                props.match[`suggested_score_team_${currTeamNo()}`][
                  `score_team_${oppTeamNo()}`
                ]
              }{" "}
            </p>
          </Show>
          <Show when={props.match[`suggested_score_team_${oppTeamNo()}`]}>
            <p class="mb-2 w-full text-center text-sm">
              {
                props.match[`suggested_score_team_${oppTeamNo()}`][
                  "entered_by"
                ]["full_name"].split(" ")[0]
              }
              {" | "}
              {props.match[`team_${oppTeamNo()}`].name}
              {": "}
              {
                props.match[`suggested_score_team_${oppTeamNo()}`][
                  `score_team_${currTeamNo()}`
                ]
              }{" "}
              -{" "}
              {
                props.match[`suggested_score_team_${oppTeamNo()}`][
                  `score_team_${oppTeamNo()}`
                ]
              }{" "}
            </p>
          </Show>
          <Show
            when={
              isStaff() &&
              !isMatchTeamAdmin() &&
              !props.match[`suggested_score_team_${currTeamNo()}`] &&
              !props.match[`suggested_score_team_${oppTeamNo()}`]
            }
          >
            <p class="text-center text-sm">No scores have been submitted yet</p>
          </Show>

          <Show when={isMatchTeamAdmin()}>
            <SubmitScore
              buttonColor={
                props.buttonColor
                  ? matchCardColorToButtonStyles[props.buttonColor]
                  : matchCardColorToButtonStyles[getMatchCardColor(props.match)]
              }
              button={
                hasUserNotSubmittedScores()
                  ? { text: "Submit Score", icon: arrowRight }
                  : { text: "Edit Score", icon: pencil }
              }
              onClose={() => {
                queryClient.invalidateQueries({
                  queryKey: ["matches", props.tournamentSlug]
                });
                queryClient.invalidateQueries({
                  queryKey: ["team-matches", props.tournamentSlug]
                });
              }}
            >
              <div class="rounded-lg bg-white p-4 shadow dark:bg-gray-700">
                <MatchScoreForm
                  match={props.match}
                  currTeamNo={currTeamNo()}
                  oppTeamNo={oppTeamNo()}
                />
              </div>
            </SubmitScore>
          </Show>
        </div>
      </Show>

      <Show
        when={
          !props.compact &&
          (props.match.status === "COM" || props.match.status === "SCH") &&
          isStaff() &&
          (!props.match["spirit_score_team_2"] ||
            !props.match["spirit_score_team_1"])
        }
      >
        <div class="inline-flex w-full items-center justify-center">
          <hr class="my-6 h-px w-64 border-0 bg-gray-200 dark:bg-gray-700" />
          <span class="absolute left-1/2 -translate-x-1/2 bg-white px-3 text-sm dark:bg-gray-800">
            Spirit Scores
          </span>
        </div>
        <Show when={!props.match[`spirit_score_team_${oppTeamNo()}`]}>
          <p class="text-center text-sm">
            {props.match[`team_${currTeamNo()}`].name} pending
          </p>
        </Show>
        <Show when={!props.match[`spirit_score_team_${currTeamNo()}`]}>
          <p class="text-center text-sm">
            {props.match[`team_${oppTeamNo()}`].name} pending
          </p>
        </Show>
      </Show>

      <Show
        when={
          !props.compact &&
          (props.match.status === "COM" || props.match.status === "SCH") &&
          isMatchTeamAdmin() &&
          canUserSubmitSpiritScores()
        }
      >
        <div class="inline-flex w-full items-center justify-center">
          <hr class="my-6 h-px w-64 border-0 bg-gray-200 dark:bg-gray-700" />
          <span class="absolute left-1/2 -translate-x-1/2 bg-white px-3 text-sm dark:bg-gray-800">
            Spirit Scores
          </span>
        </div>
        <div class="mb-3 flex flex-wrap justify-center">
          <SubmitSpiritScore
            buttonColor={
              props.buttonColor
                ? matchCardColorToButtonStyles[props.buttonColor]
                : matchCardColorToButtonStyles[getMatchCardColor(props.match)]
            }
            onClose={() => {
              queryClient.invalidateQueries({
                queryKey: ["matches", props.tournamentSlug]
              });
              queryClient.invalidateQueries({
                queryKey: ["team-matches", props.tournamentSlug]
              });
            }}
          >
            <Show when={isTeamAdminOf(props.match["team_1"]?.id)}>
              <MatchSpiritScoreForm
                match={props.match}
                tournamentSlug={props.tournamentSlug}
                oppTeamNo={2}
                curTeamNo={1}
              />
            </Show>
            <Show when={isTeamAdminOf(props.match["team_2"]?.id)}>
              <MatchSpiritScoreForm
                match={props.match}
                tournamentSlug={props.tournamentSlug}
                oppTeamNo={1}
                curTeamNo={2}
              />
            </Show>
          </SubmitSpiritScore>
        </div>
      </Show>

      <Show
        when={
          !props.compact &&
          (props.match.status === "COM" || props.match.status === "SCH") &&
          isStaff()
        }
      >
        <div class="inline-flex w-full items-center justify-center">
          <hr class="my-6 h-px w-64 border-0 bg-gray-200 dark:bg-gray-700" />
          <span class="absolute left-1/2 -translate-x-1/2 bg-white px-3 text-sm dark:bg-gray-800">
            Stats
          </span>
        </div>
        <div class="flex flex-wrap justify-center">
          <Show
            when={props.match?.stats}
            fallback={
              <CreateStatsButton
                match={props.match}
                tournamentSlug={props.tournamentSlug}
                tournamentType={props.tournamentType}
              />
            }
          >
            <A
              class="rounded-lg bg-field-indigo-500 px-3 py-2 text-white"
              href={`/tournament/${props.tournamentSlug}/match/${props.match?.id}/edit-stats-min`}
            >
              Edit Stats
            </A>
          </Show>
        </div>
      </Show>
    </>
  );
};

export default TournamentMatch;
