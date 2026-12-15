import { createMutation } from "@tanstack/solid-query";
import { createSignal, Show } from "solid-js";

import { fetchReplyDraft } from "../../queries";
import { REPLY_DRAFT_UNAVAILABLE } from "../../tickets";
import Button from "../ui/Button";
import DiscSpinner from "../ui/DiscSpinner";

const DraftReply = props => {
  const [reason, setReason] = createSignal("");
  const [confirming, setConfirming] = createSignal(false);

  const mutation = createMutation({
    mutationFn: () => fetchReplyDraft(props.ticketId),
    onSuccess: data => {
      if (data.available && data.draft) {
        setReason("");
        props.onDraft({ id: data.suggestion_id, text: data.draft });
      } else setReason(data.reason || "failed");
    },
    onError: () => setReason("failed")
  });

  const run = () => {
    setConfirming(false);
    setReason("");
    mutation.mutate();
  };

  return (
    <div>
      <Button
        size="sm"
        class="md:min-h-[44px]"
        variant="ghost"
        id="draft-reply"
        disabled={mutation.isLoading}
        onClick={() => (props.hasText() ? setConfirming(true) : run())}
      >
        <Show when={mutation.isLoading}>
          <DiscSpinner size={16} />
        </Show>
        {mutation.isLoading ? "Drafting…" : "Draft reply"}
      </Button>
      <Show when={confirming()}>
        <div
          role="group"
          aria-label="Replace what you've written?"
          class="mt-2 flex flex-wrap items-center gap-2 text-sm text-gray-900"
        >
          <span>Replace what you've written?</span>
          <Button
            size="sm"
            class="md:min-h-[44px]"
            id="replace-draft"
            onClick={run}
          >
            Replace
          </Button>
          <Button
            size="sm"
            class="md:min-h-[44px]"
            variant="ghost"
            onClick={() => setConfirming(false)}
          >
            Keep mine
          </Button>
        </div>
      </Show>
      <Show when={reason()}>
        <p role="status" class="mt-2 text-sm text-gray-700">
          {REPLY_DRAFT_UNAVAILABLE[reason()] || REPLY_DRAFT_UNAVAILABLE.failed}
        </p>
      </Show>
    </div>
  );
};

export default DraftReply;
