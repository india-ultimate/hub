import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { For, Show } from "solid-js";

import { EmailLink, NoOneListed, termLabel } from "../../committees";
import { fetchCommittee } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import Error404 from "../Error404";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";
import Person from "./Person";

const CommitteeDetail = () => {
  const params = useParams();
  const query = createQuery(
    () => ["committee", params.slug],
    () => fetchCommittee(params.slug)
  );
  const committee = () => query.data;
  const past = () => [
    ...committee().past_roles.reduce((terms, role) => {
      const term = termLabel(role);
      return terms.set(term, [...(terms.get(term) ?? []), role]);
    }, new Map())
  ];

  return (
    <Show
      when={!query.isError}
      fallback={
        <Show
          when={query.error?.status === 404}
          fallback={
            <LoadError
              illustrated
              role="alert"
              message="Couldn't load this committee."
              onRetry={() => query.refetch()}
            />
          }
        >
          <Error404 />
        </Show>
      }
    >
      <Show when={query.isLoading}>
        <Loading
          label="Loading committee"
          class="container mx-auto max-w-3xl px-4 py-8"
        >
          <Bar class="h-5 w-28" />
          <Bar class="mb-2 mt-2 h-10 w-72 max-w-full" />
          <Bar class="h-7 w-96 max-w-full" />
          <Bar class="mt-6 h-48 w-full !rounded-xl" />
        </Loading>
      </Show>
      <Show when={committee()}>
        <div class="container mx-auto max-w-3xl px-4 py-8">
          <Button variant="ghost" size="sm" href="/committees">
            All committees
          </Button>
          <h1 class="mb-2 mt-4 font-display text-3xl font-extrabold text-gray-900 md:text-4xl">
            {committee().name}
            <Dot tone="indigo" />
          </h1>
          <Show when={committee().description}>
            <p class="text-lg text-gray-600">{committee().description}</p>
          </Show>
          <Show when={committee().email}>
            <EmailLink email={committee().email} />
          </Show>
          <Card as="section" class="mt-6" aria-labelledby="current-heading">
            <h2
              id="current-heading"
              class="mb-3 font-display text-xl font-bold text-gray-900"
            >
              Current members
            </h2>
            <ul class="space-y-3">
              <For each={committee().roles} fallback={<NoOneListed />}>
                {role => (
                  <li>
                    <Person role={role} />
                  </li>
                )}
              </For>
            </ul>
          </Card>
          <Show when={committee().past_roles.length}>
            <section class="mt-8" aria-labelledby="past-heading">
              <h2
                id="past-heading"
                class="mb-3 font-display text-xl font-bold text-gray-900"
              >
                Past members
              </h2>
              <For each={past()}>
                {([term, roles]) => (
                  <div class="mb-4">
                    <h3 class="mb-2 text-sm font-semibold text-gray-600">
                      {term}
                    </h3>
                    <ul class="space-y-3">
                      <For each={roles}>
                        {role => (
                          <li>
                            <Person role={role} />
                          </li>
                        )}
                      </For>
                    </ul>
                  </div>
                )}
              </For>
            </section>
          </Show>
        </div>
      </Show>
    </Show>
  );
};

export default CommitteeDetail;
