import { useNavigate } from "@solidjs/router";
import { useQueryClient } from "@tanstack/solid-query";
import { user } from "solid-heroicons/solid";
import { createSignal, Show } from "solid-js";

import { apiError } from "../apiError";
import { useStore } from "../store";
import { fieldClass, fieldLabel } from "../ui";
import { errorText, getCookie } from "../utils";
import Breadcrumbs from "./Breadcrumbs";
import Button from "./ui/Button";
import Card from "./ui/Card";
import PageTitle from "./ui/PageTitle";

export default function MergeRequest() {
  const [store] = useStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [email, setEmail] = createSignal("");
  const [error, setError] = createSignal();
  const [busy, setBusy] = createSignal(false);

  const keeper = () => store?.data?.email || store?.data?.username;

  const submit = async event => {
    event.preventDefault();
    setBusy(true);
    setError();
    try {
      const response = await fetch("/api/merge-accounts", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken")
        },
        credentials: "same-origin",
        // The reason is asked for later, in the merge page's help dialog, and
        // only by the people who need it - so nothing to say here.
        body: JSON.stringify({ email: email(), note: "" })
      });
      if (!response.ok) {
        setError((await apiError(response)).message);
        return;
      }
      const data = await response.json();
      // The list and the Dashboard notice cache this for a minute; without
      // this the request just made is missing from both.
      queryClient.invalidateQueries({ queryKey: ["merge-accounts-mine"] });
      navigate(`/merge-accounts/${data.token}`);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div class="mx-auto max-w-xl px-4 py-8">
      <Breadcrumbs
        icon={user}
        pageList={[
          { url: "/merge-accounts", name: "Merge accounts" },
          { name: "New" }
        ]}
      />
      <PageTitle
        eyebrow="Account"
        title="Merge a duplicate account into this one"
        tone="indigo"
        quiet
      />
      <div
        id="merge-request-keeper"
        class="mb-4 rounded-2xl bg-field-indigo-50 p-4 text-sm text-gray-900"
      >
        <p class="font-bold text-field-indigo-500">
          You&apos;re signed in as {keeper()} — this is the account you&apos;ll
          keep.
        </p>
        <ul class="mt-2 list-disc space-y-1 pl-5 text-gray-700">
          <li>
            Subscriptions, registrations, payments and teams move across to it.
          </li>
          <li>Anything this account already has stays as it is.</li>
          <li>The other account is then deleted. This cannot be undone.</li>
          <li>
            To keep the other account instead, sign in to it and start from
            there.
          </li>
        </ul>
      </div>
      <Card as="form" onSubmit={submit} class="space-y-4">
        <label class="block">
          <span class={fieldLabel}>The other account&apos;s email address</span>
          <input
            id="merge-request-email"
            type="email"
            required
            class={`min-h-[44px] ${fieldClass}`}
            value={email()}
            onInput={e => setEmail(e.currentTarget.value)}
          />
        </label>
        <Button id="merge-request-submit" type="submit" disabled={busy()}>
          Continue
        </Button>
      </Card>
      <Show when={error()}>
        <p
          id="merge-request-error"
          role="alert"
          class="mt-4 rounded-xl bg-red-50 p-4 text-sm text-red-700"
        >
          {error()}
        </p>
      </Show>
    </div>
  );
}
