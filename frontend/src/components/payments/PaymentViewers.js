import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { createSignal, For, Show } from "solid-js";

import {
  addPaymentViewer,
  fetchPaymentViewers,
  removePaymentViewer,
  searchUsers
} from "../../queries";
import { fieldClass } from "../../ui";
import Button from "../ui/Button";
import Card from "../ui/Card";

const PaymentViewers = props => {
  const client = useQueryClient();
  const [text, setText] = createSignal("");
  const key = () => ["payment-viewers", props.slug];

  const viewers = createQuery(key, () => fetchPaymentViewers(props.slug), {
    retry: false
  });
  const found = createQuery(
    () => ["users", "search", text()],
    () => searchUsers(text()),
    {
      get enabled() {
        return text().trim().length > 2;
      }
    }
  );
  const done = rows => client.setQueryData(key(), rows);
  const add = createMutation(user => addPaymentViewer(props.slug, user.id), {
    onSuccess: rows => {
      done(rows);
      setText("");
    }
  });
  const remove = createMutation(
    user => removePaymentViewer(props.slug, user.id),
    {
      onSuccess: done
    }
  );

  const isViewer = id => (viewers.data ?? []).some(v => v.id === id);
  const failure = () => add.error ?? remove.error;
  const label = user => `${user.full_name ?? user.name} (${user.username})`;

  return (
    <Card as="section" aria-labelledby="viewers-title" class="space-y-4">
      <h2 id="viewers-title" class="text-lg font-bold text-gray-900">
        Who can see payments
      </h2>
      <Show when={viewers.isError}>
        <p role="alert" class="text-sm text-red-700">
          The list could not be loaded. Please try again in a moment.
        </p>
      </Show>
      <ul class="divide-y divide-gray-100">
        <For each={viewers.data ?? []}>
          {viewer => (
            <li class="flex min-h-[44px] items-center justify-between gap-3 py-1">
              <span class="text-sm text-gray-900">
                {viewer.name}
                <span class="block text-xs text-gray-600">
                  {viewer.username}
                </span>
                <Show when={viewer.is_manager}>
                  <span class="ml-2 rounded-full bg-gray-100 px-2 py-0.5 text-xs font-bold text-gray-800">
                    Manager
                  </span>
                </Show>
              </span>
              <Show when={!viewer.is_manager}>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Remove ${label(viewer)}`}
                  disabled={remove.isLoading}
                  onClick={() => {
                    add.reset();
                    remove.mutate(viewer);
                  }}
                >
                  Remove
                </Button>
              </Show>
            </li>
          )}
        </For>
      </ul>
      <div>
        <label for="viewer-search" class="text-sm font-semibold text-gray-900">
          Add someone by name
        </label>
        <input
          id="viewer-search"
          type="search"
          autocomplete="off"
          value={text()}
          onInput={e => setText(e.currentTarget.value)}
          class={`${fieldClass} mt-1`}
        />
        <p class="mt-1 text-xs text-gray-600">
          Type at least 3 letters. They need a Hub account.
        </p>
        <ul aria-label="Matching people" class="mt-1 divide-y divide-gray-100">
          <For each={text().trim().length > 2 ? (found.data ?? []) : []}>
            {user => (
              <li class="flex min-h-[44px] items-center justify-between gap-3 py-1">
                <span class="text-sm text-gray-900">
                  {user.full_name}
                  <span class="block text-xs text-gray-600">
                    {user.username}
                  </span>
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  aria-label={`Add ${label(user)}`}
                  disabled={isViewer(user.id) || add.isLoading}
                  onClick={() => {
                    remove.reset();
                    add.mutate(user);
                  }}
                >
                  {isViewer(user.id)
                    ? "Added"
                    : add.isLoading
                      ? "Adding…"
                      : "Add"}
                </Button>
              </li>
            )}
          </For>
        </ul>
      </div>
      <Show when={failure()}>
        <p role="alert" class="text-sm text-red-700">
          {failure().message}
        </p>
      </Show>
    </Card>
  );
};

export default PaymentViewers;
