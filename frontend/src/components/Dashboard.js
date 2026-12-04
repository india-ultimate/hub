import { supported } from "@github/webauthn-json/browser-ponyfill";
import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import {
  calendarDays,
  camera,
  checkCircle,
  chevronRight,
  star,
  xCircle
} from "solid-heroicons/solid";
import { createEffect, createSignal, For, Show } from "solid-js";

import { PlayerLink } from "../playerLinks";
import {
  fetchMine,
  fetchUserRegistrations,
  uploadProfilePicture
} from "../queries";
import { Bar, Circle, Loading } from "../skeletons/primitives";
import { useStore } from "../store";
// Aliased: this component has its own uploadError signal.
import { MAX_CLOUDINARY_PIXELS, uploadError as checkUpload } from "../uploads";
import { registerPasskey, showPlayerStatus } from "../utils";
import { getCookie } from "../utils";
import Accordion from "./Accordion";
import Error from "./alerts/Error";
import ConnectedApps from "./connected-apps/ConnectedApps";
import GuardianCard from "./guardians/GuardianCard";
import Greeting from "./home/Greeting";
import IUIDBadge from "./IUIDBadge";
import Player from "./Player";
import ReceiptList from "./receipts/ReceiptList";
import DuplicateTeamsNotice from "./team-merge/DuplicateTeamsNotice";
import TransactionList from "./TransactionList";
import Button from "./ui/Button";

const actionItem =
  "block min-h-[44px] w-full cursor-pointer px-4 py-3 text-left hover:bg-field-indigo-50 hover:text-field-indigo-700 focus:outline-none focus-visible:ring-4 focus-visible:ring-inset focus-visible:ring-field-indigo-500/30 disabled:cursor-not-allowed disabled:text-gray-600";
const actionList =
  "w-full max-w-xl divide-y divide-gray-100 overflow-hidden rounded-xl border border-gray-200 bg-white text-sm font-semibold text-gray-900";

// Profile Picture Component
const ProfilePicture = props => {
  const [isUploading, setIsUploading] = createSignal(false);
  const [uploadError, setUploadError] = createSignal("");
  const [uploadSuccess, setUploadSuccess] = createSignal("");

  const handleFileChange = async event => {
    const file = event.target.files[0];
    if (!file) return;

    // Validate file type
    const allowedTypes = [
      "image/jpeg",
      "image/png",
      "image/gif",
      "image/webp",
      "image/bmp",
      "image/tiff"
    ];
    if (!allowedTypes.includes(file.type)) {
      setUploadError(
        "Only image files are allowed (JPEG, PNG, GIF, WebP, BMP, TIFF)"
      );
      return;
    }

    // Profile pictures go to Cloudinary as they are, so its photo limit applies.
    const tooBig = await checkUpload(file, MAX_CLOUDINARY_PIXELS);
    if (tooBig) {
      setUploadError(tooBig);
      return;
    }

    setIsUploading(true);
    setUploadError("");
    setUploadSuccess("");

    try {
      const data = await uploadProfilePicture(file);
      setUploadSuccess("Profile picture updated.");
      // Update the store with new player data
      if (props.onUpdate) {
        props.onUpdate(data);
      }
      // Clear success message after 3 seconds
      setTimeout(() => setUploadSuccess(""), 3000);
    } catch (error) {
      setUploadError(error.message || "Failed to upload profile picture");
      // Clear error message after 5 seconds
      setTimeout(() => setUploadError(""), 5000);
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div class="mb-6 flex items-center space-x-4">
      <div class="relative">
        <Show
          when={props.player?.profile_pic_url}
          fallback={
            <div class="flex h-20 w-20 items-center justify-center rounded-full bg-field-indigo-50">
              <span class="font-display text-2xl font-bold text-field-indigo-700">
                {props.player?.full_name?.charAt(0)?.toUpperCase() || "?"}
              </span>
            </div>
          }
        >
          <img
            src={props.player.profile_pic_url}
            alt="Profile"
            class="h-20 w-20 rounded-full border-2 border-gray-200 object-cover"
          />
        </Show>

        <label class="absolute -bottom-2 -right-2 flex h-11 w-11 cursor-pointer items-center justify-center rounded-full bg-field-indigo-500 text-white focus-within:ring-4 focus-within:ring-field-indigo-500/30 hover:bg-field-indigo-700">
          <Icon path={camera} class="h-5 w-5" />
          <input
            type="file"
            accept="image/*"
            onChange={handleFileChange}
            class="hidden"
            disabled={isUploading()}
          />
        </label>
      </div>

      <div class="flex-1">
        <h3 class="font-display text-lg font-bold text-gray-900">
          {props.player?.full_name}
        </h3>
        <p class="text-sm text-gray-600 [overflow-wrap:anywhere]">
          {props.player?.user?.email}
        </p>

        <Show when={isUploading()}>
          <p class="text-sm text-field-indigo-700">Uploading...</p>
        </Show>

        <Show when={uploadError()}>
          <p class="text-sm text-red-700">{uploadError()}</p>
        </Show>

        <Show when={uploadSuccess()}>
          <p class="text-sm text-field-green-700">{uploadSuccess()}</p>
        </Show>
      </div>
    </div>
  );
};

const TOAST = {
  success: {
    box: "bg-field-green-50 text-field-green-700",
    icon: checkCircle,
    label: "Success"
  },
  error: { box: "bg-red-50 text-red-700", icon: xCircle, label: "Error" }
};

const Toast = props => (
  <div
    id={props.id}
    class={`fixed left-1/2 top-24 z-50 flex w-[calc(100%-2rem)] max-w-sm -translate-x-1/2 items-center gap-3 rounded-xl p-4 text-sm font-semibold shadow-lg ${TOAST[props.tone].box}`}
    role="alert"
  >
    <Icon
      path={TOAST[props.tone].icon}
      class="h-6 w-6 shrink-0"
      aria-hidden="true"
    />
    <span class="sr-only">{TOAST[props.tone].label}</span>
    <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">{props.children}</div>
    <button
      type="button"
      class="-m-2 inline-flex h-11 w-11 items-center justify-center rounded-lg hover:bg-white/60 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30"
      onClick={() => props.onClose()}
      aria-label="Close"
    >
      <Icon path={xCircle} class="h-5 w-5" aria-hidden="true" />
    </button>
  </div>
);

const Actions = props => {
  const onCreatePasskeyClick = async () => {
    props.setSuccess(false);
    props.setError(false);

    const response = await registerPasskey();

    if (response.success) {
      props.setSuccess(response.success);
    }
    if (response.error) {
      props.setError(response.error);
    }
  };

  return (
    <div class={actionList}>
      <Show when={!props.player}>
        <A href="/registration/me" class={actionItem}>
          Register yourself as a player
        </A>
      </Show>
      <A href="/registration/ward" class={actionItem}>
        Fill the subscription form for a minor player as Guardian
      </A>
      <A href="/registration/others" class={actionItem}>
        Fill the subscription form for another player
      </A>
      <A href="/help#import-players-from-a-spreadsheet" class={actionItem}>
        Import players information from a spreadsheet
      </A>
      <A href={`/subscription/${props.player?.id}`} class={actionItem}>
        Pay the subscription fee for yourself or a group
      </A>
      <A href="/tickets" class={actionItem}>
        Support tickets
      </A>
      <For each={props.paymentAccounts || []}>
        {account => (
          <A href={`/payments/${account.slug}`} class={actionItem}>
            Payments to {account.name}
          </A>
        )}
      </For>
      <Show when={props.partnerReports}>
        <A href="/partners" class={actionItem}>
          Partner reports
        </A>
      </Show>
      <A href="/forms" class={actionItem}>
        Forms
      </A>
      <A href="/merge-accounts/new" id="merge-request-link" class={actionItem}>
        Merge a duplicate account into this one
      </A>
      <button
        disabled={!supported()}
        onClick={onCreatePasskeyClick}
        class={actionItem}
      >
        <Show
          when={supported()}
          fallback={"One-Tap login is not available for this browser or device"}
        >
          Enable One-Tap login for this device
        </Show>
      </button>
    </div>
  );
};

const StaffActions = () => {
  return (
    <div class={actionList}>
      <A href="/players" class={actionItem}>
        View registered players
      </A>
      <A href="/validate-transactions" class={actionItem}>
        Validate transactions
      </A>
      <A href="/check-subscriptions" class={actionItem}>
        Check subscription status
      </A>
      <A href="/forms/new" class={actionItem}>
        Create a form
      </A>
      <A href="/tournament-manager" class={actionItem}>
        Create or manage tournaments
      </A>
      <A href="/tickets" class={actionItem}>
        View all support tickets
      </A>
    </div>
  );
};

const Dashboard = () => {
  const [store, { userFetchFailure, setPlayerById }] = useStore();
  const [success, setSuccess] = createSignal();
  const [error, setError] = createSignal();
  const [performancePoints, setPerformancePoints] = createSignal(0);

  const userRegistrationsQuery = createQuery(
    () => ["me-registrations"],
    fetchUserRegistrations
  );

  createEffect(() => {
    const validRegs = userRegistrationsQuery.data?.filter(reg => reg.points);
    if (!validRegs) return;

    const length = validRegs.length;
    if (length === 0) return;

    const sum = validRegs.reduce((sum, reg) => sum + reg.points, 0);
    const avg = sum / length;
    setPerformancePoints(parseFloat(avg.toFixed(1)));
  });

  createEffect(() => {
    console.log(success(), error());
  });

  // Same key and fetcher as the merge list page, so a mutation there
  // invalidating ["merge-accounts-mine"] refreshes this notice too.
  const mergeGroupsQuery = createQuery(
    () => ["merge-accounts-mine"],
    fetchMine
  );
  // /mine now returns history too (for the merge list page); the Dashboard
  // still only nags about groups still open, and not about one whose link
  // has expired - nothing on it can be done.
  const openMergeGroups = () =>
    (mergeGroupsQuery.data || []).filter(
      group =>
        !group.expired &&
        group.waiting > 0 &&
        (group.status === "Detected" || group.status === "Notified")
    );
  const waitingAccounts = () =>
    openMergeGroups().reduce((total, group) => total + group.waiting, 0);

  const logout = async () => {
    const response = await fetch("/api/logout", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    });
    if (response.status == 200) {
      userFetchFailure();
      // NOTE: we reload the page to ensure the store is empty. Doesn't seem to
      // happen with just setData, for some reason?!
      window.location = "/";
    }
  };

  return (
    <div>
      <div class="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2">
        <Greeting
          name={store.data.first_name || store.data.player?.first_name}
        />
        <IUIDBadge id={store?.data?.player?.iu_id} />
      </div>
      <Show when={store.data.player?.slug}>
        <PlayerLink
          slug={store.data.player.slug}
          from={{ label: "Dashboard" }}
          class="mb-4 flex min-h-[52px] touch-manipulation items-center gap-4 rounded-2xl border border-gray-200 bg-white p-4 transition duration-150 ease-out hover:shadow-lg focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30 motion-safe:hover:-translate-y-0.5 md:p-5"
        >
          <Show
            when={store.data.player.profile_pic_url}
            fallback={
              <span class="flex h-12 w-12 items-center justify-center rounded-full bg-field-indigo-50 font-display font-bold text-field-indigo-700 ring-2 ring-gray-200">
                {store.data.player.full_name?.charAt(0)?.toUpperCase()}
              </span>
            }
          >
            <img
              src={store.data.player.profile_pic_url}
              alt=""
              width="48"
              height="48"
              class="h-12 w-12 rounded-full object-cover ring-2 ring-gray-200"
            />
          </Show>
          <span class="flex-1">
            <span class="block font-display font-bold text-gray-900">
              Your public profile
            </span>
            <span class="text-sm text-gray-600">
              See what everyone else sees
            </span>
          </span>
          <Icon
            path={chevronRight}
            class="h-5 w-5 text-gray-400"
            aria-hidden="true"
          />
        </PlayerLink>
      </Show>
      <A
        href="/calendar?mine=1"
        class="mb-4 flex min-h-[52px] touch-manipulation items-center gap-4 rounded-2xl border border-gray-200 bg-white p-4 transition duration-150 ease-out hover:shadow-lg focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30 motion-safe:hover:-translate-y-0.5 md:p-5"
      >
        <span class="flex h-12 w-12 items-center justify-center rounded-full bg-field-indigo-50 text-field-indigo-700 ring-2 ring-gray-200">
          <Icon path={calendarDays} class="h-6 w-6" aria-hidden="true" />
        </span>
        <span class="flex-1">
          <span class="block font-display font-bold text-gray-900">
            Your calendar
          </span>
          <span class="text-sm text-gray-600">
            Your matches, deadlines and expiry dates
          </span>
        </span>
        <Icon
          path={chevronRight}
          class="h-5 w-5 text-gray-400"
          aria-hidden="true"
        />
      </A>
      <Show when={openMergeGroups().length > 0}>
        <div
          id="merge-groups-notice"
          class="mb-4 rounded-xl bg-field-indigo-50 p-4 text-sm font-semibold text-field-indigo-700"
        >
          <A href="/merge-accounts" class="underline hover:no-underline">
            {waitingAccounts()}{" "}
            {waitingAccounts() === 1 ? "account" : "accounts"} waiting to be
            merged — review {waitingAccounts() === 1 ? "it" : "them"}
          </A>
        </div>
      </Show>
      <DuplicateTeamsNotice />
      <div>
        <Show when={store.data.player}>
          <Accordion
            group="dashboard"
            id="player"
            title={<>Player information: {store.data.player.full_name}</>}
            badge={showPlayerStatus(store.data.player)}
            open
          >
            <ProfilePicture
              player={store.data.player}
              onUpdate={updatedPlayer => {
                setPlayerById(updatedPlayer);
              }}
            />
            <Show when={store.data.player.is_minor}>
              <GuardianCard playerId={store.data.player.id} />
            </Show>
            <Player player={store.data.player} hideName />
          </Accordion>
        </Show>
        <Show when={store.data.wards}>
          <For each={store.data.wards}>
            {ward => (
              <Accordion
                group="dashboard"
                id={`ward-${ward.id}`}
                title={<>Player information: {ward.full_name}</>}
                badge={showPlayerStatus(ward)}
                open={!store?.data?.player}
              >
                <Show when={ward.is_minor}>
                  <GuardianCard playerId={ward.id} />
                </Show>
                <Player player={ward} />
              </Accordion>
            )}
          </For>
        </Show>
        <Accordion
          group="dashboard"
          id="actions"
          title={<>User actions</>}
          open={!store?.data?.player && !(store?.data?.wards?.length > 0)}
        >
          <Actions
            player={store.data.player}
            paymentAccounts={store.data.payment_accounts}
            partnerReports={store.data.can_see_partner_reports}
            setSuccess={setSuccess}
            setError={setError}
          />
        </Accordion>
        <ConnectedApps />
        <Accordion
          group="dashboard"
          id="registrations"
          title={<>Performance points</>}
          badge={
            <Show
              when={!userRegistrationsQuery.isLoading}
              fallback={<Bar class="inline-block h-8 w-12" />}
            >
              <Show when={!userRegistrationsQuery.isError}>
                <p class="inline-flex items-center rounded-full bg-field-marigold-50 px-2.5 py-1 text-sm font-bold text-field-marigold-700">
                  <Icon path={star} class="mr-1 h-4" />
                  {performancePoints() || 0}
                </p>
              </Show>
            </Show>
          }
        >
          <p class="mb-4 text-sm text-gray-600">
            The list of tournaments you've participated in and the points you
            earned based on your team's final rankings
          </p>

          <Show
            when={!userRegistrationsQuery.isLoading}
            fallback={
              <Loading label="Loading performance points" class="max-w-md">
                <For each={[0, 1]}>
                  {() => (
                    <div class="flex items-center space-x-4 py-3 sm:py-4">
                      <Circle class="h-10 w-10 flex-shrink-0" />
                      <div class="flex-1 space-y-2">
                        <Bar class="h-4 w-32" />
                        <Bar class="h-4 w-24" />
                      </div>
                      <Bar class="h-8 w-12" />
                    </div>
                  )}
                </For>
              </Loading>
            }
          >
            <Show when={userRegistrationsQuery.isError}>
              <Error text="Your tournaments could not be loaded. Please try again." />
            </Show>
            <ul class="max-w-md divide-y divide-gray-100">
              <For
                each={userRegistrationsQuery.data?.filter(reg => reg.points)}
                fallback={
                  <Show when={userRegistrationsQuery.isSuccess}>
                    <li class="py-3 sm:py-4">
                      <div class="w-full text-sm font-semibold">
                        No tournaments to show yet.
                      </div>
                    </li>
                  </Show>
                }
              >
                {reg => (
                  <li class="py-3 sm:py-4">
                    <div class="flex items-center space-x-4 rtl:space-x-reverse">
                      <div class="flex-shrink-0">
                        <img
                          class="h-10 w-10 rounded-full object-cover"
                          src={reg.team.image ?? reg.team.image_url}
                          alt="logo"
                        />
                      </div>
                      <div class="min-w-0 flex-1">
                        <p class="truncate text-sm font-semibold text-gray-900">
                          {reg.team.name}
                        </p>
                        <p class="truncate text-sm text-gray-600">
                          {reg.event_name}
                        </p>
                        <Show when={reg.series_name}>
                          <p class="truncate text-xs text-gray-600">
                            {reg.series_name}
                          </p>
                        </Show>
                      </div>
                      <div class="inline-flex items-center rounded-full bg-field-marigold-50 px-2.5 py-1 text-sm font-bold text-field-marigold-700">
                        <Icon path={star} class="mr-1 h-4" /> {reg.points}
                      </div>
                    </div>
                  </li>
                )}
              </For>
            </ul>
          </Show>

          <div
            class="my-2 rounded-xl bg-field-indigo-50 p-4 text-sm text-field-indigo-700"
            role="alert"
          >
            <details>
              <summary class="min-h-[44px] cursor-pointer py-2 font-semibold focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30">
                How are the points calculated?
              </summary>
              <div class="mt-4 space-y-2">
                <ol class="mt-2 list-decimal space-y-1 pl-5 text-sm">
                  <li>Points are calculated based on the team's finish.</li>
                  <li>
                    Base Points is 20. Which means the last finishing team will
                    get 20 points.
                  </li>
                  <li>
                    Every other team from the bottom will get the additional
                    points(upto 80 for max points of 100) in a linear format
                    based on the number of teams.
                  </li>
                  <li>
                    Example: With a tournament of 5 teams, the points for last
                    to first team would be 20, 40, 60, 80 and 100 respectively.
                  </li>
                </ol>
              </div>
            </details>
          </div>
        </Accordion>
        <Show
          when={
            !store.data.is_staff &&
            (store.data.directed_tournament_ids || []).length > 0
          }
        >
          <Accordion
            group="dashboard"
            id="director"
            title={<>Tournament director</>}
          >
            <div class={actionList}>
              <A href="/tournament-manager" class={actionItem}>
                Manage tournament
              </A>
            </div>
          </Accordion>
        </Show>
        <Show when={store.data.is_staff}>
          <Accordion group="dashboard" id="staff" title={<>Staff actions</>}>
            <StaffActions player={store.data.player} />
          </Accordion>
        </Show>
        <Accordion group="dashboard" id="receipts" title={<>Receipts</>}>
          <ReceiptList />
        </Accordion>
        <Accordion
          group="dashboard"
          id="transactions"
          title={<>Transactions</>}
        >
          <TransactionList />
        </Accordion>
      </div>

      <Show when={success()}>
        <Toast
          id="toast-success"
          tone="success"
          onClose={() => setSuccess(false)}
        >
          {success()}
        </Toast>
      </Show>

      <Show when={error()}>
        <Toast id="toast-danger" tone="error" onClose={() => setError(false)}>
          {error()}
        </Toast>
      </Show>

      <Button
        variant="ghost"
        onClick={logout}
        class="mt-4 !text-red-700 hover:!bg-red-50"
      >
        Logout
      </Button>
    </div>
  );
};

export default Dashboard;
