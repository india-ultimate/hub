import { Icon } from "solid-heroicons";
import { share } from "solid-heroicons/solid";
import { createSignal } from "solid-js";

import Button from "../ui/Button";

const ShareButton = props => {
  const [message, setMessage] = createSignal("");
  let timer;
  const say = text => {
    setMessage(text);
    clearTimeout(timer);
    timer = setTimeout(() => setMessage(""), 2000);
  };
  const onShare = async () => {
    const url = window.location.href;
    if (navigator.share) {
      try {
        await navigator.share({ title: props.name, url });
      } catch {
        // Dismissing the share sheet rejects; there is nothing to recover.
      }
      return;
    }
    try {
      await navigator.clipboard.writeText(url);
      say("Link copied");
    } catch {
      say("Couldn't copy link");
    }
  };
  return (
    <div class="mt-8 text-center">
      <Button variant="ghost" size="sm" onClick={onShare}>
        <Icon class="h-4 w-4" path={share} />
        {props.label}
      </Button>
      <p
        role="status"
        aria-live="polite"
        class="mt-2 min-h-5 text-sm text-gray-600"
      >
        {message()}
      </p>
    </div>
  );
};

export default ShareButton;
