import { A, useBeforeLeave, useNavigate, useParams } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { Icon } from "solid-heroicons";
import { link, plus, xMark } from "solid-heroicons/outline";
import { createSignal, For, Index, onCleanup, onMount, Show } from "solid-js";

import { errorField, hasUnsupportedFormatting } from "../../announcements";
import { announcementTypeLabels } from "../../colors";
import {
  card,
  createSaved,
  Field,
  focusRing,
  input,
  primaryButton,
  secondaryButton
} from "../../committees";
import { formatDay } from "../../dates";
import {
  deleteAnnouncement,
  fetchAnnouncement,
  markSuggestionUsed,
  saveAnnouncement
} from "../../queries";
import { Bar, Loading } from "../../skeletons/primitives";
import { useStore } from "../../store";
import ConfirmDialog from "../ConfirmDialog";
import TiptapEditor from "../TiptapEditor";
import AiDraftPanel from "./AiDraftPanel";
import EditorToolbar from "./EditorToolbar";
import EmailPanel from "./EmailPanel";

const MAX_DATES = 20;

const Checkbox = props => (
  <label class="flex min-h-[44px] items-center gap-2 text-sm text-gray-900 dark:text-white">
    <input
      type="checkbox"
      checked={props.checked}
      onChange={e => props.onChange(e.currentTarget.checked)}
      class="h-5 w-5 rounded border-gray-300 text-blue-700 focus:ring-blue-500"
    />
    {props.label}
  </label>
);

// Shown instead of the editor for a post it would quietly reformat.
const UnsupportedNotice = props => (
  <div
    role="alert"
    class="mb-6 rounded-lg border border-yellow-300 bg-yellow-50 p-4 text-sm text-yellow-900"
  >
    <p>
      This post has formatting the Hub editor can't keep (embedded players,
      custom styles). Edit it in the admin to keep it.
    </p>
    <div class="mt-3 flex flex-wrap gap-2">
      <Show when={props.adminHref}>
        <a href={props.adminHref} class={secondaryButton}>
          Edit in admin
        </a>
      </Show>
      <button type="button" class={secondaryButton} onClick={props.onContinue}>
        Continue here
      </button>
    </div>
  </div>
);

// The form, started from `announcement` (none for a new post).
const EditorForm = props => {
  const post = props.announcement ?? {};
  const [store] = useStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [saved, flash] = createSaved();
  const [editor, setEditor] = createSignal();
  const [form, setForm] = createSignal({
    title: post.title ?? "",
    type: post.type ?? "competitions",
    is_members_only: post.is_members_only ?? false,
    allow_comments: post.allow_comments ?? true,
    action_text: post.action_text ?? "",
    action_url: post.action_url ?? ""
  });
  // The title as saved, for the dialogs that name the post.
  const [savedTitle, setSavedTitle] = createSignal(post.title);
  const [published, setPublished] = createSignal(post.is_published ?? false);
  const [dirty, setDirty] = createSignal(false);
  const [contentError, setContentError] = createSignal("");
  const [linkedDates, setLinkedDates] = createSignal(
    (post.key_dates ?? []).filter(row => row.from_form)
  );
  const [linkedUrl, setLinkedUrl] = createSignal(post.action_url ?? "");
  const [dates, setDates] = createSignal(
    (post.key_dates ?? [])
      .filter(row => !row.from_form)
      .map(({ date, label }) => ({ date, label }))
  );
  const [dateError, setDateError] = createSignal(null);
  const rowError = (index, field) =>
    dateError()?.index === index && dateError().field === field;
  let datesBox;
  let addDateButton;
  // What the dialog is asking: see ConfirmDialog.
  const [request, setRequest] = createSignal(null);

  const edit = key => value => {
    setForm({ ...form(), [key]: value });
    setDirty(true);
  };
  const text = key => e => edit(key)(e.currentTarget.value);

  const editDate = (index, key) => e => {
    const value = e.currentTarget.value;
    setDates(
      dates().map((row, i) => (i === index ? { ...row, [key]: value } : row))
    );
    if (dateError()?.index === index) setDateError(null);
    setDirty(true);
  };
  const addDate = () => {
    setDates([...dates(), { date: "", label: "" }]);
    setDirty(true);
    queueMicrotask(() => {
      const boxes = datesBox.querySelectorAll("input[type='date']");
      boxes[boxes.length - 1].focus();
    });
  };
  const removeDate = index => {
    setDates(dates().filter((_, i) => i !== index));
    setDateError(null);
    setDirty(true);
    queueMicrotask(() => {
      const boxes = datesBox.querySelectorAll("input[type='date']");
      (boxes[index] ?? addDateButton).focus();
    });
  };

  const refreshLists = slug => {
    queryClient.invalidateQueries({ queryKey: ["announcements"] });
    queryClient.invalidateQueries({ queryKey: ["announcement", slug] });
    queryClient.invalidateQueries({ queryKey: ["calendar"] });
  };

  const save = createMutation({
    mutationFn: saveAnnouncement,
    onSuccess: (saved, { is_published }) => {
      setDirty(false);
      setPublished(saved.is_published);
      setSavedTitle(saved.title);
      setLinkedDates(saved.key_dates.filter(row => row.from_form));
      setLinkedUrl(saved.action_url ?? "");
      setDates(
        saved.key_dates
          .filter(row => !row.from_form)
          .map(({ date, label }) => ({ date, label }))
      );
      refreshLists(saved.slug);
      queryClient.setQueryData(["announcement", saved.slug], saved);
      if (is_published && !post.is_published) {
        navigate(`/announcement/${saved.slug}`);
      } else if (!post.slug) {
        navigate(`/announcement/${saved.slug}/edit`, { replace: true });
      } else {
        flash();
      }
    }
  });
  const remove = createMutation({
    mutationFn: deleteAnnouncement,
    onSuccess: () => {
      setDirty(false);
      refreshLists(post.slug);
      navigate("/announcements");
    }
  });

  const submit = is_published => {
    if (save.isLoading) return;
    if (editor().isEmpty) return setContentError("Write something first.");
    setContentError("");
    const undated = dates().findIndex(row => !row.date);
    if (undated >= 0) {
      setDateError({ index: undated, field: "date" });
      datesBox.querySelectorAll("input[type='date']")[undated].focus();
      return;
    }
    const blank = dates().findIndex(row => !row.label.trim());
    if (blank >= 0) {
      setDateError({ index: blank, field: "label" });
      datesBox.querySelectorAll("[data-key-date='label']")[blank].focus();
      return;
    }
    setDateError(null);
    save.mutate({
      slug: post.slug,
      ...form(),
      key_dates: dates(),
      content: editor().getHTML(),
      is_published
    });
  };
  const useAi = (kind, result, done) => {
    const apply = () => {
      if (kind === "draft") {
        edit("title")(result.title);
        editor().commands.setContent(result.html);
      } else {
        editor().commands.setContent(
          `${editor().getHTML()}<hr><h2>हिंदी में</h2>${result.html}`
        );
      }
      setDirty(true);
      done();
      markSuggestionUsed(result.suggestion_id).catch(() => {});
    };
    if (kind === "draft" && (form().title.trim() || !editor().isEmpty)) {
      setRequest({
        title: "Replace what you've written?",
        message: "The draft replaces the title and the text in the editor.",
        confirm: "Replace",
        cancel: "Keep mine",
        run: apply
      });
    } else apply();
  };
  const publish = () =>
    setRequest({
      title: "Publish announcement",
      message: "Everyone who can read it will see it right away.",
      confirm: "Publish",
      run: () => submit(true)
    });
  const askDelete = () =>
    setRequest({
      title: "Delete announcement",
      message: `Delete "${savedTitle()}"? Its comments and reactions go with it.`,
      confirm: "Delete announcement",
      danger: true,
      run: () => remove.mutate(post.slug)
    });

  useBeforeLeave(e => {
    if (!dirty() || e.defaultPrevented) return;
    e.preventDefault();
    setRequest({
      title: "Leave without saving?",
      message: "Your changes to this announcement haven't been saved.",
      confirm: "Leave",
      danger: true,
      run: () => e.retry(true)
    });
  });
  const warn = e => dirty() && e.preventDefault();
  onMount(() => window.addEventListener("beforeunload", warn));
  onCleanup(() => window.removeEventListener("beforeunload", warn));

  const serverError = () => save.error ?? remove.error;
  const errors = () => ({
    [errorField(serverError()?.message ?? "")]: serverError()?.message
  });

  return (
    <>
      <form
        class="space-y-6"
        onSubmit={e => {
          e.preventDefault();
          submit(published());
        }}
      >
        <Field id="announcement-title" label="Title" error={errors().title}>
          <input
            id="announcement-title"
            required
            maxlength="200"
            value={form().title}
            onInput={text("title")}
            class={input}
          />
        </Field>

        <AiDraftPanel
          type={() => form().type}
          html={() => (editor()?.isEmpty ? "" : editor().getHTML())}
          onUse={useAi}
        />

        <div>
          <p
            id="content-label"
            class="mb-1 block text-sm font-medium text-gray-900 dark:text-white"
          >
            Content
          </p>
          <EditorToolbar editor={editor} />
          <TiptapEditor
            labelledBy="content-label"
            content={post.content ?? ""}
            onReady={setEditor}
            onChange={() => setDirty(true)}
          />
          <Show when={contentError() || errors().content}>
            <p role="alert" class="mt-1 text-sm text-red-700 dark:text-red-400">
              {contentError() || errors().content}
            </p>
          </Show>
        </div>

        <div class={`${card} grid gap-x-4 gap-y-2 sm:grid-cols-2`}>
          <Field id="announcement-type" label="Type" error={errors().type}>
            <select
              id="announcement-type"
              value={form().type}
              onChange={text("type")}
              class={input}
            >
              <For each={Object.entries(announcementTypeLabels)}>
                {([value, label]) => <option value={value}>{label}</option>}
              </For>
            </select>
          </Field>
          <div>
            <Checkbox
              label="Members only"
              checked={form().is_members_only}
              onChange={edit("is_members_only")}
            />
            <Checkbox
              label="Allow comments"
              checked={form().allow_comments}
              onChange={edit("allow_comments")}
            />
          </div>
          <Field
            id="action-text"
            label="Button label (optional)"
            error={errors().action_text}
          >
            <input
              id="action-text"
              maxlength="100"
              value={form().action_text}
              onInput={text("action_text")}
              class={input}
            />
          </Field>
          <Field
            id="action-url"
            label="Button link (optional)"
            error={errors().action_url}
          >
            <input
              id="action-url"
              type="url"
              placeholder="https://"
              value={form().action_url}
              onInput={text("action_url")}
              class={input}
            />
          </Field>
          <fieldset ref={datesBox} class="sm:col-span-2">
            <legend class="mb-1 text-sm font-medium text-gray-900 dark:text-white">
              Key dates{" "}
              <span class="font-medium text-gray-500 dark:text-gray-400">
                (optional)
              </span>
            </legend>
            <p class="mb-2 text-sm text-gray-600 dark:text-gray-300">
              Each date shows at the top of the announcement and on the Hub
              calendar.
            </p>
            <Show
              when={form().action_url === linkedUrl()}
              fallback={
                <Show when={linkedDates().length}>
                  <p class="mb-2 text-sm text-gray-600 dark:text-gray-300">
                    The linked form's closing date updates when you save.
                  </p>
                </Show>
              }
            >
              <For each={linkedDates()}>
                {row => (
                  <div class="mb-2 flex min-h-[44px] flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-dashed border-gray-300 px-3 py-2 text-sm text-gray-600 dark:border-gray-600 dark:text-gray-300">
                    <span>
                      {formatDay(row.date, "en-GB", {
                        day: "numeric",
                        month: "short",
                        year: "numeric"
                      })}
                    </span>
                    <span class="flex items-center gap-1.5">
                      <Icon path={link} class="h-4 w-4" aria-hidden="true" />
                      {row.label} · from the linked form
                    </span>
                  </div>
                )}
              </For>
            </Show>
            <Index each={dates()}>
              {(row, index) => (
                <div class="mb-2">
                  <div class="flex items-start gap-2">
                    <div>
                      <input
                        type="date"
                        aria-label={`Date, row ${index + 1}`}
                        data-key-date="date"
                        aria-invalid={rowError(index, "date")}
                        aria-describedby={
                          rowError(index, "date")
                            ? `key-date-error-${index}`
                            : undefined
                        }
                        value={row().date}
                        onInput={editDate(index, "date")}
                        class={`${input} !w-auto ${rowError(index, "date") ? "!border-red-600" : ""}`}
                      />
                      <Show when={rowError(index, "date")}>
                        <p
                          id={`key-date-error-${index}`}
                          role="alert"
                          class="mt-1 w-max max-w-[16rem] text-sm text-red-700 dark:text-red-400"
                        >
                          Pick a date for this row.
                        </p>
                      </Show>
                    </div>
                    <div class="min-w-0 flex-1">
                      <input
                        aria-label={`What happens, row ${index + 1}`}
                        data-key-date="label"
                        placeholder="e.g. Minimum roster due"
                        maxlength="80"
                        value={row().label}
                        aria-invalid={rowError(index, "label")}
                        aria-describedby={
                          rowError(index, "label")
                            ? `key-label-error-${index}`
                            : undefined
                        }
                        onInput={editDate(index, "label")}
                        class={`${input} ${rowError(index, "label") ? "!border-red-600" : ""}`}
                      />
                      <Show when={rowError(index, "label")}>
                        <p
                          id={`key-label-error-${index}`}
                          role="alert"
                          class="mt-1 text-sm text-red-700 dark:text-red-400"
                        >
                          Say what happens on this date.
                        </p>
                      </Show>
                    </div>
                    <button
                      type="button"
                      aria-label={
                        row().label
                          ? `Remove ${row().label}`
                          : "Remove this date"
                      }
                      onClick={() => removeDate(index)}
                      class={`flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-gray-600 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-gray-800 ${focusRing}`}
                    >
                      <Icon path={xMark} class="h-5 w-5" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              )}
            </Index>
            <button
              type="button"
              ref={addDateButton}
              disabled={dates().length >= MAX_DATES}
              aria-describedby={
                dates().length >= MAX_DATES ? "key-dates-limit" : undefined
              }
              class={`${secondaryButton} mt-1 gap-1.5`}
              onClick={addDate}
            >
              <Icon path={plus} class="h-4 w-4" aria-hidden="true" />
              Add a date
            </button>
            <Show when={dates().length >= MAX_DATES}>
              <p
                id="key-dates-limit"
                class="mt-1 text-sm text-gray-600 dark:text-gray-300"
              >
                You can add up to {MAX_DATES} dates.
              </p>
            </Show>
          </fieldset>
        </div>
      </form>

      <Show when={post.slug}>
        <EmailPanel
          slug={post.slug}
          title={savedTitle()}
          published={published()}
          isStaff={store.data?.is_staff}
        />
        <button
          type="button"
          onClick={askDelete}
          class={`min-h-[44px] rounded px-2 text-sm font-medium text-red-700 underline dark:text-red-400 ${focusRing}`}
        >
          Delete announcement
        </button>
      </Show>

      <div class="sticky bottom-0 z-20 -mx-4 flex flex-wrap items-center justify-end gap-2 border-t border-gray-200 bg-white py-3 pl-4 pr-24 dark:border-gray-700 dark:bg-gray-900">
        <p
          role="status"
          class="mr-auto text-sm font-medium text-green-700 dark:text-green-400"
        >
          <Show when={saved()}>Saved</Show>
        </p>
        <Show when={errors().form}>
          <p role="alert" class="text-sm text-red-700 dark:text-red-400">
            {errors().form}
          </p>
        </Show>
        <Show
          when={published()}
          fallback={
            <>
              <button
                type="button"
                class={secondaryButton}
                disabled={save.isLoading}
                onClick={() => submit(false)}
              >
                Save draft
              </button>
              <button
                type="button"
                class={primaryButton}
                disabled={save.isLoading}
                onClick={publish}
              >
                Publish
              </button>
            </>
          }
        >
          <button
            type="button"
            class={secondaryButton}
            disabled={save.isLoading}
            onClick={() => submit(false)}
          >
            Unpublish
          </button>
          <button
            type="button"
            class={primaryButton}
            disabled={save.isLoading}
            onClick={() => submit(true)}
          >
            Save changes
          </button>
        </Show>
      </div>

      <ConfirmDialog request={request} close={() => setRequest(null)} />
    </>
  );
};

// /announcements/new and /announcement/:slug/edit.
const AnnouncementEditor = () => {
  const params = useParams();
  const [store] = useStore();
  const [continued, setContinued] = createSignal(false);
  const query = createQuery(
    () => ["announcement", params.slug],
    () => fetchAnnouncement(params.slug),
    {
      get enabled() {
        return Boolean(params.slug);
      }
    }
  );

  const unsupported = () =>
    hasUnsupportedFormatting(query.data?.content ?? "") && !continued();

  return (
    <div class="mx-auto max-w-3xl space-y-6">
      <A
        href={params.slug ? `/announcement/${params.slug}` : "/announcements"}
        class="text-blue-600 hover:text-blue-700"
      >
        ← Back
      </A>
      <h1 class="text-4xl font-bold text-blue-700 dark:text-white">
        {params.slug ? "Edit announcement" : "New announcement"}
      </h1>
      <Show when={query.error}>
        <p role="alert" class="text-red-700 dark:text-red-400">
          {query.error.message}
        </p>
      </Show>
      <Show
        when={!params.slug || query.data}
        fallback={
          <Show when={query.isInitialLoading}>
            <Loading label="Loading announcement" class="space-y-4">
              <Bar class="h-11 w-full !rounded-lg" />
              <Bar class="h-72 w-full !rounded-lg" />
            </Loading>
          </Show>
        }
      >
        <Show
          when={!params.slug || query.data.can_manage}
          fallback={<p>Sorry, you can't edit this announcement.</p>}
        >
          <Show
            when={!unsupported()}
            fallback={
              <UnsupportedNotice
                adminHref={
                  store.data?.is_staff &&
                  `/admin/server/announcement/${query.data.id}/change/`
                }
                onContinue={() => setContinued(true)}
              />
            }
          >
            <EditorForm announcement={query.data} />
          </Show>
        </Show>
      </Show>
    </div>
  );
};

export default AnnouncementEditor;
