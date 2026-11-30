import { useParams, useSearchParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { heart, inboxStack } from "solid-heroicons/solid";
import { createEffect, createSignal, Match, Show, Switch } from "solid-js";

import { minAge, minAgeWarning } from "../../constants";
import {
  fetchCurrentSeason,
  fetchPlayerById,
  fetchRegistrationStatus,
  fetchSeasonPlans
} from "../../queries";
import { isSafeReturn, parseReturn } from "../../returnPath";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { displayDate, getAge, parseLocalDate } from "../../utils";
import Error from "../alerts/Error";
import Info from "../alerts/Info";
import Breadcrumbs from "../Breadcrumbs";
import IUIDBadge from "../IUIDBadge";
import PillTabs from "../tabs/PillTabs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import PageTitle from "../ui/PageTitle";
import GroupSubscription from "./GroupSubscription";
import ServiceRequestModal from "./ServiceRequestModal";
import TierPicker from "./TierPicker";

// After paying, back to the team registration page that sent them here.
const BackToTeam = props => (
  <Button href={props.href} class="mt-4">
    Back to your team's registration
  </Button>
);

const Subscription = () => {
  const [player, setPlayer] = createSignal();
  const [subscription, setSubscription] = createSignal();

  const [ageRestricted, setAgeRestricted] = createSignal(false);

  const [status, setStatus] = createSignal();
  const params = useParams();
  const [searchParams] = useSearchParams();
  const [store] = useStore();
  // /subscription/group has no player in the path: it's for the signed-in
  // person's own player, as the dashboard link is.
  const playerId = () => params.playerId ?? store.data.player?.id;

  const [activeTab, setActiveTab] = createSignal(
    searchParams.tab || (params.playerId ? "individual" : "group")
  );
  // Set when a team registration page sent them here to buy what's missing.
  const returnTo = () =>
    isSafeReturn(searchParams.return) ? searchParams.return : null;
  const [paid, setPaid] = createSignal(false);

  // The banner names the team and tournament from the server, never from
  // the link, so a crafted link can't put words on the page.
  const registrationQuery = createQuery(
    () => ["registration-status", parseReturn(returnTo())],
    () => fetchRegistrationStatus(parseReturn(returnTo())),
    {
      get enabled() {
        return Boolean(parseReturn(returnTo()));
      },
      retry: false
    }
  );
  const forTeam = () => {
    const data = registrationQuery.data;
    return data ? `For ${data.team.name} · ${data.event.title} — ` : "";
  };

  const playerQuery = createQuery(
    () => ["player", playerId()],
    () => fetchPlayerById(Number(playerId())),
    {
      get enabled() {
        return Boolean(playerId());
      }
    }
  );

  createEffect(() => {
    if (playerQuery.isSuccess && playerQuery.data) {
      setPlayer(playerQuery.data);
      setSubscription(playerQuery.data?.subscription);
    }
  });

  const seasonQuery = createQuery(() => ["current-season"], fetchCurrentSeason);
  const season = () => seasonQuery.data ?? undefined;

  // Every price and every "can they buy this" comes from here. The page
  // renders the server's answer and never works one out for itself.
  const plansQuery = createQuery(
    () => ["season-plans", season()?.id, player()?.id],
    () => fetchSeasonPlans(season().id, player().id),
    {
      get enabled() {
        return Boolean(season()?.id && player()?.id);
      }
    }
  );

  createEffect(() => {
    // Admins buying for a player get under_min_age, not their date of birth.
    const p = player();
    setAgeRestricted(
      p?.date_of_birth
        ? getAge(p.date_of_birth, parseLocalDate(season()?.end_date)) < minAge
        : Boolean(p?.under_min_age)
    );
  });

  const onSale = () => plansQuery.data ?? [];
  const tiersPending = () =>
    plansQuery.isInitialLoading ||
    (Boolean(playerId()) && !player() && !playerQuery.isError);

  return (
    <div class="mx-auto max-w-5xl">
      <Breadcrumbs
        icon={inboxStack}
        pageList={[
          { url: "/dashboard", name: "Dashboard" },
          { name: "Subscription" }
        ]}
      />
      <PageTitle
        eyebrow={season()?.name}
        title="Membership"
        sub={
          <span class="inline-flex flex-wrap items-center gap-x-3 gap-y-1">
            <Show when={season()}>
              <span>
                {displayDate(season().start_date)} to{" "}
                {displayDate(season().end_date)}
              </span>
            </Show>
            <IUIDBadge id={player()?.iu_id} />
          </span>
        }
      />

      <div
        class="mb-4 rounded-2xl bg-field-indigo-50 p-4 text-sm text-gray-700"
        role="alert"
      >
        <details>
          <summary class="cursor-pointer font-semibold text-field-indigo-700">
            More Information about India Ultimate Subscription
          </summary>
          <div class="my-2 space-y-2 text-sm">
            <p>
              Subscription fees help cover India Ultimate's essential costs:
              WFDF dues, audit, accountant, legal fees etc., along with the
              salary of at least one full-time staff member. Currently, IU has a
              team of a CEO, two senior operations executives, and one part-time
              staff.
            </p>
            <h2 class="text-base font-semibold text-gray-900">
              Apart from helping sustain India Ultimate, what does your
              subscription get you?
            </h2>
            <ul class="list-inside list-disc space-y-1">
              <li>
                Opportunity to participate in all state/national team tryouts
              </li>
              <li>
                Tournament Access - Eligible to play all IU-sanctioned
                tournaments (7+ annually)
              </li>
              <li>
                Opportunity for you to participate in WFDF recognised events
                through your club
              </li>
              <li>Coaching &amp; Workshops</li>
              <li>Governance &amp; Voice</li>
              <li>
                Credibility of your participation -- Certificates &amp;
                recognition
              </li>
              <li>
                Updates &amp; Content - IU newsletter + access to Hub
                (rostering, stats, schedules, scores)
              </li>
              <li>Contribute to growth of Flying Disc in India</li>
            </ul>
          </div>
        </details>
      </div>

      <Show
        when={season()}
        fallback={
          <div class="my-4">
            <Show when={seasonQuery.isLoading}>
              <Loading label="Loading the current season">
                <Bar class="h-7 w-48" />
                <Bar class="mt-1 h-5 w-64 max-w-full" />
              </Loading>
            </Show>
            <Show when={seasonQuery.isError}>
              <Error text="Could not load the current season. Please try again." />
            </Show>
            <Show when={seasonQuery.isSuccess}>
              <Info text="There is no subscription season running right now. Please check back later." />
            </Show>
          </div>
        }
      >
        <Show when={returnTo()}>
          <div class="mb-4 rounded-2xl bg-field-indigo-50 p-4 text-sm font-semibold text-field-indigo-700">
            <Show
              when={forTeam()}
              fallback={
                registrationQuery.isInitialLoading ? (
                  <Bar class="h-5 w-72 max-w-full" />
                ) : searchParams.players ? (
                  `Pay for these players' ${
                    season().name
                  } subscriptions so they can be rostered for your team.`
                ) : (
                  `${
                    player()?.full_name ?? "This player"
                  } needs this tier to be rostered for your team.`
                )
              }
            >
              {forTeam()}
              {searchParams.players
                ? `pay for these players' ${
                    season().name
                  } subscriptions so they can be rostered.`
                : `${
                    player()?.full_name ?? "this player"
                  } needs this tier to be rostered.`}
            </Show>
          </div>
        </Show>

        <PillTabs
          tabs={[
            { id: "individual", label: "Individual Subscription" },
            { id: "group", label: "Group Subscription" }
          ]}
          activeTab={activeTab}
          onTabChange={setActiveTab}
          align="start"
        />

        <Show when={activeTab() === "individual"}>
          <div>
            <h2 class="font-display text-xl font-extrabold text-gray-900">
              Individual Subscription
            </h2>
            <p class="text-sm text-gray-600">
              Subscription for {player()?.full_name}
            </p>

            <Show
              when={
                subscription()?.is_active &&
                subscription()?.tier &&
                subscription()?.season === season()?.id
              }
            >
              <div
                id="subscription-exist"
                class="mt-4 rounded-2xl bg-field-green-50 p-4 text-sm font-semibold text-field-green-700"
              >
                {player()?.full_name} holds {subscription().tier_name} until{" "}
                {displayDate(subscription().end_date)}
              </div>
            </Show>

            <Show when={ageRestricted()}>
              <div class="mt-4">
                <Error text={minAgeWarning} />
              </div>
            </Show>

            <Show
              when={onSale().length > 0}
              fallback={
                <Switch>
                  <Match when={tiersPending()}>
                    <Loading label="Loading subscription tiers" class="my-4">
                      <Bar class="h-44 w-full !rounded-2xl" />
                    </Loading>
                  </Match>
                  <Match when={plansQuery.isError}>
                    <div class="my-4">
                      <Error text="Couldn't load the subscription tiers. Please try again." />
                    </div>
                  </Match>
                  <Match when={plansQuery.isSuccess}>
                    <div class="my-4">
                      <Info text="No subscriptions are on sale for this season." />
                    </div>
                  </Match>
                </Switch>
              }
            >
              <TierPicker
                plans={onSale()}
                season={season()}
                playerId={player().id}
                heldSlug={
                  subscription()?.season === season()?.id
                    ? subscription()?.tier
                    : null
                }
                tier={searchParams.tier}
                disabled={ageRestricted()}
                setStatus={setStatus}
                onPaid={() => {
                  setPaid(true);
                  playerQuery.refetch();
                  plansQuery.refetch();
                }}
              />
            </Show>
            <p class="mt-2 text-center text-sm">
              {typeof status() === "string" ? status() : null}
            </p>
            <Show when={paid() && returnTo()}>
              <BackToTeam href={returnTo()} />
            </Show>

            {/* Open to anyone: a request can cover this person, others, or
                both, whatever they hold now. */}
            <Card
              as="section"
              class="mt-10 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <div class="flex gap-4">
                <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-field-marigold-50">
                  <Icon
                    path={heart}
                    class="h-5 w-5 text-field-marigold-700"
                    aria-hidden="true"
                  />
                </span>
                <div>
                  <h2 class="font-display text-lg font-extrabold text-gray-900">
                    Need help with the fee?
                  </h2>
                  <p class="mt-1 max-w-xl text-sm text-gray-600">
                    If you'd like to request a discounted subscription for
                    yourself and/or others, send us a request. Each approval
                    covers one season.
                  </p>
                </div>
              </div>
              <div class="shrink-0">
                <ServiceRequestModal
                  currentPlayer={player()}
                  season={season()}
                  buttonText="Request a discounted subscription"
                />
              </div>
            </Card>
          </div>
        </Show>

        <Show when={activeTab() === "group"}>
          <div class="space-y-2">
            <div>
              <h2 class="font-display text-xl font-extrabold text-gray-900">
                Group Subscription
              </h2>
              <p class="text-sm text-gray-600">Pay for a group of players</p>
            </div>

            <div class="mb-4">
              <ServiceRequestModal currentPlayer={player()} season={season()} />
            </div>

            <GroupSubscription
              season={season()}
              preselect={{
                players: searchParams.players,
                tiers: searchParams.tiers
              }}
              successCallback={() => {
                setPaid(true);
                playerQuery.refetch();
              }}
            />
            <Show when={paid() && returnTo()}>
              <p class="mt-4 text-sm text-gray-700">
                Each player now needs to sign the waiver before they can be
                rostered.
              </p>
              <BackToTeam href={returnTo()} />
            </Show>
          </div>
        </Show>
      </Show>
    </div>
  );
};

export default Subscription;
