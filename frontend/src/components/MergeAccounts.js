import { A, useParams, useSearchParams } from "@solidjs/router";
import { createQuery, useQueryClient } from "@tanstack/solid-query";
import clsx from "clsx";
import { createSignal, For, Index, Show } from "solid-js";

import {
  backLink,
  chip,
  chipTone,
  fieldClass,
  fieldLabel as labelClass,
  table
} from "../ui";
import { getCookie } from "../utils";
import Modal from "./Modal";
import Button from "./ui/Button";
import Card from "./ui/Card";
import PageTitle from "./ui/PageTitle";

const fetchCluster = async token => {
  const response = await fetch(`/api/merge-accounts/${token}`, {
    credentials: "same-origin"
  });
  if (!response.ok) throw new Error("This link is not valid any more");
  return response.json();
};

const TRY_AGAIN = "Something went wrong. Please try again.";

// A 4xx carries a message written for people; a 5xx page, a proxy error or
// a dropped connection does not, and its parser error would mean nothing.
const post = async (path, body) => {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: body ? JSON.stringify(body) : undefined
    });
  } catch {
    throw new Error(TRY_AGAIN);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(
      (response.status < 500 && data?.message) || TRY_AGAIN
    );
    throw error;
  }
  return data;
};

const FIELD_LABELS = {
  first_name: "First name",
  last_name: "Last name",
  phone: "Phone",
  date_of_birth: "Date of birth",
  gender: "Gender",
  match_up: "Match up",
  other_gender: "Gender (self-described)",
  city: "City",
  state_ut: "State / UT",
  occupation: "Occupation",
  educational_institution: "Institution",
  profile_pic_url: "Profile picture",
  not_in_india: "Living outside India"
};

// ponytail: codes like gender show raw. Add a display map if people ask.
const fieldLabel = field =>
  FIELD_LABELS[field] ||
  field.replace(/_/g, " ").replace(/^./, c => c.toUpperCase());

const isBlank = value => value === null || value === undefined || value === "";

/** Fields where two of the chosen accounts hold different answers. A blank
 *  against a value is not a disagreement - the merge already takes the one
 *  that is filled in. */
const conflictsBetween = members => {
  const withProfile = members.filter(m => m && m.profile);
  if (withProfile.length < 2) return [];

  const fields = new Set(withProfile.flatMap(m => Object.keys(m.profile)));
  const found = [];

  for (const field of fields) {
    const options = [];
    for (const member of withProfile) {
      const value = member.profile[field];
      if (isBlank(value)) continue;
      const seen = options.find(o => String(o.value) === String(value));
      if (seen) seen.members.push(member);
      else options.push({ value, members: [member] });
    }
    if (options.length > 1) found.push({ field, options });
  }

  return found.sort((a, b) => a.field.localeCompare(b.field));
};

const STATE_BADGES = {
  open: ["Not confirmed", "done"],
  verified: ["Ready to merge", "green"],
  "pending-staff": ["With our team", "live"],
  rejected: ["Our team couldn't confirm it", "red"],
  merged: ["Merged", "indigo"],
  "merged-elsewhere": ["Merged elsewhere", "done"],
  gone: ["Account deleted", "done"]
};

// Every badge carries words of its own: colour alone never says what a row
// is, for anyone who can't tell these colours apart.
const stateBadge = row => {
  if (row.is_yours) return ["You keep this one", "green"];
  if (row.state === "merged" && row.merged_into_you)
    return ["Merged into yours", "indigo"];
  return STATE_BADGES[row.state] || [row.state, "done"];
};

const ERROR_NOTE = "rounded-xl bg-red-50 p-3 text-sm text-red-700";

const FINISHED_NOTE = "mb-4 rounded-xl p-4 font-semibold";
const finishedTone = status =>
  status === "Dismissed"
    ? "bg-gray-100 text-gray-900"
    : "bg-field-green-50 text-field-green-700";

// Why a row confirmed itself (spec §3): a row can turn Confirmed on page
// load just by sharing an inbox with the keeper, which is correct but
// unexplained without this.
const PROOF_WORDS = {
  "same-inbox": "same inbox",
  "email-code": "code",
  staff: "our team"
};

const proofReason = row =>
  row.state === "verified" ? PROOF_WORDS[row.proof] : undefined;

function Row(props) {
  const [code, setCode] = createSignal("");
  const [note, setNote] = createSignal("");
  const [picked, setPicked] = createSignal({});
  // One dialog is open at a time, so one error signal serves all three.
  const [modalError, setModalError] = createSignal("");
  let confirmRef, codeRef, helpRef;
  // Set when a dialog's action was refused: the page is refreshed once the
  // person has read the error and closed the dialog, however they close it.
  let stale = false;
  const failed = failure => {
    stale = true;
    setModalError(failure.message);
  };
  const dialog = assign => element => {
    assign(element);
    element.addEventListener("close", () => {
      if (stale) props.refresh();
      stale = false;
    });
  };

  const row = () => props.row;
  const canAct = () => props.canAct && !row().is_yours;
  const actionable = () =>
    canAct() && ["open", "rejected", "pending-staff"].includes(row().state);

  const conflicts = () => conflictsBetween([props.you, row()]);
  const defaultFor = conflict => {
    const mine = conflict.options.find(o => o.members.some(m => m.is_yours));
    return String((mine || conflict.options[0]).value);
  };
  const selectionFor = c => picked()[c.field] ?? defaultFor(c);
  // A choice is always one of the two accounts' own values (design: no
  // free-text "something else" - they can edit their profile afterwards).
  const valueFor = c => {
    const option = c.options.find(o => String(o.value) === selectionFor(c));
    return option ? option.value : c.options[0].value;
  };
  // A blank answer is left out entirely; the server refuses one anyway.
  const resolved = () =>
    Object.fromEntries(
      conflicts()
        .map(c => [c.field, valueFor(c)])
        .filter(([, value]) => !isBlank(value))
    );

  const act = (path, body, options) =>
    props.act(path, { user_id: row().user_id, ...body }, options);

  const openConfirm = () => {
    setModalError("");
    confirmRef.showModal();
  };

  // Opening the dialog is what sends the code: the dialog exists to collect
  // the code, and asking for one nobody sent would be a dead end.
  const openCode = async () => {
    setModalError("");
    codeRef.showModal();
    const failure = await act("code", {}, { silent: true });
    if (failure) failed(failure);
  };

  const doVerify = async () => {
    setModalError("");
    const failure = await act("verify", { code: code() }, { silent: true });
    if (failure) failed(failure);
    else codeRef.close();
  };

  const openHelp = () => {
    setModalError("");
    helpRef.showModal();
  };

  const doHelp = async () => {
    setModalError("");
    const failure = await act("staff", { note: note() }, { silent: true });
    if (failure) failed(failure);
    else helpRef.close();
  };

  // Always confirms through the dialog, even with nothing to pick between
  // (owner decision) - an irreversible action gets a confirmation either way.
  // A failure here is the modal's own to show - silent skips the page-level
  // error, so nothing is left behind once the dialog closes, however it closes.
  const doMerge = async () => {
    setModalError("");
    const failure = await props.act(
      "confirm",
      { absorb_user_id: row().user_id, resolved: resolved() },
      { silent: true }
    );
    if (!failure) {
      confirmRef.close();
      return;
    }
    failed(failure);
  };

  return (
    <tr
      id={`merge-row-${row().row_id}`}
      class="bg-white align-top max-md:block max-md:py-2"
    >
      <td class="break-all px-4 py-3 font-mono text-sm text-gray-900 max-md:block max-md:pb-1">
        {row().email}
        <Show when={row().last_seen}>
          <span class="block font-sans text-xs text-gray-600">
            last signed in {row().last_seen}
          </span>
        </Show>
      </td>
      <td class="px-4 py-3 text-sm max-md:block max-md:py-1">
        <span
          id={`merge-state-${row().row_id}`}
          data-state={row().state}
          class={clsx(chip, chipTone[stateBadge(row())[1]])}
        >
          {stateBadge(row())[0]}
          <Show when={proofReason(row())}>
            <span id={`merge-proof-${row().row_id}`} class="font-semibold">
              · {proofReason(row())}
            </span>
          </Show>
        </span>
      </td>
      <td class="px-4 py-3 max-md:block max-md:pt-1">
        <div class="flex flex-wrap gap-2">
          <Show when={actionable()}>
            <Button
              size="sm"
              id={`merge-send-code-${row().row_id}`}
              disabled={props.busy}
              onClick={openCode}
            >
              Send code to email
            </Button>
          </Show>
          {/* Confirmed rows too: a merge with a guardian linked is staff's call. */}
          <Show
            when={
              (actionable() || (canAct() && row().verified_for_you)) &&
              row().state !== "pending-staff"
            }
          >
            <Button
              size="sm"
              id={`merge-staff-open-${row().row_id}`}
              onClick={openHelp}
              variant="ghost"
            >
              Request help
            </Button>
          </Show>
          <Show when={canAct() && row().verified_for_you}>
            <Button
              size="sm"
              id={`merge-confirm-${row().row_id}`}
              disabled={props.busy}
              onClick={openConfirm}
              aria-label={`Merge ${row().email} into your account`}
            >
              Merge
            </Button>
          </Show>
        </div>

        <Show when={actionable()}>
          <Modal
            ref={dialog(el => (codeRef = el))}
            title="Confirm this email"
            close={() => codeRef.close()}
          >
            <Show
              when={!modalError()}
              fallback={
                <p
                  id={`merge-code-error-${row().row_id}`}
                  role="alert"
                  class={ERROR_NOTE}
                >
                  {modalError()}
                </p>
              }
            >
              <p class="text-sm text-gray-700">
                We&apos;ve sent a 6-digit code to the address we have for that
                account.
              </p>
            </Show>
            <label class="mt-3 block text-sm text-gray-700">
              <span class={labelClass}>6-digit code</span>
              <input
                id={`merge-code-${row().row_id}`}
                inputmode="numeric"
                autocomplete="one-time-code"
                class={`mt-1 ${fieldClass}`}
                value={code()}
                onInput={e => setCode(e.currentTarget.value)}
              />
            </label>
            <div class="mt-4 flex justify-end gap-2">
              <Button
                id={`merge-code-cancel-${row().row_id}`}
                type="button"
                onClick={() => codeRef.close()}
                variant="ghost"
              >
                Cancel
              </Button>
              <Button
                id={`merge-verify-${row().row_id}`}
                type="button"
                disabled={props.busy || !code().trim()}
                onClick={doVerify}
              >
                Confirm
              </Button>
            </div>
          </Modal>

          <Modal
            ref={dialog(el => (helpRef = el))}
            title="Ask our team for help"
            close={() => helpRef.close()}
          >
            <label class="block text-sm text-gray-700">
              <span class={labelClass}>
                Why can&apos;t you reach this inbox?
              </span>
              <textarea
                id={`merge-staff-note-${row().row_id}`}
                rows="3"
                class={`mt-1 ${fieldClass}`}
                value={note()}
                onInput={e => setNote(e.currentTarget.value)}
              />
            </label>
            <Show when={modalError()}>
              <p
                id={`merge-staff-error-${row().row_id}`}
                role="alert"
                class={`mt-2 ${ERROR_NOTE}`}
              >
                {modalError()}
              </p>
            </Show>
            <div class="mt-4 flex justify-end gap-2">
              <Button
                id={`merge-staff-cancel-${row().row_id}`}
                type="button"
                onClick={() => helpRef.close()}
                variant="ghost"
              >
                Cancel
              </Button>
              <Button
                id={`merge-staff-send-${row().row_id}`}
                type="button"
                disabled={props.busy}
                onClick={doHelp}
              >
                Ask our team
              </Button>
            </div>
          </Modal>
        </Show>

        <Show when={canAct() && row().verified_for_you}>
          <Modal
            ref={dialog(el => (confirmRef = el))}
            title="Confirm merge"
            close={() => confirmRef.close()}
          >
            <p class="text-sm text-gray-700">
              Merging <span class="break-all font-medium">{row().email}</span>{" "}
              into your account.
            </p>
            <Show when={conflicts().length > 0}>
              <div class="mt-3">
                <p class="mb-2 text-sm text-gray-700">
                  These differ. Pick what&apos;s right:
                </p>
                <For each={conflicts()}>
                  {conflict => (
                    <fieldset
                      id={`merge-field-${row().row_id}-${conflict.field}`}
                      class="mb-2 rounded-xl border border-gray-200 p-2"
                    >
                      <legend class="px-1 text-xs font-bold text-gray-900">
                        {fieldLabel(conflict.field)}
                      </legend>
                      <For each={conflict.options}>
                        {(option, index) => (
                          <label class="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-lg p-2 text-sm text-gray-900 hover:bg-gray-50">
                            <input
                              type="radio"
                              id={`merge-option-${row().row_id}-${
                                conflict.field
                              }-${index()}`}
                              name={`merge-field-${row().row_id}-${
                                conflict.field
                              }`}
                              class="h-5 w-5 shrink-0 accent-field-indigo-500 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
                              checked={
                                selectionFor(conflict) === String(option.value)
                              }
                              onChange={() =>
                                setPicked({
                                  ...picked(),
                                  [conflict.field]: String(option.value)
                                })
                              }
                            />
                            {String(option.value)}
                          </label>
                        )}
                      </For>
                    </fieldset>
                  )}
                </For>
              </div>
            </Show>
            <p class="mt-3 rounded-xl bg-red-50 p-3 text-sm font-semibold text-red-700">
              This can&apos;t be undone.
            </p>
            <Show when={modalError()}>
              <p
                id={`merge-modal-error-${row().row_id}`}
                role="alert"
                class={`mt-2 ${ERROR_NOTE}`}
              >
                {modalError()}
              </p>
            </Show>
            <div class="mt-4 flex justify-end gap-2">
              <Button
                id={`merge-modal-cancel-${row().row_id}`}
                type="button"
                onClick={() => confirmRef.close()}
                variant="ghost"
              >
                Cancel
              </Button>
              <Button
                id={`merge-modal-confirm-${row().row_id}`}
                variant="danger"
                disabled={props.busy}
                onClick={doMerge}
              >
                Merge
              </Button>
            </div>
          </Modal>
        </Show>
      </td>
    </tr>
  );
}

export default function MergeAccounts() {
  const params = useParams();
  const queryClient = useQueryClient();
  const [searchParams] = useSearchParams();
  const [error, setError] = createSignal();
  const [notice, setNotice] = createSignal();
  const [busy, setBusy] = createSignal(false);
  // The email's old dismiss link opens the confirmation, never acts on load.
  const [confirmingDismiss, setConfirmingDismiss] = createSignal(
    Boolean(searchParams.dismiss)
  );

  const query = createQuery(
    () => ["merge-cluster", params.token],
    () => fetchCluster(params.token)
  );

  const data = () => query.data;
  const signedIn = () => data()?.signed_in_as != null;
  const you = () => (data()?.rows || []).find(r => r.is_yours);
  const finished = () =>
    data()?.status === "Resolved" || data()?.status === "Dismissed";

  const refresh = async () => {
    await query.refetch();
    // Every action here can change what the merge list (and the Dashboard
    // notice, which shares this key) should show for this group - confirm,
    // dismiss, verify and staff all change status or who's left to act.
    // Invalidate here, once, rather than in each caller.
    queryClient.invalidateQueries({ queryKey: ["merge-accounts-mine"] });
  };

  // A refusal usually means the group moved on without us (merged
  // elsewhere, closed, expired), so refresh after one too, or the page
  // keeps offering buttons that will fail. A silent failure belongs to a
  // dialog, and refreshing could unmount it along with its error, so the
  // dialog refreshes once it closes instead.
  const act = async (action, body, { silent } = {}) => {
    setBusy(true);
    setError();
    setNotice();
    let failure;
    try {
      const result = await post(
        `/api/merge-accounts/${params.token}/${action}`,
        body
      );
      if (result?.message) setNotice(result.message);
      await refresh();
    } catch (e) {
      failure = e;
      if (!silent) {
        setError(e.message);
        await refresh();
      }
    }
    setBusy(false);
    return failure;
  };

  // Signed in to none of these accounts: sign out and come back through
  // the login, which returns here.
  const signOut = async () => {
    try {
      await post("/api/logout");
      window.location = `/login?redirect=${encodeURIComponent(
        `/merge-accounts/${params.token}`
      )}`;
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div class="mx-auto max-w-3xl px-4 py-8">
      <PageTitle eyebrow="Account" title="Merge your accounts" tone="indigo" />

      <Show when={query.isLoading}>
        <p class="text-gray-600">Loading…</p>
      </Show>
      <Show when={query.isError}>
        <p id="merge-link-invalid" class={ERROR_NOTE}>
          This link is not valid any more.
        </p>
      </Show>

      <Show when={query.isSuccess}>
        {/* signed_in_as is only set when the viewer is both signed in and a
            member of this group (see _serialize) - a link-holder with no
            session, or someone signed into an unrelated account, has no
            list of their own to go back to. */}
        <Show when={signedIn()}>
          <A
            id="merge-back-to-list"
            href="/merge-accounts"
            class={`mb-4 inline-flex min-h-[44px] items-center text-sm ${backLink}`}
          >
            Back to your merges
          </A>
        </Show>
        <Show when={!finished()}>
          <p id="merge-intro" class="mb-4 text-gray-700">
            {data().is_requester
              ? "You asked to merge these accounts."
              : data().origin === "requested"
                ? "Someone asked to merge these accounts."
                : "These accounts look like yours."}
          </p>
        </Show>

        <Show
          when={
            finished() &&
            (data().rows.length === 0 || data().status === "Resolved")
          }
        >
          <p
            id="merge-finished"
            class={`${FINISHED_NOTE} ${finishedTone(data().status)}`}
          >
            {data().status === "Dismissed"
              ? "Someone in this group said these aren't the same person."
              : data().anything_merged
                ? "These accounts were merged."
                : "These accounts were sorted out."}
          </p>
        </Show>
        <Show when={data().status === "Dismissed" && data().rows.length > 0}>
          <p
            id="merge-finished"
            class={`${FINISHED_NOTE} ${finishedTone(data().status)}`}
          >
            {data().cancelled_by_you
              ? "You cancelled this merge request."
              : "Someone in this group said these aren't the same person."}
          </p>
        </Show>

        <Show when={data().signed_in_elsewhere && !finished()}>
          <Card
            id="merge-wrong-account"
            class="mb-4 !border-field-marigold-500 !bg-field-marigold-50"
          >
            <p class="mb-3 text-gray-900">
              You&apos;re signed in as {data().signed_in_elsewhere} — not one of
              these accounts.
            </p>
            <Button id="merge-sign-out" onClick={signOut}>
              Sign out
            </Button>
          </Card>
        </Show>

        <Show when={!signedIn() && !data().signed_in_elsewhere && !finished()}>
          <Card id="merge-sign-in-prompt" class="mb-4 text-center">
            <Button
              as="a"
              id="merge-login-link"
              href={`/login?redirect=${encodeURIComponent(
                `/merge-accounts/${params.token}`
              )}`}
            >
              Sign in
            </Button>
            <p class="mt-2 text-sm text-gray-600">
              You&apos;ll come back here.
            </p>
          </Card>
        </Show>

        <Show when={data().rows.length > 0}>
          <div class={`mb-4 ${table.wrap}`}>
            <table
              id="merge-table"
              class={`${table.table} max-md:block max-md:[&_tbody]:block max-md:[&_thead]:hidden`}
            >
              <thead class="bg-gray-50 text-xs uppercase tracking-wider text-gray-600">
                <tr>
                  <th class="px-4 py-3 font-semibold">Account</th>
                  <th class="px-4 py-3 font-semibold">Status</th>
                  <th class="px-4 py-3 font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody class={table.body}>
                {/* Index, not For: a refetch hands back fresh row objects,
                    and For would rebuild each <tr> and slam any dialog the
                    person has open. Index keeps the row and updates it. */}
                <Index each={data().rows}>
                  {row => (
                    <Row
                      row={row()}
                      you={you()}
                      canAct={data().can_act}
                      busy={busy()}
                      act={act}
                      refresh={refresh}
                    />
                  )}
                </Index>
              </tbody>
            </table>
          </div>
        </Show>

        <Show when={signedIn() && !finished() && !data().can_act}>
          <p class="text-sm text-gray-600">
            This link has expired. You can still see where things stand.{" "}
            <A
              id="merge-start-again"
              href="/merge-accounts/new"
              class={`inline-flex min-h-[44px] items-center ${backLink}`}
            >
              Start again
            </A>
          </p>
        </Show>

        <Show when={signedIn() && !finished()}>
          <Show
            when={confirmingDismiss()}
            fallback={
              <button
                id="merge-dismiss-button"
                onClick={() => setConfirmingDismiss(true)}
                class="mt-2 inline-flex min-h-[44px] items-center rounded-lg text-sm font-semibold text-gray-600 underline hover:text-gray-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
              >
                {data().is_requester
                  ? "Cancel this request"
                  : "These aren't the same person"}
              </button>
            }
          >
            <Card class="mt-2">
              <p class="mb-3 text-sm text-gray-700">
                {data().is_requester
                  ? "Cancel this merge request?"
                  : "End this for everyone? We won't ask again."}
              </p>
              <Button
                id="merge-dismiss-confirm"
                variant="danger"
                size="sm"
                disabled={busy()}
                onClick={() => act("dismiss")}
              >
                Yes
              </Button>
            </Card>
          </Show>
        </Show>

        <Show when={signedIn() && !finished() && data().can_act}>
          <p
            id="merge-help-note"
            class="mt-4 border-t border-gray-200 pt-4 text-sm text-gray-600"
          >
            Asking for help sends the request to our Ops team, who will approve
            or reject it.
          </p>
        </Show>
      </Show>

      <Show when={notice()}>
        <p
          id="merge-notice"
          class="mt-4 rounded-xl bg-field-green-50 p-3 text-sm font-semibold text-field-green-700"
        >
          {notice()}
        </p>
      </Show>
      <Show when={error()}>
        <p id="merge-error" role="alert" class={`mt-4 ${ERROR_NOTE}`}>
          {error()}
        </p>
      </Show>
    </div>
  );
}
