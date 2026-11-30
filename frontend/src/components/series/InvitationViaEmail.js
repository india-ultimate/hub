import { useNavigate, useSearchParams } from "@solidjs/router";
import { createMutation } from "@tanstack/solid-query";
import { createEffect, createSignal, onMount, Show } from "solid-js";

import {
  acceptSeriesInvitationFromEmail,
  declineSeriesInvitationFromEmail
} from "../../queries";
import Button from "../ui/Button";
import Card from "../ui/Card";
import SuccessMoment from "../ui/SuccessMoment";

const EmailInvitationHandler = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [token, setToken] = createSignal("");
  const [responseMessage, setResponseMessage] = createSignal("");
  const [setIsAccepting] = createSignal(false);
  const [teamName, setTeamName] = createSignal("");
  const [teamLogo, setTeamLogo] = createSignal("");
  const [fromUser, setFromUser] = createSignal(null);
  const [toPlayer, setToPlayer] = createSignal(null);
  const [countdown, setCountdown] = createSignal(20);
  const [isSuccess, setIsSuccess] = createSignal(false);

  onMount(() => {
    const urlToken = searchParams.token;
    if (urlToken) {
      setToken(urlToken);
      const action = window.location.pathname.includes("invitation/accept")
        ? "accept"
        : "decline";
      setIsAccepting(action === "accept");
      handleInvitation(action);
    } else {
      setResponseMessage("Invalid invitation link. No token found.");
    }
  });

  createEffect(() => {
    const timer = setInterval(() => {
      setCountdown(c => {
        if (c <= 1) {
          clearInterval(timer);
          navigate("/");
          return 0;
        }
        return c - 1;
      });
    }, 1000);

    return () => clearInterval(timer);
  });

  const acceptMutation = createMutation({
    mutationFn: acceptSeriesInvitationFromEmail,
    onSuccess: data => {
      setIsSuccess(true);
      setResponseMessage("Invitation accepted successfully");
      setTeamName(data.team.name);
      setTeamLogo(data.team.image ?? data.team.image_url);
      setFromUser(data.from_user);
      setToPlayer(data.to_player);
    },
    onError: error => {
      setIsSuccess(false);
      setResponseMessage(
        error.message || "An error occurred while processing your invitation."
      );
    }
  });

  const declineMutation = createMutation({
    mutationFn: declineSeriesInvitationFromEmail,
    onSuccess: data => {
      setIsSuccess(true);
      setResponseMessage("Invitation declined successfully");
      setTeamName(data.team.name);
      setTeamLogo(data.team.image ?? data.team.image_url);
      setFromUser(data.from_user);
      setToPlayer(data.to_player);
    },
    onError: error => {
      setIsSuccess(false);
      setResponseMessage(
        error.message || "An error occurred while processing your invitation."
      );
    }
  });

  const handleInvitation = action => {
    if (action === "accept") {
      acceptMutation.mutate({ token: token() });
    } else {
      declineMutation.mutate({ token: token() });
    }
  };

  return (
    <div class="mx-auto flex max-w-md flex-col px-4 py-12">
      <Card class="space-y-5 !p-6">
        <Show
          when={!acceptMutation.isLoading && !declineMutation.isLoading}
          fallback={
            <p class="text-center font-display text-xl font-bold text-gray-900">
              Processing your invitation...
            </p>
          }
        >
          <Show
            when={isSuccess()}
            fallback={
              <p
                role="alert"
                class="rounded-xl bg-red-50 p-4 text-center font-semibold text-red-700"
              >
                {responseMessage()}
              </p>
            }
          >
            <div class="flex items-center gap-4">
              <img
                src={teamLogo()}
                alt={`${teamName()} logo`}
                class="h-16 w-16 shrink-0 rounded-full border border-gray-200 object-cover"
              />
              <div class="min-w-0">
                <h2 class="font-display text-2xl font-extrabold text-gray-900 [overflow-wrap:anywhere]">
                  {teamName()}
                </h2>
                <Show when={fromUser()}>
                  <p class="text-sm text-gray-600">
                    Invitation from: {fromUser().full_name}
                  </p>
                </Show>
                <Show when={toPlayer()}>
                  <p class="text-sm text-gray-600">
                    To: {toPlayer().full_name}
                  </p>
                </Show>
              </div>
            </div>

            <SuccessMoment
              text={responseMessage()}
              celebrate={acceptMutation.isSuccess}
            />
          </Show>
        </Show>
        <div class="text-center">
          <p class="mb-3 text-sm text-gray-600">
            Redirecting to homepage in{" "}
            <span class="font-bold">{countdown()}</span> seconds...
          </p>
          <Button class="w-full" onClick={() => navigate("/")}>
            Go to Homepage
          </Button>
        </div>
      </Card>
    </div>
  );
};

export default EmailInvitationHandler;
