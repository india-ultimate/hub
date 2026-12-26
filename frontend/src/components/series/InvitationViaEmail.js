import { useSearchParams } from "@solidjs/router";
import { createMutation, createQuery } from "@tanstack/solid-query";
import { createEffect, createSignal, For, Show } from "solid-js";

import {
  acceptSeriesInvitationFromEmail,
  declineSeriesInvitationFromEmail,
  getSeriesInvitationFromEmail
} from "../../queries";
import Button from "../ui/Button";
import Card from "../ui/Card";
import SuccessMoment from "../ui/SuccessMoment";

const ROLES = {
  CAP: "Captain",
  SCAP: "Spirit Captain",
  COACH: "Coach",
  ACOACH: "Assistant Coach",
  MNGR: "Manager"
};

const EmailInvitationHandler = () => {
  const [searchParams] = useSearchParams();
  // The link names an action, but nothing happens until the person clicks.
  const wantsToDecline =
    window.location.pathname.includes("invitation/decline");
  const [answered, setAnswered] = createSignal(null);

  const invitation = createQuery(
    () => ["seriesInvitationFromEmail", searchParams.token],
    () => getSeriesInvitationFromEmail({ token: searchParams.token }),
    { enabled: !!searchParams.token, retry: false, refetchOnWindowFocus: false }
  );

  const [failure, setFailure] = createSignal(null);
  let resultRef;
  // The clicked button is gone once the result shows, so keyboard focus goes there.
  createEffect(() => answered() && resultRef?.focus());

  const answer = (action, mutationFn) =>
    createMutation({
      mutationFn,
      onMutate: () => setFailure(null),
      onSuccess: () => setAnswered(action),
      onError: e => setFailure(e.message)
    });
  const accept = answer("accepted", acceptSeriesInvitationFromEmail);
  const decline = answer("declined", declineSeriesInvitationFromEmail);
  const busy = () => accept.isLoading || decline.isLoading;
  const respond = mutation => mutation.mutate({ token: searchParams.token });

  const error = () =>
    !searchParams.token
      ? "Invalid invitation link. No token found."
      : (failure() ?? invitation.error?.message);

  const actions = () => [
    ["Accept", "Accepting...", "primary", accept],
    ["Decline", "Declining...", "ghost", decline]
  ];
  const ordered = () => (wantsToDecline ? actions().reverse() : actions());

  return (
    <div class="mx-auto flex max-w-md flex-col px-4 py-12">
      <Card class="space-y-5 !p-6">
        <Show when={error() && !invitation.data}>
          <p
            role="alert"
            class="rounded-xl bg-red-50 p-4 text-center font-semibold text-red-700"
          >
            {error()}
          </p>
        </Show>
        <Show when={invitation.isInitialLoading}>
          <p class="text-center font-display text-xl font-bold text-gray-900">
            Loading your invitation...
          </p>
        </Show>
        <Show when={invitation.data}>
          {data => (
            <>
              <div class="flex items-center gap-4">
                <img
                  src={data().team.image ?? data().team.image_url}
                  alt={`${data().team.name} logo`}
                  class="h-16 w-16 shrink-0 rounded-full border border-gray-200 object-cover"
                />
                <div class="min-w-0">
                  <h2 class="font-display text-2xl font-extrabold text-gray-900 [overflow-wrap:anywhere]">
                    {data().team.name}
                  </h2>
                  <p class="text-sm text-gray-600">
                    {data().series_name}
                    {data().role !== "DFLT" &&
                      ` as ${ROLES[data().role] ?? data().role}`}
                  </p>
                  <p class="text-sm text-gray-600">
                    Invitation from: {data().from_user.full_name}
                  </p>
                  <p class="text-sm text-gray-600">
                    To: {data().to_player.full_name}
                  </p>
                </div>
              </div>
              <Show
                when={!answered()}
                fallback={
                  <div ref={resultRef} tabIndex={-1} class="outline-none">
                    <SuccessMoment
                      text={`Invitation ${answered()} successfully`}
                      celebrate={answered() === "accepted"}
                    />
                  </div>
                }
              >
                <Show
                  when={data().status === "Pending"}
                  fallback={
                    <p class="text-center font-semibold text-gray-900">
                      {data().status === "Expired"
                        ? "This invitation has expired."
                        : `This invitation was ${data().status.toLowerCase()}.`}
                    </p>
                  }
                >
                  <Show when={error()}>
                    <p
                      role="alert"
                      class="rounded-xl bg-red-50 p-4 text-center font-semibold text-red-700"
                    >
                      {error()}
                    </p>
                  </Show>
                  <div class="flex flex-col gap-3">
                    <For each={ordered()}>
                      {([label, working, variant, mutation]) => (
                        <Button
                          variant={variant}
                          class="w-full"
                          disabled={busy()}
                          onClick={() => respond(mutation)}
                        >
                          {mutation.isLoading ? working : label}
                        </Button>
                      )}
                    </For>
                  </div>
                </Show>
              </Show>
            </>
          )}
        </Show>
        <Show when={!invitation.isInitialLoading}>
          <Button href="/" class="w-full">
            Go to Homepage
          </Button>
        </Show>
      </Card>
    </div>
  );
};

export default EmailInvitationHandler;
