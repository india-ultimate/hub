import { createQuery } from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { arrowRight } from "solid-heroicons/outline";
import { For, Show } from "solid-js";

import { EmailLink, NoOneListed } from "../../committees";
import { fetchCommittees } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";
import Person from "./Person";

const EXECUTIVE_BOARD = "executive-board";

const CommitteeCard = props => (
  <Card
    as="section"
    class="flex flex-col"
    aria-labelledby={`committee-${props.committee.slug}`}
  >
    <h2
      id={`committee-${props.committee.slug}`}
      class="font-display text-xl font-bold text-gray-900"
    >
      {props.committee.name}
      <Dot tone="indigo" />
    </h2>
    <Show when={props.committee.description}>
      <p class="mt-1 text-sm text-gray-600">{props.committee.description}</p>
    </Show>
    <Show when={props.committee.email}>
      <EmailLink email={props.committee.email} />
    </Show>
    <ul class="mt-3 grow space-y-3">
      <For each={props.committee.roles} fallback={<NoOneListed />}>
        {role => (
          <li>
            <Person role={role} />
          </li>
        )}
      </For>
    </ul>
    <Button
      variant="ghost"
      size="sm"
      href={`/committees/${props.committee.slug}`}
      class="mt-4 self-start"
    >
      View committee
      <Icon path={arrowRight} class="h-4 w-4" aria-hidden="true" />
    </Button>
  </Card>
);

const Committees = () => {
  const [store] = useStore();
  const query = createQuery(() => ["committees"], fetchCommittees);
  const board = () => query.data?.find(c => c.slug === EXECUTIVE_BOARD);
  const others = () => query.data?.filter(c => c.slug !== EXECUTIVE_BOARD);

  return (
    <div class="container mx-auto px-4 py-8">
      <PageTitle
        title="Committees"
        tone="indigo"
        sub="The people who run India Ultimate."
        actions={
          <Show when={store.data?.is_staff}>
            <Button variant="ghost" size="sm" href="/committees/manage">
              Manage committees
            </Button>
          </Show>
        }
      />
      <Show when={query.isLoading}>
        <Loading label="Loading committees">
          <Bar class="mb-4 h-5 w-32" />
          <div class="mb-8 grid grid-cols-2 gap-4 md:grid-cols-4">
            <Bar class="h-[170px] w-full !rounded-xl" />
            <Bar class="h-[170px] w-full !rounded-xl" />
            <Bar class="h-[170px] w-full !rounded-xl" />
            <Bar class="h-[170px] w-full !rounded-xl" />
          </div>
          <div class="grid gap-4 lg:grid-cols-2">
            <Bar class="h-56 w-full !rounded-xl" />
            <Bar class="h-56 w-full !rounded-xl" />
          </div>
        </Loading>
      </Show>
      <Show when={query.isError}>
        <LoadError
          illustrated
          role="alert"
          message="Couldn't load the committees."
          onRetry={() => query.refetch()}
        />
      </Show>
      <Show when={board()}>
        <section class="mb-8" aria-labelledby="executive-board">
          <h2
            id="executive-board"
            class="mb-4 text-xs font-bold uppercase tracking-wider text-field-indigo-700"
          >
            {board().name}
          </h2>
          <ul class="stagger grid grid-cols-2 gap-4 md:grid-cols-4">
            <For each={board().roles} fallback={<NoOneListed />}>
              {role => (
                <Card as="li" class="!p-4">
                  <Person role={role} stacked />
                </Card>
              )}
            </For>
          </ul>
        </section>
      </Show>
      <div class="stagger grid gap-4 lg:grid-cols-2">
        <For each={others()}>
          {committee => <CommitteeCard committee={committee} />}
        </For>
      </div>
    </div>
  );
};

export default Committees;
