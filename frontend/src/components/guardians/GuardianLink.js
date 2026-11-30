import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { exclamationTriangle } from "solid-heroicons/outline";
import { createSignal, Show } from "solid-js";

import { displayFirstName } from "../../names";
import { continueGuardianLink, fetchGuardianLink } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Button from "../ui/Button";
import Card from "../ui/Card";
import PageTitle from "../ui/PageTitle";

// Signs the guardian (or an adult player) in only on Continue, so an email
// scanner that opens the link changes nothing.
const GuardianLink = () => {
  const params = useParams();
  const link = createQuery(
    () => ["guardian-link", params.token],
    () => fetchGuardianLink(params.token),
    { retry: false, refetchOnWindowFocus: false }
  );
  const [busy, setBusy] = createSignal(false);
  const [error, setError] = createSignal("");

  const proceed = async () => {
    setBusy(true);
    setError("");
    try {
      const { redirect } = await continueGuardianLink(params.token);
      history.replaceState(null, "", "/guardian");
      window.location.assign(redirect);
    } catch (err) {
      if (err.status === 404 || err.status === 410) {
        await link.refetch();
      }
      setError(
        [403, 404, 410].includes(err.status)
          ? err.message
          : "Something went wrong. Please try again."
      );
      setBusy(false);
    }
  };

  const unusable = () => link.isError || link.data?.valid === false;
  const signInHref = () =>
    link.data?.player_id
      ? `/login?redirect=/waiver/${link.data.player_id}`
      : "/login";

  const waiverDue = () => link.data.to_sign.includes("waiver");
  const ownTitle = () =>
    waiverDue() ? "Sign your waiver" : "Agree to the code of conduct";
  const ownTask = () =>
    waiverDue() ? "sign your waiver" : "agree to the code of conduct";

  const guardianFirst = () =>
    displayFirstName(link.data.guardian_name?.trim().split(/\s+/)[0]) ||
    "there";
  const wardFirst = () =>
    displayFirstName(link.data.ward_first_name) || link.data.ward_first_name;

  return (
    <div class="mx-auto max-w-md px-4 py-8 text-gray-900">
      <Show
        when={!link.isLoading}
        fallback={
          <Loading label="Loading your link">
            <Bar class="h-8 w-56" />
            <Bar class="mt-5 h-24 w-full !rounded-lg" />
          </Loading>
        }
      >
        <Show
          when={!unusable()}
          fallback={
            <Card class="flex flex-col gap-4 p-5 md:p-6">
              <Show
                when={link.data?.for_self}
                fallback={
                  <>
                    <PageTitle
                      center
                      title={<>This link is no longer working</>}
                    />
                    <p>
                      It may be older than 7 days, or a newer link was sent.
                      Open the latest email from India Ultimate, or get a code
                      by email to sign in.
                    </p>
                  </>
                }
              >
                <PageTitle
                  center
                  title={<>This link has already been used or has expired</>}
                />
                <p>
                  Open the Hub and sign in with your email. We will send you a
                  code.
                </p>
              </Show>
              <Show when={link.data?.guardian_email_masked}>
                <p class="text-sm text-gray-700">
                  Use the email address that{" "}
                  {link.data.for_self
                    ? `starts with ${link.data.guardian_email_masked[0]}, like`
                    : "looks like"}{" "}
                  {link.data.guardian_email_masked}.
                </p>
              </Show>
              <Button
                id="guardian-sign-in"
                href={signInHref()}
                class="w-full sm:w-auto sm:self-start"
              >
                Sign in with an email code
              </Button>
            </Card>
          }
        >
          <Card class="flex flex-col gap-4 p-5 md:p-6">
            <Show
              when={!link.data.for_self}
              fallback={
                <>
                  <PageTitle center title={<>{ownTitle()}</>} />
                  <p>
                    Hi {guardianFirst()}, Continue to sign in and {ownTask()}.
                    You do not need a password.
                  </p>
                </>
              }
            >
              <PageTitle
                center
                title={
                  <>
                    Hi {guardianFirst()}, {wardFirst()} needs you to{" "}
                    {waiverDue()
                      ? "sign their waiver"
                      : "agree to their code of conduct"}
                  </>
                }
              />
              <p>
                You are {wardFirst()}'s guardian. Tap Continue to read and{" "}
                {waiverDue() ? "sign" : "agree"}.
              </p>
            </Show>
            <Show when={link.data.signed_in_name}>
              <p>
                This device is signed in as {link.data.signed_in_name}.
                Continuing will sign them out and sign you in as{" "}
                {link.data.guardian_name}.
              </p>
            </Show>
            <Button
              id="guardian-continue"
              class="w-full sm:w-auto sm:self-start"
              disabled={busy()}
              onClick={proceed}
            >
              {busy() ? "Signing in…" : "Continue"}
            </Button>
            <Show when={error()}>
              <p role="alert" class="flex items-start gap-1.5 text-red-700">
                <Icon
                  path={exclamationTriangle}
                  class="mt-1 h-4 w-4 flex-none"
                  aria-hidden="true"
                />
                <span>{error()}</span>
              </p>
            </Show>
            <Show when={!link.data.for_self}>
              <p class="text-sm text-gray-700">
                Link sent to {link.data.guardian_email_masked}
              </p>
            </Show>
          </Card>
        </Show>
      </Show>
    </div>
  );
};

export default GuardianLink;
