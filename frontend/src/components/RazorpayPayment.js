import { createSignal, onMount, Show } from "solid-js";

import { Spinner } from "../icons";
import { openCheckout } from "../razorpay";
import { useStore } from "../store";
import { fetchUserData, getCookie } from "../utils";
import Button from "./ui/Button";

const RazorpayPayment = props => {
  const [loading, setLoading] = createSignal(false);

  const [_, { userFetchSuccess, userFetchFailure }] = useStore();

  onMount(() => {
    if (!window.Razorpay) {
      props.setStatus(
        "Razorpay SDK failed to load. please check are you online?"
      );
      if (props.failureCallback) {
        props.failureCallback(
          "Razorpay SDK failed to load. please check are you online?"
        );
      }
    }
  });

  const initiatePayment = () => {
    const player_ids = props?.player_ids;
    const event_id = props.event?.id;
    const team_id = props.team?.id;
    const partial = props.partialPayment || false;
    // A subscription order names who is buying which tier; the server prices
    // it. Registrations keep their own shapes.
    const data = team_id
      ? player_ids
        ? { team_id, event_id, player_ids } // Player Registration
        : { team_id, event_id, partial } // Team Registration
      : { season_id: props.season?.id, items: props.items }; // Subscription

    setLoading(true);
    props.setStatus("");

    fetch("/api/transactions/razorpay", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      body: JSON.stringify(data),
      credentials: "same-origin"
    })
      .then(async response => {
        if (response.ok) {
          const data = await response.json();

          openCheckout(data, {
            onSuccess: () => {
              fetchUserData(userFetchSuccess, userFetchFailure);
              if (props.successCallback) {
                props.successCallback();
              }
              props.setStatus(
                <span class="font-semibold text-field-green-700">
                  Payment successfully completed! 🎉
                </span>
              );
              setLoading(false);
            },
            onFailure: message => {
              props.setStatus(`Error: ${message}`);
              if (props.failureCallback) {
                props.failureCallback(message);
              }
              setLoading(false);
            },
            onDismiss: () => setLoading(false),
            // The payment may have gone through, so Pay stays off.
            onUnconfirmed: props.setStatus
          });

          //   window.location = data.redirect_url;
        } else {
          if (response.status >= 400 && response.status < 500) {
            const error = await response.json();
            props.setStatus(`Error: ${error.message}`);
            if (props.failureCallback) {
              props.failureCallback(`${error.message}`);
            }
          } else {
            const body = await response.text();
            props.setStatus(
              `Error: ${response.statusText} (${response.status}) — ${body}`
            );
            if (props.failureCallback) {
              props.failureCallback(
                `${response.statusText} (${response.status}) — ${body}`
              );
            }
          }
          setLoading(false);
        }
      })
      .catch(error => {
        setLoading(false);
        props.setStatus(`Error: ${error}`);
        if (props.failureCallback) {
          props.failureCallback(`${error}`);
        }
      });
  };

  return (
    <>
      <Button
        size={props.large ? "md" : "sm"}
        class={props.large ? "mx-auto w-full max-w-md py-4 text-base" : "my-5"}
        disabled={props.disabled || loading()}
        onClick={initiatePayment}
      >
        <Show when={loading()} fallback={props.buttonText || "Pay"}>
          <div class="text-sm [&_svg]:fill-white">
            <Spinner height={20} width={20} />
            <span class="mr-2">Paying...</span>
          </div>
        </Show>
      </Button>
      <Show when={props.event?.payment_account_name}>
        <p class="mt-1 text-xs text-gray-600">
          Fees for this tournament are paid to{" "}
          {props.event.payment_account_name}.
        </p>
      </Show>
    </>
  );
};

export default RazorpayPayment;
