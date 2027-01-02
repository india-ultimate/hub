import { A } from "@solidjs/router";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { checkCircle, creditCard } from "solid-heroicons/solid";
import {
  currencyRupee,
  document,
  documentCheck,
  handThumbDown,
  handThumbUp,
  identification,
  shieldCheck,
  shieldExclamation,
  videoCamera,
  xCircle
} from "solid-heroicons/solid-mini";
import { Show } from "solid-js";

import { getStatusAndPercent } from "../utils";
import Card from "./ui/Card";

const Step = props => (
  <li>
    <A
      class={clsx(
        "inline-flex min-h-[44px] items-center gap-2 rounded-full px-3.5 py-2 text-sm font-bold transition duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 motion-safe:hover:-translate-y-0.5",
        props.done
          ? "bg-field-green-50 text-field-green-700"
          : "bg-field-saffron-50 text-field-saffron-700"
      )}
      href={props.link || ""}
    >
      <Icon
        path={props.done ? checkCircle : props.icon}
        class="h-5 w-5 shrink-0"
        aria-hidden="true"
      />
      <Show when={props.done}>
        <span class="sr-only">Done</span>
      </Show>
      {props.title}
      <Show when={!props.done}>
        <span class="rounded-full bg-white/70 px-2 py-0.5 text-xs">To do</span>
      </Show>
    </A>
  </li>
);

const StatusStepper = props => {
  const { status, percent } = getStatusAndPercent(props?.player);
  return (
    <Card class={clsx("my-4", props.bare && "!border-0 !bg-gray-50")}>
      <div class="flex flex-wrap items-center gap-x-6 gap-y-2">
        <div class="font-display text-4xl font-extrabold text-gray-900">
          {percent}%
        </div>
        <div class="min-w-[12rem] flex-1">
          <p class="mb-2 text-sm font-semibold text-gray-900">
            Profile complete
          </p>
          <div
            class="h-2.5 w-full rounded-full bg-gray-100"
            role="progressbar"
            aria-label="Profile complete"
            aria-valuenow={percent}
            aria-valuemin="0"
            aria-valuemax="100"
          >
            <div
              class="h-2.5 rounded-full bg-field-green-500 transition-[width] duration-300 ease-out motion-reduce:transition-none"
              style={`width: ${percent}%`}
            />
          </div>
        </div>
      </div>
      <p class="mt-3 text-sm text-gray-600">
        <Show
          when={percent < 100}
          fallback="You are ready to play India Ultimate events."
        >
          Finish the steps marked To do to play India Ultimate events.
        </Show>
      </p>
      <ol class="mt-4 flex flex-wrap gap-2">
        <Step
          title="Profile info"
          link={`/edit/registration/${props.player.id}`}
          icon={identification}
          done={!!status.profile}
        />
        <Step
          title="Subscription info"
          icon={currencyRupee}
          link={`/subscription/${props.player.id}`}
          done={!!status.subscription}
        />
        <Step
          title="Liability waiver"
          icon={status.waiver ? handThumbUp : handThumbDown}
          done={!!status.waiver}
          link={`/waiver/${props.player.id}`}
        />
        <Step
          title="Code of conduct"
          icon={status.coc ? shieldCheck : shieldExclamation}
          done={!!status.coc}
          link={`/code-of-conduct/${props.player.id}`}
        />
        <Step
          title="Accreditation"
          icon={
            status.accreditation
              ? props?.player?.accreditation?.level == "ADV"
                ? documentCheck
                : document
              : xCircle
          }
          done={!!status.accreditation}
          link={`/accreditation/${props.player.id}`}
          last={true}
        />
        <Step
          title="Commentary info"
          icon={videoCamera}
          done={!!status.commentary_info}
          link={`/commentary-info/${props.player.id}`}
        />
        <Show when={props?.player?.occupation === "College-Student"}>
          <Step
            title="College ID"
            icon={creditCard}
            done={!!status.college_id}
            link={`/college-id/${props.player.id}`}
          />
        </Show>
      </ol>
    </Card>
  );
};

export default StatusStepper;
