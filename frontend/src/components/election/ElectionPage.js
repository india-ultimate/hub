import { useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { arrowTopRightOnSquare, lockClosed } from "solid-heroicons/outline";
import { createSignal, For, Show } from "solid-js";

import { electionPhase } from "../../elections";
import { dayTime } from "../../homeTones";
import {
  castRankedVote,
  castRankedVoteForWard,
  fetchCandidates,
  fetchElection,
  fetchUser,
  getElectionVoteCount,
  getMyWards,
  getVoterVerification
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { chip, selectClass } from "../../ui";
import Error from "../alerts/Error";
import Avatar from "../ui/Avatar";
import Button from "../ui/Button";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import PageTitle from "../ui/PageTitle";
import SuccessMoment from "../ui/SuccessMoment";
import PhaseChip from "./PhaseChip";

const RankRows = props => (
  <div class="space-y-3">
    <For each={props.candidates}>
      {candidate => (
        <div class="flex flex-wrap items-center gap-3 rounded-xl border border-gray-200 p-3">
          <Avatar
            src={candidate.profile_pic_url}
            name={candidate.user.full_name}
            class="h-10 w-10 rounded-full text-sm"
          />
          <h3 class="min-w-[8rem] flex-1 font-semibold text-gray-900 [overflow-wrap:anywhere]">
            {candidate.user.full_name}
          </h3>
          <select
            aria-label={`Rank for ${candidate.user.full_name}`}
            value={props.choices.indexOf(candidate.id) + 1 || ""}
            onChange={e =>
              props.onChange(candidate.id, parseInt(e.target.value))
            }
            class={`${selectClass} sm:!w-auto`}
          >
            <option value="">Select rank</option>
            {Array.from({ length: props.candidates.length }, (_, i) => (
              <option value={i + 1}>Rank {i + 1}</option>
            ))}
          </select>
        </div>
      )}
    </For>
  </div>
);

const ElectionPage = () => {
  const params = useParams();
  const electionId = params.id;
  const queryClient = useQueryClient();
  const [rankedChoices, setRankedChoices] = createSignal([]);
  const [error, setError] = createSignal("");
  const [status, setStatus] = createSignal("");

  // Guardian voting state
  const [selectedWard, setSelectedWard] = createSignal(null);
  const [wardRankedChoices, setWardRankedChoices] = createSignal([]);
  const [guardianError, setGuardianError] = createSignal("");
  const [guardianStatus, setGuardianStatus] = createSignal("");

  // Current time signal for real-time updates
  const [currentTime, setCurrentTime] = createSignal(new Date());

  // Update current time every minute for real-time countdown
  setInterval(() => {
    setCurrentTime(new Date());
  }, 60000); // Update every minute

  // Fetch user data
  const userQuery = createQuery({
    queryKey: () => ["user"],
    queryFn: fetchUser,
    retry: false,
    refetchOnWindowFocus: false
  });

  // Fetch election details
  const electionQuery = createQuery({
    queryKey: () => ["election", electionId],
    queryFn: () => fetchElection(electionId)
  });

  // Fetch candidates
  const candidatesQuery = createQuery({
    queryKey: () => ["election", electionId, "candidates"],
    queryFn: () => fetchCandidates(electionId)
  });

  // Get voter verification
  const verificationQuery = createQuery({
    queryKey: () => ["election", electionId, "verification"],
    queryFn: () => getVoterVerification(electionId),
    get enabled() {
      if (!userQuery.data || !electionQuery.data) return false;

      const now = currentTime();
      const startDate = new Date(electionQuery.data.start_date);
      const endDate = new Date(electionQuery.data.end_date);

      return now >= startDate && now <= endDate;
    }
  });

  // Get guardian's wards
  const wardsQuery = createQuery({
    queryKey: () => ["election", electionId, "wards"],
    queryFn: () => getMyWards(electionId),
    get enabled() {
      if (!userQuery.data || !electionQuery.data) return false;

      const now = currentTime();
      const startDate = new Date(electionQuery.data.start_date);
      const endDate = new Date(electionQuery.data.end_date);

      return now >= startDate && now <= endDate;
    }
  });

  // Get vote count
  const voteCountQuery = createQuery({
    queryKey: () => ["election", electionId, "vote-count"],
    queryFn: () => getElectionVoteCount(electionId),
    get enabled() {
      if (!electionQuery.data) return false;
      return true;
    }
  });

  // Cast vote mutation
  const castVoteMutation = createMutation({
    mutationFn: () =>
      castRankedVote(electionId, {
        verification_token: verificationQuery.data?.verification_token,
        choices: rankedChoices().map((candidateId, index) => ({
          candidate_id: candidateId,
          rank: index + 1
        }))
      }),
    onSuccess: () => {
      setStatus("Your vote is in.");
      setError("");
      // refetch verification token alone
      queryClient.invalidateQueries({
        queryKey: ["election", electionId, "verification"],
        exact: true
      });
      queryClient.invalidateQueries({
        queryKey: ["election", electionId, "vote-count"],
        exact: true
      });
    },
    onError: error => {
      setError(error.message);
      setStatus("");
    }
  });

  // Cast vote for ward mutation
  const castWardVoteMutation = createMutation({
    mutationFn: () => {
      const ward = selectedWard();
      if (!ward) throw new Error("No ward selected");

      return castRankedVoteForWard(electionId, ward.id, {
        verification_token: ward.verification_token,
        choices: wardRankedChoices().map((candidateId, index) => ({
          candidate_id: candidateId,
          rank: index + 1
        }))
      });
    },
    onSuccess: () => {
      setGuardianStatus("Vote cast for your ward.");
      setGuardianError("");
      setSelectedWard(null);
      setWardRankedChoices([]);
      // refetch wards to update voting status
      queryClient.invalidateQueries({
        queryKey: ["election", electionId, "wards"],
        exact: true
      });
      queryClient.invalidateQueries({
        queryKey: ["election", electionId, "vote-count"],
        exact: true
      });
    },
    onError: error => {
      setGuardianError(error.message);
      setGuardianStatus("");
    }
  });

  const timeInfo = (election, phase) => {
    if (phase === "Completed") return "Voting has ended";
    const ms =
      (phase === "Upcoming"
        ? new Date(election.start_date)
        : new Date(election.end_date)) - currentTime();
    const hours = Math.floor(ms / 3600000);
    const minutes = Math.floor((ms % 3600000) / 60000);
    return `${phase === "Upcoming" ? "Starts" : "Ends"} in ${hours}h ${minutes}m`;
  };

  const handleRankChange = (candidateId, newRank) => {
    const currentChoices = rankedChoices();
    const currentIndex = currentChoices.indexOf(candidateId);

    // Remove the candidate from their current position
    if (currentIndex !== -1) {
      currentChoices.splice(currentIndex, 1);
    }

    // Insert the candidate at their new position
    currentChoices.splice(newRank - 1, 0, candidateId);

    setRankedChoices([...currentChoices]);
  };

  const handleSubmitVote = e => {
    e.preventDefault();
    if (rankedChoices().length !== candidatesQuery.data.length) {
      setError("Please rank all candidates");
      return;
    }
    castVoteMutation.mutate();
  };

  const handleWardRankChange = (candidateId, newRank) => {
    const currentChoices = wardRankedChoices();
    const currentIndex = currentChoices.indexOf(candidateId);

    // Remove the candidate from their current position
    if (currentIndex !== -1) {
      currentChoices.splice(currentIndex, 1);
    }

    // Insert the candidate at their new position
    currentChoices.splice(newRank - 1, 0, candidateId);

    setWardRankedChoices([...currentChoices]);
  };

  const handleSubmitWardVote = e => {
    e.preventDefault();
    if (wardRankedChoices().length !== candidatesQuery.data.length) {
      setGuardianError("Please rank all candidates");
      return;
    }
    castWardVoteMutation.mutate();
  };

  const handleSelectWard = ward => {
    setSelectedWard(ward);
    setWardRankedChoices([]);
    setGuardianError("");
    setGuardianStatus("");
  };

  return (
    <div class="container mx-auto px-4 py-8">
      <Show when={electionQuery.isLoading}>
        <Loading label="Loading election" class="space-y-8">
          <Bar class="h-72 w-full !rounded-2xl" />
          <Bar class="h-48 w-full !rounded-2xl" />
        </Loading>
      </Show>

      <Show when={electionQuery.error}>
        <Error text={electionQuery.error.message} />
      </Show>

      <Show when={electionQuery.data}>
        {election => {
          const phase = () => electionPhase(election(), currentTime());
          return (
            <div class="space-y-8">
              <header>
                <PageTitle
                  title={election().title}
                  tone="indigo"
                  sub={election().description}
                  actions={
                    <div class="md:text-right">
                      <PhaseChip phase={phase()} />
                      <p class="mt-1 text-xs text-gray-600">
                        {timeInfo(election(), phase())}
                      </p>
                    </div>
                  }
                />
                <div class="mt-6 grid gap-4 md:grid-cols-3">
                  <Card>
                    <h2 class="text-sm font-semibold text-gray-600">
                      Voting period
                    </h2>
                    <p class="mt-1 font-semibold text-gray-900">
                      {dayTime(election().start_date)} to{" "}
                      {dayTime(election().end_date)}
                    </p>
                    <p class="mt-1 text-xs text-gray-600">All times in IST</p>
                  </Card>
                  <Card>
                    <h2 class="text-sm font-semibold text-gray-600">
                      Candidates
                    </h2>
                    <div class="mt-1 font-display text-3xl font-extrabold text-gray-900">
                      <Show
                        when={!candidatesQuery.isLoading}
                        fallback={
                          <Loading quiet label="Loading candidate count">
                            <Bar class="h-8 w-8" />
                          </Loading>
                        }
                      >
                        {candidatesQuery.data?.length || 0}
                      </Show>
                    </div>
                  </Card>
                  <Card>
                    <h2 class="text-sm font-semibold text-gray-600">
                      Available seats
                    </h2>
                    <p class="mt-1 font-display text-3xl font-extrabold text-gray-900">
                      {election().num_winners}
                    </p>
                  </Card>
                </div>
              </header>

              <Show when={voteCountQuery.data}>
                <Card>
                  <div class="flex items-end justify-between gap-3">
                    <p class="text-sm text-gray-600">
                      <span class="font-bold text-gray-900">
                        {voteCountQuery.data.total_voted}
                      </span>{" "}
                      out of{" "}
                      <span class="font-bold text-gray-900">
                        {voteCountQuery.data.total_eligible}
                      </span>{" "}
                      eligible voters have voted
                    </p>
                    <p class="font-display text-2xl font-extrabold text-gray-900">
                      {voteCountQuery.data.turnout_percentage}%
                      <span class="ml-1 text-sm font-semibold text-gray-600">
                        turnout
                      </span>
                    </p>
                  </div>
                  <div class="mt-3 h-2 w-full overflow-hidden rounded-full bg-gray-100">
                    <div
                      class="h-2 rounded-full bg-field-green-500 transition-all duration-300"
                      style={`width: ${voteCountQuery.data.turnout_percentage}%`}
                    />
                  </div>
                </Card>
              </Show>

              <Show when={phase() === "Active"}>
                <Card class="md:!p-6">
                  <h2 class="mb-6 font-display text-2xl font-bold text-gray-900">
                    Cast your vote
                  </h2>

                  <Show
                    when={
                      userQuery.isError ||
                      (userQuery.isSuccess && !userQuery.data)
                    }
                  >
                    <div class="rounded-2xl bg-field-indigo-50 p-6 text-center">
                      <Icon
                        path={lockClosed}
                        class="mx-auto mb-3 h-10 w-10 text-field-indigo-500"
                        aria-hidden="true"
                      />
                      <h3 class="mb-2 font-display text-lg font-bold text-gray-900">
                        Sign in to vote
                      </h3>
                      <p class="mb-4 text-gray-600">
                        You need to be signed in to take part in this election.
                      </p>
                      <Button as="a" href="/login">
                        Sign in to vote
                      </Button>
                    </div>
                  </Show>

                  <Show when={userQuery.data}>
                    <Show when={verificationQuery.isInitialLoading}>
                      <Loading quiet label="Checking voting eligibility">
                        <Bar class="h-24 w-full !rounded-xl" />
                      </Loading>
                    </Show>

                    <Show when={verificationQuery.error}>
                      <Error text={verificationQuery.error.message} />
                    </Show>

                    <Show when={verificationQuery.isSuccess}>
                      <Show
                        when={!verificationQuery.data.is_used && !status()}
                        fallback={
                          <SuccessMoment
                            text={
                              status()
                                ? "Your vote is in. Thank you for voting."
                                : "Your vote has been registered."
                            }
                            celebrate={!!status()}
                          />
                        }
                      >
                        <form onSubmit={handleSubmitVote} class="space-y-6">
                          <RankRows
                            candidates={candidatesQuery.data}
                            choices={rankedChoices()}
                            onChange={handleRankChange}
                          />

                          <Show when={error()}>
                            <Error text={error()} />
                          </Show>

                          <Button
                            type="submit"
                            disabled={castVoteMutation.isPending}
                            class="w-full"
                          >
                            {castVoteMutation.isPending
                              ? "Casting vote..."
                              : "Cast vote"}
                          </Button>
                        </form>
                      </Show>
                    </Show>
                  </Show>

                  <Show when={userQuery.isLoading}>
                    <Loading quiet label="Checking login status">
                      <Bar class="h-12 w-full" />
                    </Loading>
                  </Show>
                </Card>
              </Show>

              <Show when={phase() === "Active" && userQuery.data}>
                <Show when={wardsQuery.isInitialLoading}>
                  <Card>
                    <Loading quiet label="Checking for eligible wards">
                      <Bar class="h-12 w-full" />
                    </Loading>
                  </Card>
                </Show>

                <Show when={wardsQuery.error}>
                  <Card>
                    <Error text={wardsQuery.error.message} />
                  </Card>
                </Show>

                <Show when={wardsQuery.isSuccess && wardsQuery.data.length > 0}>
                  <Card class="md:!p-6">
                    <h2 class="mb-6 font-display text-2xl font-bold text-gray-900">
                      Vote on behalf of your wards
                    </h2>

                    <Show when={guardianStatus()}>
                      <div class="mb-6">
                        <SuccessMoment text={guardianStatus()} celebrate />
                      </div>
                    </Show>

                    <div class="mb-6">
                      <h3 class="mb-3 font-semibold text-gray-900">
                        Select a ward to vote for
                      </h3>
                      <div class="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                        <For each={wardsQuery.data}>
                          {ward => (
                            <button
                              type="button"
                              onClick={() => handleSelectWard(ward)}
                              disabled={ward.is_used}
                              class={`rounded-xl border p-4 text-left transition duration-150 ease-out focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30 ${
                                selectedWard()?.id === ward.id
                                  ? "border-field-indigo-500 bg-field-indigo-50"
                                  : "border-gray-200 hover:border-gray-300"
                              } ${
                                ward.is_used
                                  ? "cursor-not-allowed opacity-60"
                                  : "cursor-pointer"
                              }`}
                            >
                              <div class="font-semibold text-gray-900">
                                {ward.name}
                              </div>
                              <div class="break-all text-sm text-gray-600">
                                {ward.email}
                              </div>
                              <div class="mt-2">
                                <span
                                  class={clsx(
                                    chip,
                                    ward.is_used
                                      ? "bg-field-green-50 text-field-green-700"
                                      : "bg-field-marigold-50 text-field-marigold-700"
                                  )}
                                >
                                  {ward.is_used ? "Voted" : "Pending"}
                                </span>
                              </div>
                            </button>
                          )}
                        </For>
                      </div>
                    </div>

                    <Show when={selectedWard() && !selectedWard().is_used}>
                      <div class="rounded-2xl bg-gray-50 p-4">
                        <h3 class="mb-4 font-display text-lg font-bold text-gray-900">
                          Cast vote for {selectedWard().name}
                        </h3>

                        <form onSubmit={handleSubmitWardVote} class="space-y-6">
                          <RankRows
                            candidates={candidatesQuery.data}
                            choices={wardRankedChoices()}
                            onChange={handleWardRankChange}
                          />

                          <Show when={guardianError()}>
                            <Error text={guardianError()} />
                          </Show>

                          <div class="flex gap-3">
                            <Button
                              type="submit"
                              disabled={castWardVoteMutation.isPending}
                              class="flex-1"
                            >
                              {castWardVoteMutation.isPending
                                ? "Casting vote..."
                                : "Cast vote for ward"}
                            </Button>
                            <Button
                              variant="ghost"
                              onClick={() => {
                                setSelectedWard(null);
                                setWardRankedChoices([]);
                                setGuardianError("");
                                setGuardianStatus("");
                              }}
                            >
                              Cancel
                            </Button>
                          </div>
                        </form>
                      </div>
                    </Show>
                  </Card>
                </Show>
              </Show>

              <section>
                <h2 class="mb-6 font-display text-2xl font-bold text-gray-900">
                  Candidates
                </h2>

                <Show when={candidatesQuery.isLoading}>
                  <Loading
                    quiet
                    label="Loading candidates"
                    class="grid gap-4 md:grid-cols-2 lg:grid-cols-3"
                  >
                    <Bar class="h-72 w-full !rounded-2xl" />
                    <Bar class="h-72 w-full !rounded-2xl" />
                    <Bar class="h-72 w-full !rounded-2xl" />
                  </Loading>
                </Show>

                <Show when={candidatesQuery.error}>
                  <Error text={candidatesQuery.error.message} />
                </Show>

                <Show when={candidatesQuery.data}>
                  <Show
                    when={candidatesQuery.data.length}
                    fallback={<EmptyState title="No candidates yet" />}
                  >
                    <div class="stagger grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                      <For each={candidatesQuery.data}>
                        {candidate => (
                          <Card class="flex flex-col">
                            <div class="mb-3 flex justify-center">
                              <Avatar
                                src={candidate.profile_pic_url}
                                name={candidate.user.full_name}
                                class="h-28 w-28 rounded-full text-3xl"
                              />
                            </div>
                            <h3 class="text-center font-display text-lg font-bold text-gray-900">
                              {candidate.user.full_name}
                            </h3>
                            <p class="my-3 grow whitespace-pre-wrap text-gray-600">
                              {candidate.bio}
                            </p>
                            <Show when={candidate.manifesto_link}>
                              <Button
                                as="a"
                                variant="ghost"
                                size="sm"
                                href={candidate.manifesto_link}
                                target="_blank"
                                rel="noopener noreferrer"
                                class="self-start"
                              >
                                View manifesto
                                <Icon
                                  path={arrowTopRightOnSquare}
                                  class="h-4 w-4"
                                  aria-hidden="true"
                                />
                              </Button>
                            </Show>
                          </Card>
                        )}
                      </For>
                    </div>
                  </Show>
                </Show>
              </section>
            </div>
          );
        }}
      </Show>
    </div>
  );
};

export default ElectionPage;
