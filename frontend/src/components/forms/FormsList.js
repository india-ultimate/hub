import { A } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { clock, documentText, lockClosed } from "solid-heroicons/solid";
import { For, Show, Suspense } from "solid-js";

import { inr } from "../../money";
import { fetchForms } from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { stripHtml } from "../../text";
import { chip, chipTone } from "../../ui";
import Breadcrumbs from "../Breadcrumbs";
import Button from "../ui/Button";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";
import { chipText, closingState, closingTone } from "./closing";

const FormsSkeleton = () => (
  <Loading label="Loading forms" class="space-y-3">
    <Bar class="h-24 w-full !rounded-2xl" />
    <Bar class="h-24 w-full !rounded-2xl" />
    <Bar class="h-24 w-full !rounded-2xl" />
  </Loading>
);

const FormsList = () => {
  const [store] = useStore();
  const query = createQuery(() => ["forms"], fetchForms, {
    refetchOnWindowFocus: false
  });

  return (
    <div class="mx-auto max-w-3xl pb-24">
      <Breadcrumbs
        icon={documentText}
        pageList={[{ url: "/dashboard", name: "Dashboard" }, { name: "Forms" }]}
      />
      <PageTitle
        title="Forms"
        sub="Sign-ups and questionnaires from India Ultimate."
        actions={
          <Show when={store.data.can_create_forms}>
            <Button href="/forms/new">New form</Button>
          </Show>
        }
      />

      <Suspense fallback={<FormsSkeleton />}>
        <Show when={!query.isLoading} fallback={<FormsSkeleton />}>
          <Show
            when={query.data?.length}
            fallback={
              <Show
                when={!query.isError}
                fallback={
                  <LoadError
                    illustrated
                    role="alert"
                    message="The forms could not be loaded."
                    onRetry={() => query.refetch()}
                  />
                }
              >
                <EmptyState title="No forms available" />
              </Show>
            }
          >
            <ul class="stagger space-y-3">
              <For each={query.data}>
                {form => (
                  <li>
                    <Card class="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                      <div class="min-w-0 break-words">
                        <div class="flex flex-wrap items-center gap-2">
                          <A
                            href={`/forms/${form.slug}`}
                            class="inline-flex min-h-[44px] items-center font-display text-lg font-bold text-gray-900 hover:text-field-indigo-500 hover:underline"
                          >
                            {form.title}
                          </A>
                          <Show when={form.payment_amount}>
                            <span
                              class={clsx(
                                chip,
                                "bg-field-marigold-50 text-field-marigold-700"
                              )}
                            >
                              {inr(form.payment_amount)}
                            </span>
                          </Show>
                          <Show when={form.closes_at && form.is_active}>
                            {(() => {
                              const state = closingState(form.closes_at).state;
                              return (
                                <span
                                  class={clsx(
                                    chip,
                                    state === "closed"
                                      ? chipTone.done
                                      : closingTone[state]
                                  )}
                                >
                                  <Icon
                                    path={
                                      state === "closed" ? lockClosed : clock
                                    }
                                    class="h-3.5 w-3.5"
                                    aria-hidden="true"
                                  />
                                  {chipText(form.closes_at)}
                                </span>
                              );
                            })()}
                          </Show>
                          <Show when={!form.is_active}>
                            <span class={clsx(chip, chipTone.done)}>
                              Inactive
                            </span>
                          </Show>
                        </div>
                        <Show when={form.description}>
                          <p class="mt-1 line-clamp-2 text-sm text-gray-600">
                            {stripHtml(form.description)}
                          </p>
                        </Show>
                      </div>
                      <Show when={form.can_manage}>
                        <div class="flex shrink-0 flex-wrap gap-2">
                          <Button
                            variant="ghost"
                            size="sm"
                            href={`/forms/${form.slug}/edit`}
                          >
                            Edit
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            href={`/forms/${form.slug}/responses`}
                          >
                            Responses
                          </Button>
                        </div>
                      </Show>
                    </Card>
                  </li>
                )}
              </For>
            </ul>
          </Show>
        </Show>
      </Suspense>
    </div>
  );
};

export default FormsList;
