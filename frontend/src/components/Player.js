import { A, useNavigate } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Match, Show, Switch } from "solid-js";

import { genderChoices, occupationChoices, stateChoices } from "../constants";
import { fetchPlayerSubscriptions } from "../queries";
import { displayDate } from "../utils";
import { getLabel } from "../utils";
import Info from "./alerts/Info";
import IUIDBadge from "./IUIDBadge";
import StatusStepper from "./StatusStepper";
import Button from "./ui/Button";
import LoadError from "./ui/LoadError";

const Row = props => (
  <div class="gap-4 py-3 md:grid md:grid-cols-[12rem_1fr]">
    <dt class="mb-1 text-sm font-semibold text-gray-600 md:mb-0">
      {props.label}
    </dt>
    <dd class="min-w-0 text-gray-900 [overflow-wrap:break-word]">
      {props.children}
    </dd>
  </div>
);

const Player = props => {
  const navigate = useNavigate();

  const subscriptionsQuery = createQuery(
    () => ["player-subscriptions", props.player?.id],
    () => fetchPlayerSubscriptions(props.player.id),
    {
      get enabled() {
        return Boolean(props.player?.id);
      }
    }
  );

  const go = (path, e) => {
    e.preventDefault();
    navigate(`/${path}/${props.player?.id}`);
  };

  return (
    <div>
      <StatusStepper player={props.player} bare />
      <Show when={props.player?.iu_id}>
        <div class="mb-4">
          <IUIDBadge id={props.player.iu_id} />
        </div>
      </Show>
      <Show when={props.player?.imported_data}>
        <Info text="Your profile information has been imported from the India Ultimate Subscription form for 2022-2023." />
      </Show>
      <dl class="divide-y divide-gray-100 text-sm">
        <Show when={!props.hideName}>
          <Row label="Name">
            <span class="font-semibold">{props.player?.full_name}</span>
          </Row>
        </Show>
        <Row label="Teams">
          <Switch>
            <Match when={!props.player?.teams?.length}>
              <p>No teams associated with player.</p>
            </Match>
            <Match when={props.player?.teams}>
              <div class="flex flex-wrap gap-2">
                <For each={props.player?.teams}>
                  {team => (
                    <A
                      href={`/team/${team.slug}`}
                      class="inline-flex min-h-[32px] items-center rounded-full bg-field-indigo-50 px-3 py-1 text-xs font-bold text-field-indigo-700 hover:bg-field-indigo-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                    >
                      {team.name}
                    </A>
                  )}
                </For>
              </div>
            </Match>
          </Switch>
        </Row>
        <Show when={subscriptionsQuery.isError}>
          <Row label="Subscription history">
            <LoadError
              error={subscriptionsQuery.error}
              onRetry={() => subscriptionsQuery.refetch()}
            />
          </Row>
        </Show>
        <Show when={subscriptionsQuery.data?.length > 0}>
          <Row label="Subscription history">
            <ul class="list-inside list-disc">
              <For each={subscriptionsQuery.data}>
                {subscription => (
                  <li>
                    {subscription.season_name}
                    <Show when={subscription.tier_name}>
                      {` — ${subscription.tier_name}`}
                    </Show>
                  </li>
                )}
              </For>
            </ul>
          </Row>
        </Show>
        <Show when={props.player?.subscription}>
          <Row label="Subscription validity">
            {props.player?.subscription.start_date &&
              displayDate(props.player.subscription.start_date)}{" "}
            &mdash;{" "}
            {props.player?.subscription.end_date &&
              displayDate(props.player.subscription.end_date)}
            <Show when={!props.player?.subscription?.is_active}>
              <p class="my-3">
                You need a valid India Ultimate subscription to participate in
                India Ultimate events.
              </p>
              <Button size="sm" onClick={e => go("subscription", e)}>
                Renew
              </Button>
            </Show>
          </Row>
          <Row label="Waiver">
            <Switch>
              <Match when={props.player?.subscription.waiver_valid}>
                Signed by {props.player?.subscription.waiver_signed_by} on{" "}
                {displayDate(props.player?.subscription.waiver_signed_at)}
              </Match>
              <Match when={!props.player?.subscription.waiver_valid}>
                <Button size="sm" onClick={e => go("waiver", e)}>
                  Sign waiver
                </Button>
              </Match>
            </Switch>
          </Row>
          <Row label="Code of conduct">
            <Switch>
              <Match when={props.player?.subscription.coc_agreed}>
                {props.player?.subscription.coc_agreed_by
                  ? `Agreed by ${props.player.subscription.coc_agreed_by} on`
                  : "Agreed on"}{" "}
                {displayDate(props.player?.subscription.coc_agreed_at)}
              </Match>
              <Match when={!props.player?.subscription.coc_agreed}>
                <Button size="sm" onClick={e => go("code-of-conduct", e)}>
                  Agree
                </Button>
              </Match>
            </Switch>
          </Row>
        </Show>
        <Show when={!props.player?.subscription && !props.others}>
          <Row label="Subscription">
            <p class="mb-3">
              You need an India Ultimate subscription to participate in India
              Ultimate events.
            </p>
            <Button size="sm" onClick={e => go("subscription", e)}>
              Enroll
            </Button>
          </Row>
        </Show>
        <Row label="Phone number">{props.player?.phone}</Row>
        <Row label="Email">{props.player?.email}</Row>
        <Row label="Date of birth">
          {props.player?.date_of_birth &&
            displayDate(props.player.date_of_birth)}
        </Row>
        <Row label="City">{props.player?.city}</Row>
        <Row label="State">
          {getLabel(stateChoices, props.player?.state_ut)}
        </Row>
        <Row label="Gender">
          <Show
            when={props.player?.gender != "O"}
            fallback={props.player?.other_gender}
          >
            {getLabel(genderChoices, props.player?.gender)}
          </Show>
        </Row>
        <Row label="Occupation">
          {getLabel(occupationChoices, props.player?.occupation)}
        </Row>
        <Show when={props.player?.educational_institution}>
          <Row label="Educational institution">
            {props.player?.educational_institution}
          </Row>
        </Show>
      </dl>
    </div>
  );
};

export default Player;
