import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { plus } from "solid-heroicons/outline";
import { Show } from "solid-js";

import { fetchUser } from "../../queries";
import Button from "../ui/Button";
import Card from "../ui/Card";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";
import TicketList from "./TicketList";

const Tickets = () => {
  const userQuery = createQuery(() => ["me"], fetchUser);
  const signedOut = () =>
    !userQuery.error ||
    userQuery.error.signedOut ||
    userQuery.error.message === "Not authenticated";

  return (
    <div class="mx-auto max-w-5xl">
      <PageTitle
        title="Help tickets"
        sub="Ask a question, report a problem or make a request. If someone has already asked, upvote their ticket instead."
        actions={
          <Show when={userQuery.data}>
            <Show when={userQuery.data.is_staff}>
              <Button variant="ghost" href="/tickets/stats">
                Stats
              </Button>
              <Button variant="ghost" href="/tickets/manage">
                Manage
              </Button>
            </Show>
            <Button href="/tickets/new">
              <Icon path={plus} class="h-5 w-5" aria-hidden="true" />
              New ticket
            </Button>
          </Show>
        }
      />

      <Show when={userQuery.data}>
        <TicketList user={userQuery.data} />
      </Show>
      <Show when={userQuery.isError && !signedOut()}>
        <LoadError
          illustrated
          role="alert"
          error={userQuery.error}
          onRetry={() => userQuery.refetch()}
        />
      </Show>
      <Show when={!userQuery.isLoading && !userQuery.data && signedOut()}>
        <Card>
          <h2 class="font-display text-lg font-bold text-gray-900">
            Sign in to get help
          </h2>
          <p class="mt-1 text-sm text-gray-600">
            You need to be signed in to see tickets and ask for help.
          </p>
          <Button href="/login" class="mt-4">
            Sign in
          </Button>
        </Card>
      </Show>
    </div>
  );
};

export default Tickets;
