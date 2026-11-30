import { useNavigate } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import clsx from "clsx";
import { Icon } from "solid-heroicons";
import { chatBubbleLeft } from "solid-heroicons/outline";
import {
  calendarDays,
  eye,
  eyeSlash,
  link,
  lockClosed,
  tag
} from "solid-heroicons/solid";
import { For, Show, Suspense } from "solid-js";

import { getAnnouncementTypeLabel } from "../../colors";
import { REACTIONS } from "../../reactions";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import { chip, chipTone, typeChip } from "../../ui";
import { getCookie } from "../../utils";
import PendingBar from "../PendingBar";
import Button from "../ui/Button";
import Card from "../ui/Card";
import EmptyState from "../ui/EmptyState";
import LoadError from "../ui/LoadError";
import PageTitle from "../ui/PageTitle";

const emojiOf = Object.fromEntries(REACTIONS.map(r => [r.kind, r.emoji]));
const labelOf = Object.fromEntries(REACTIONS.map(r => [r.kind, r.label]));
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Top right of a card: each reaction's count, then the comments'. Display
// only, as the whole card is a link; yours are indigo, as on the post.
const Engagement = props => {
  const reactions = () => props.announcement.reactions || [];
  const comments = () => props.announcement.comment_count || 0;
  const label = () =>
    [
      ...reactions().map(
        r => `${labelOf[r.kind]} ${r.count}${r.reacted ? " including you" : ""}`
      ),
      plural(comments(), "comment")
    ].join(", ");

  return (
    <Show when={reactions().length || comments()}>
      <div
        role="img"
        aria-label={label()}
        class="ml-auto flex flex-wrap items-center justify-end gap-x-3 gap-y-1 text-sm tabular-nums text-gray-600"
      >
        {/* Phones: the top three emoji and the total, to fit beside the tag. */}
        <Show when={reactions().length}>
          <span class="inline-flex items-center gap-1 sm:hidden">
            <span>
              {[...reactions()]
                .sort((a, b) => b.count - a.count)
                .slice(0, 3)
                .map(r => emojiOf[r.kind])
                .join("")}
            </span>
            {reactions().reduce((sum, r) => sum + r.count, 0)}
          </span>
        </Show>
        <For each={reactions()}>
          {r => (
            <span
              class={clsx(
                "hidden items-center gap-1 sm:inline-flex",
                r.reacted && "font-semibold text-field-indigo-500"
              )}
            >
              <span>{emojiOf[r.kind]}</span>
              {r.count}
            </span>
          )}
        </For>
        <Show when={reactions().length}>
          <span class="h-4 w-px bg-gray-200" />
        </Show>
        <span class="inline-flex items-center gap-1">
          <Icon path={chatBubbleLeft} class="h-4 w-4" />
          {comments()}
        </span>
      </div>
    </Show>
  );
};

// Fetch announcements API
const fetchAnnouncements = async () => {
  const csrfToken = getCookie("csrftoken");
  const response = await fetch("/api/announcements", {
    headers: {
      "X-CSRFToken": csrfToken
    }
  });
  if (!response.ok) {
    throw new Error("Failed to fetch announcements");
  }
  return response.json();
};

// Drafts are only listed for the people who may see them: show those first.
const draftsFirst = announcements =>
  [...announcements].sort((a, b) => a.is_published - b.is_published);

// Parsed in an inert document: nothing in a post runs or loads here.
const stripHtml = html => {
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.body
    .querySelectorAll("pre, table, script, style, img")
    .forEach(el => el.remove());
  doc.body
    .querySelectorAll("br, p, div, h1, h2, h3, h4, h5, h6, li, blockquote, tr")
    .forEach(el => el.append(" "));
  return doc.body.textContent.replace(/\s+/g, " ").trim();
};

const truncateContent = (content, maxLength = 200) => {
  const text = stripHtml(content);
  return text.length > maxLength ? text.substring(0, maxLength) + "..." : text;
};

const Announcements = () => {
  const [store, { authPending }] = useStore();
  const navigate = useNavigate();

  const query = createQuery(() => ["announcements"], fetchAnnouncements, {
    refetchOnWindowFocus: false
  });

  const formatDate = dateString =>
    new Date(dateString).toLocaleDateString("en-GB", {
      year: "numeric",
      month: "short",
      day: "numeric"
    });

  return (
    <div class="mx-auto max-w-4xl">
      <PageTitle
        title="Announcements"
        tone="peacock"
        sub="News and updates from India Ultimate."
        actions={
          <Show when={store.data?.can_post_announcements}>
            <Button href="/announcements/new">New announcement</Button>
          </Show>
        }
      />

      <Suspense fallback={<AnnouncementsSkeleton />}>
        <Show
          when={store.loggedIn}
          fallback={
            <Show
              when={!authPending()}
              fallback={<PendingBar label="Loading announcements" />}
            >
              <Card class="mx-auto max-w-md text-center">
                <Icon
                  path={lockClosed}
                  class="mx-auto h-10 w-10 text-field-indigo-500"
                />
                <h2 class="mt-3 font-display text-xl font-bold text-gray-900">
                  Sign in to read announcements
                </h2>
                <p class="mt-1 text-gray-600">
                  Announcements are for people with a Hub account.
                </p>
                <Button
                  href="/login?redirect=/announcements"
                  class="mt-5 w-full sm:w-auto"
                >
                  Sign in
                </Button>
              </Card>
            </Show>
          }
        >
          <Show
            when={query.data}
            fallback={
              <Show when={query.isError} fallback={<AnnouncementsSkeleton />}>
                <LoadError
                  role="alert"
                  message="Couldn't load the announcements."
                  onRetry={() => query.refetch()}
                />
              </Show>
            }
          >
            <Show
              when={query.data.length}
              fallback={<EmptyState title="No announcements yet" />}
            >
              <div class="stagger space-y-4">
                <For each={draftsFirst(query.data)}>
                  {announcement => {
                    // The server blanks members-only content it won't show.
                    const canAccess = announcement.can_read;

                    return (
                      <Card
                        interactive={canAccess}
                        class={canAccess ? "cursor-pointer" : ""}
                        role={canAccess ? "link" : undefined}
                        tabIndex={canAccess ? 0 : undefined}
                        onClick={() =>
                          canAccess &&
                          navigate(`/announcement/${announcement.slug}`)
                        }
                        onKeyDown={e => {
                          if (canAccess && e.key === "Enter")
                            navigate(`/announcement/${announcement.slug}`);
                        }}
                      >
                        <div class="mb-2 flex flex-wrap items-center gap-2">
                          <span class={clsx(chip, typeChip)}>
                            <Icon path={tag} class="h-3 w-3" />
                            {getAnnouncementTypeLabel(announcement.type)}
                          </span>
                          <Show when={!announcement.is_published}>
                            <span class={clsx(chip, chipTone.done)}>
                              <Icon path={eyeSlash} class="h-3 w-3" />
                              Draft
                            </span>
                          </Show>
                          <Show when={announcement.is_members_only}>
                            <span class={clsx(chip, chipTone.live)}>
                              <Icon path={eye} class="h-3 w-3" />
                              Members only
                            </span>
                          </Show>
                          <Engagement announcement={announcement} />
                        </div>
                        <h2 class="font-display text-xl font-bold text-gray-900 [overflow-wrap:anywhere]">
                          <a
                            href={`/announcement/${announcement.slug}`}
                            class="rounded hover:underline focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30"
                          >
                            {announcement.title}
                          </a>
                        </h2>

                        <Show
                          when={canAccess}
                          fallback={
                            <p class="mt-2 flex items-center gap-2 text-sm text-gray-600">
                              <Icon
                                path={lockClosed}
                                class="h-5 w-5 shrink-0 text-gray-400"
                              />
                              <span>
                                This announcement is for members only.{" "}
                                <a
                                  href="/dashboard"
                                  class="inline-flex min-h-[44px] items-center font-semibold text-field-indigo-500 underline md:min-h-0"
                                >
                                  Become a member
                                </a>
                              </span>
                            </p>
                          }
                        >
                          <p class="mt-2 text-gray-600 [overflow-wrap:anywhere]">
                            {truncateContent(announcement.content)}
                          </p>

                          <Show
                            when={
                              announcement.action_text &&
                              announcement.action_url
                            }
                          >
                            <div class="mt-3">
                              <a
                                href={announcement.action_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                aria-label={announcement.action_text}
                                title={announcement.action_text}
                                class="inline-flex min-h-[44px] items-center rounded font-semibold text-field-indigo-500 hover:underline focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30 md:min-h-0"
                                onClick={e => e.stopPropagation()}
                              >
                                <Icon path={link} class="mr-2 h-4 w-4" />
                                <span>{announcement.action_text}</span>
                              </a>
                            </div>
                          </Show>
                        </Show>

                        <Show when={announcement.can_manage}>
                          <Button
                            href={`/announcement/${announcement.slug}/edit`}
                            variant="ghost"
                            size="sm"
                            class="mt-3"
                            onClick={e => e.stopPropagation()}
                            onKeyDown={e => e.stopPropagation()}
                          >
                            Edit
                          </Button>
                        </Show>

                        <div class="mt-4 flex flex-wrap items-center justify-between gap-2 text-sm text-gray-600">
                          <div class="flex items-center gap-2">
                            <Show
                              when={announcement.author_profile_pic_url}
                              fallback={
                                <div class="flex h-8 w-8 items-center justify-center rounded-full bg-field-indigo-50 text-xs font-bold text-field-indigo-500">
                                  {announcement.author.first_name?.[0]}
                                  {announcement.author.last_name?.[0]}
                                </div>
                              }
                            >
                              <img
                                src={announcement.author_profile_pic_url}
                                alt={`${announcement.author.first_name} ${announcement.author.last_name}`}
                                class="h-8 w-8 rounded-full object-cover"
                                loading="lazy"
                              />
                            </Show>
                            <span>
                              {announcement.author.first_name}{" "}
                              {announcement.author.last_name}
                            </span>
                          </div>
                          <div class="flex items-center gap-1">
                            <Icon path={calendarDays} class="h-4 w-4" />
                            <span>{formatDate(announcement.created_at)}</span>
                          </div>
                        </div>
                      </Card>
                    );
                  }}
                </For>
              </div>
            </Show>
          </Show>
        </Show>
      </Suspense>
    </div>
  );
};

const AnnouncementsSkeleton = () => (
  <Loading label="Loading announcements" class="space-y-4">
    <For each={[1, 2, 3]}>
      {() => (
        <Card>
          <div class="mb-4">
            <Bar class="mb-2 h-4 w-24" />
            <Bar class="h-6 w-3/4" />
          </div>
          <div class="mb-4 space-y-2">
            <Bar class="h-4 w-full" />
            <Bar class="h-4 w-5/6" />
            <Bar class="h-4 w-4/5" />
          </div>
          <div class="flex items-center gap-4">
            <Bar class="h-4 w-32" />
            <Bar class="h-4 w-24" />
          </div>
        </Card>
      )}
    </For>
  </Loading>
);

export default Announcements;
