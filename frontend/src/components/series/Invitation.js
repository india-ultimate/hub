import { createMutation, useQueryClient } from "@tanstack/solid-query";
import { createEffect, createSignal, Show } from "solid-js";

import { acceptSeriesInvitation, declineSeriesInvitation } from "../../queries";
import ErrorPopover from "../popover/ErrorPopover";
import SuccessPopover from "../popover/SuccessPopover";
import Button from "../ui/Button";
import Card from "../ui/Card";

const InvitationCard = props => {
  let successPopoverRef, errorPopoverRef;
  const queryClient = useQueryClient();

  const acceptInvitationMutation = createMutation({
    mutationFn: acceptSeriesInvitation,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["my-series-invitations", props.seriesSlug]
      });

      queryClient.invalidateQueries({
        queryKey: [
          "series-invitations-sent",
          props.seriesSlug,
          props.invitation?.team?.slug
        ]
      });
    }
  });

  const declineInvitationMutation = createMutation({
    mutationFn: declineSeriesInvitation,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["my-series-invitations", props.seriesSlug]
      });

      queryClient.invalidateQueries({
        queryKey: [
          "series-invitations-sent",
          props.seriesSlug,
          props.invitation?.team?.slug
        ]
      });
    }
  });

  const [editStatus, setEditStatus] = createSignal("");

  createEffect(function onAcceptInvitationComplete() {
    if (acceptInvitationMutation.isSuccess) {
      setEditStatus("Accepted invitation");
      successPopoverRef.showPopover();
    }
    if (acceptInvitationMutation.isError) {
      setEditStatus(acceptInvitationMutation.error.message);
      errorPopoverRef.showPopover();
    }
  });

  createEffect(function onDeclineInvitationComplete() {
    if (declineInvitationMutation.isSuccess) {
      setEditStatus("Declined invitation");
      successPopoverRef.showPopover();
    }
    if (declineInvitationMutation.isError) {
      setEditStatus(declineInvitationMutation.error.message);
      errorPopoverRef.showPopover();
    }
  });

  return (
    <Card class="!bg-field-indigo-50/40">
      <dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
        <dt class="text-gray-600">For</dt>
        <dd class="font-bold text-gray-900 [overflow-wrap:anywhere]">
          {props.invitation?.to_player?.full_name}
        </dd>
        <dt class="text-gray-600">From</dt>
        <dd class="font-bold text-gray-900 [overflow-wrap:anywhere]">
          {props.invitation?.team?.name}
        </dd>
        <dt class="text-gray-600">Sent by</dt>
        <dd class="font-bold text-gray-900 [overflow-wrap:anywhere]">
          {props.invitation?.from_user?.full_name}
        </dd>
      </dl>

      <div class="mt-4 flex w-full gap-2">
        <Button
          class="flex-1"
          disabled={acceptInvitationMutation.isLoading}
          onClick={() => {
            acceptInvitationMutation.mutate({
              invitation_id: props.invitation?.id
            });
          }}
        >
          <Show when={acceptInvitationMutation.isLoading} fallback={"Accept"}>
            Accepting...
          </Show>
        </Button>
        <Button
          variant="ghost"
          class="flex-1"
          disabled={declineInvitationMutation.isLoading}
          onClick={() => {
            declineInvitationMutation.mutate({
              invitation_id: props.invitation?.id
            });
          }}
        >
          <Show when={declineInvitationMutation.isLoading} fallback={"Decline"}>
            Declining...
          </Show>
        </Button>
      </div>

      <SuccessPopover ref={successPopoverRef}>
        <span class="font-medium">{editStatus()}</span>
      </SuccessPopover>

      <ErrorPopover ref={errorPopoverRef}>
        <span class="font-medium">{editStatus()}</span>
      </ErrorPopover>
    </Card>
  );
};

export default InvitationCard;
