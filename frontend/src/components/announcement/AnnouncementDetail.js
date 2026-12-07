import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import DOMPurify from "dompurify";
import { Icon } from "solid-heroicons";
import {
  arrowRight,
  calendarDays,
  eye,
  eyeSlash,
  lockClosed,
  tag
} from "solid-heroicons/solid";
import { createEffect, createSignal, onCleanup, Show } from "solid-js";
import { render } from "solid-js/web";

import { postProse } from "../../announcements";
import { getAnnouncementTypeLabel } from "../../colors";
import { dayYear } from "../../homeTones";
import { fetchAnnouncement } from "../../queries";
import { Bar, Circle, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { chip, chipTone, typeChip } from "../../ui";
import ErrorAlert from "../alerts/Error";
import Button from "../ui/Button";
import Card from "../ui/Card";
import Dot from "../ui/Dot";
import Comments from "./Comments";
import CopyButton from "./CopyButton";
import KeyDatesBox from "./KeyDatesBox";
import ReactionBar from "./ReactionBar";

export default function AnnouncementDetail() {
  const [store, { authPending }] = useStore();
  const params = useParams();

  const query = createQuery(
    () => ["announcement", params.slug],
    () => fetchAnnouncement(params.slug)
  );

  // A signal, not a plain ref: the post renders after its data arrives.
  const [contentRef, setContentRef] = createSignal();

  // Each code block in a post, often a prompt to paste into an AI agent, gets a
  // copy button; they are unmounted with the content they belong to.
  const addCopyButton = pre => {
    if (pre.parentElement?.dataset.copyable) return () => {};
    const box = document.createElement("div");
    box.dataset.copyable = "true";
    box.className = "relative";
    pre.replaceWith(box);
    box.append(pre);
    return render(() => <CopyButton text={() => pre.innerText} />, box);
  };

  createEffect(() => {
    // When content loads, ensure tables are wide enough to trigger horizontal scroll if needed
    const content = contentRef();
    if (content && query.data) {
      const tables = content.querySelectorAll("table");
      tables.forEach(t => {
        if (t.parentElement.dataset.scroll) return;
        const box = document.createElement("div");
        box.className = "overflow-x-auto";
        box.dataset.scroll = "true";
        t.classList.add("min-w-full");
        t.replaceWith(box);
        box.append(t);
      });
      const unmount = [...content.querySelectorAll("pre")].map(addCopyButton);
      onCleanup(() => unmount.forEach(dispose => dispose()));
    }
  });

  const formatDate = dayYear;

  return (
    <div class="mx-auto max-w-3xl">
      <Show
        when={store.loggedIn}
        fallback={
          <Show
            when={!authPending()}
            fallback={
              <Loading label="Loading sign-in status">
                <Bar class="h-10 w-full" />
              </Loading>
            }
          >
            <Card class="mx-auto max-w-md text-center">
              <Icon
                path={lockClosed}
                class="mx-auto h-10 w-10 text-field-indigo-500"
              />
              <h2 class="mt-3 font-display text-xl font-bold text-gray-900">
                Sign in to read this announcement
              </h2>
              <Button
                href={`/login?redirect=/announcement/${params.slug}`}
                class="mt-5 w-full sm:w-auto"
              >
                Sign in
              </Button>
            </Card>
          </Show>
        }
      >
        <div class="mb-6 flex items-center justify-between gap-2">
          <Button href="/announcements" variant="ghost" size="sm">
            ← All announcements
          </Button>
          <Show when={query.data?.can_manage}>
            <Button
              href={`/announcement/${params.slug}/edit`}
              variant="ghost"
              size="sm"
            >
              Edit
            </Button>
          </Show>
        </div>
        <Show
          when={query.data}
          fallback={
            <Show
              when={query.isLoading}
              fallback={
                <ErrorAlert
                  error={query.error}
                  onRetry={() => query.refetch()}
                />
              }
            >
              <Loading label="Loading announcement">
                <Bar class="mb-4 h-5 w-24 !rounded-full" />
                <Bar class="mb-3 h-9 w-3/4" />
                <div class="mb-6 flex items-center gap-2">
                  <Circle class="h-8 w-8" />
                  <Bar class="h-4 w-32" />
                </div>
                <Bar class="h-64 w-full !rounded-lg" />
              </Loading>
            </Show>
          }
        >
          <article>
            <div class="mb-3 flex flex-wrap items-center gap-2">
              <span class={clsx(chip, typeChip)}>
                <Icon path={tag} class="h-3 w-3" />
                {getAnnouncementTypeLabel(query.data.type)}
              </span>
              <Show when={!query.data.is_published}>
                <span class={clsx(chip, chipTone.done)}>
                  <Icon path={eyeSlash} class="h-3 w-3" />
                  Draft
                </span>
              </Show>
              <Show when={query.data.is_members_only}>
                <span class={clsx(chip, chipTone.live)}>
                  <Icon path={eye} class="h-3 w-3" />
                  Members only
                </span>
              </Show>
            </div>
            <h1 class="mb-3 font-display text-3xl font-extrabold text-gray-900 [overflow-wrap:anywhere] [text-wrap:balance] md:text-4xl">
              {query.data.title}
              <Dot tone="peacock" />
            </h1>
            <div class="mb-6 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-gray-600">
              <div class="flex items-center gap-2">
                <Show
                  when={query.data.author_profile_pic_url}
                  fallback={
                    <div class="flex h-8 w-8 items-center justify-center rounded-full bg-field-indigo-50 text-xs font-bold text-field-indigo-500">
                      {query.data.author.first_name?.[0]}
                      {query.data.author.last_name?.[0]}
                    </div>
                  }
                >
                  <img
                    src={query.data.author_profile_pic_url}
                    alt={`${query.data.author.first_name} ${query.data.author.last_name}`}
                    class="h-8 w-8 rounded-full object-cover"
                    loading="lazy"
                  />
                </Show>
                <span class="font-semibold text-gray-900">
                  {query.data.author.first_name} {query.data.author.last_name}
                </span>
              </div>
              <div class="flex items-center gap-1">
                <Icon path={calendarDays} class="h-4 w-4" />
                <span>{formatDate(query.data.created_at)}</span>
              </div>
            </div>

            <Show
              when={query.data.can_read}
              fallback={
                <Card class="text-center">
                  <Icon
                    path={lockClosed}
                    class="mx-auto h-10 w-10 text-field-indigo-500"
                  />
                  <h2 class="mt-3 font-display text-xl font-bold text-gray-900">
                    Members only
                  </h2>
                  <p class="mt-1 text-gray-600">
                    This announcement is for members only.
                  </p>
                  <Button href="/dashboard" class="mt-5 w-full sm:w-auto">
                    Become a member
                  </Button>
                </Card>
              }
            >
              <Show when={query.data.action_text && query.data.action_url}>
                <div class="mb-6">
                  <Button
                    as="a"
                    href={query.data.action_url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {query.data.action_text}
                    <Icon path={arrowRight} class="h-4 w-4" />
                  </Button>
                </div>
              </Show>

              <Show when={query.data.key_dates?.length}>
                <KeyDatesBox rows={query.data.key_dates} />
              </Show>

              <div class="max-w-full">
                <div
                  ref={setContentRef}
                  class={postProse}
                  // eslint-disable-next-line solid/no-innerhtml
                  innerHTML={DOMPurify.sanitize(query.data.content)}
                />
              </div>

              <Show when={query.data.action_text && query.data.action_url}>
                <div class="mt-6">
                  <Button
                    as="a"
                    href={query.data.action_url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {query.data.action_text}
                    <Icon path={arrowRight} class="h-4 w-4" />
                  </Button>
                </div>
              </Show>

              <div class="mt-8 border-t border-gray-200 pt-6">
                <ReactionBar
                  slug={params.slug}
                  reactions={query.data.reactions || []}
                  commentCount={query.data.comment_count || 0}
                  onCommentsClick={() =>
                    document.getElementById("comments")?.scrollIntoView({
                      behavior: window.matchMedia(
                        "(prefers-reduced-motion: reduce)"
                      ).matches
                        ? "auto"
                        : "smooth"
                    })
                  }
                />
                <Comments
                  slug={params.slug}
                  allowComments={query.data.allow_comments}
                  count={query.data.comment_count}
                />
              </div>
            </Show>
          </article>
        </Show>
      </Show>
    </div>
  );
}
