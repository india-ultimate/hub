import { createMutation } from "@tanstack/solid-query";
import { createSignal, For, Show } from "solid-js";

import { LINKS } from "../../partners";
import { createPartner, updatePartner } from "../../queries";

const field =
  "block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white";
const label = "mb-1 block text-sm font-medium text-gray-900 dark:text-white";

const PLACEHOLDERS = {
  website: "https://starhealth.in",
  shop: "https://fastandup.in/shop",
  instagram: "https://instagram.com/fastandup"
};

// A new catalog partner, or changes to one: name, logo, links and the main link.
const PartnerForm = props => {
  const id = name => `partner-${props.partner?.id ?? "new"}-${name}`;
  const editing = () => Boolean(props.partner);
  const [name, setName] = createSignal(props.partner?.name ?? props.name ?? "");
  const [urls, setUrls] = createSignal({
    website: props.partner?.website_url ?? "",
    shop: props.partner?.shop_url ?? "",
    instagram: props.partner?.instagram_url ?? ""
  });
  const [main, setMain] = createSignal(props.partner?.main_link ?? "");
  const [logo, setLogo] = createSignal(null);
  const [error, setError] = createSignal("");

  const filled = () => Object.keys(LINKS).filter(kind => urls()[kind].trim());
  const chosenMain = () =>
    filled().includes(main()) ? main() : (filled()[0] ?? "");

  const save = createMutation({
    mutationFn: form =>
      editing()
        ? updatePartner({ id: props.partner.id, form })
        : createPartner(form),
    onSuccess: partner => props.onSaved(partner),
    onError: e => setError(e.message)
  });

  const submit = e => {
    e.preventDefault();
    setError("");
    const form = new FormData();
    form.append("name", name().trim());
    for (const kind of Object.keys(LINKS)) {
      form.append(`${kind}_url`, urls()[kind].trim());
    }
    form.append("main_link", chosenMain());
    if (logo()) form.append("logo", logo());
    save.mutate(form);
  };

  return (
    <form
      onSubmit={submit}
      class="mt-3 space-y-3 rounded-lg border border-gray-200 bg-white p-4 dark:border-gray-700 dark:bg-gray-800"
    >
      <h3 class="font-semibold text-gray-900 dark:text-white">
        {editing() ? `Edit ${props.partner.name}` : "New partner"}
      </h3>
      <div>
        <label class={label} for={id("name")}>
          Name
        </label>
        <input
          id={id("name")}
          class={field}
          value={name()}
          onInput={e => setName(e.currentTarget.value)}
          required
          maxlength="100"
        />
      </div>
      <div>
        <label class={label} for={id("logo")}>
          Logo{editing() ? " (leave empty to keep the current one)" : ""}
        </label>
        <input
          id={id("logo")}
          type="file"
          accept="image/png,image/jpeg,image/webp"
          class={field}
          onChange={e => setLogo(e.currentTarget.files?.[0] ?? null)}
          required={!editing()}
        />
        <p class="mt-1 text-xs text-gray-600 dark:text-gray-400">
          A PNG with a transparent background, cropped close, looks best.
        </p>
      </div>
      <For each={Object.entries(LINKS)}>
        {([kind, { label: text }]) => (
          <div>
            <label class={label} for={id(kind)}>
              {text} link
            </label>
            <input
              id={id(kind)}
              type="url"
              inputmode="url"
              class={field}
              placeholder={PLACEHOLDERS[kind]}
              value={urls()[kind]}
              onInput={e =>
                setUrls({ ...urls(), [kind]: e.currentTarget.value })
              }
            />
          </div>
        )}
      </For>
      <Show when={filled().length > 1}>
        <fieldset>
          <legend class={label}>Where a tap on the logo goes</legend>
          <div class="flex flex-wrap gap-4">
            <For each={filled()}>
              {kind => (
                <label class="inline-flex min-h-[44px] items-center gap-2 text-sm text-gray-900 dark:text-white">
                  <input
                    type="radio"
                    name={id("main")}
                    value={kind}
                    checked={chosenMain() === kind}
                    onChange={() => setMain(kind)}
                  />
                  {LINKS[kind].label}
                </label>
              )}
            </For>
          </div>
        </fieldset>
      </Show>
      <Show when={error()}>
        <p role="alert" class="text-sm text-red-600">
          {error()}
        </p>
      </Show>
      <Show when={!filled().length}>
        <p class="text-sm text-gray-600 dark:text-gray-400">
          Add at least one link to save the partner.
        </p>
      </Show>
      <div class="flex flex-wrap gap-2">
        <button
          type="submit"
          class="min-h-[44px] rounded-lg bg-blue-700 px-5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400"
          disabled={save.isLoading || !filled().length}
        >
          {save.isLoading ? "Saving…" : "Save partner"}
        </button>
        <button
          type="button"
          class="min-h-[44px] rounded-lg border border-gray-300 px-5 text-sm font-medium text-gray-900 hover:bg-gray-100 dark:border-gray-600 dark:text-white dark:hover:bg-gray-700"
          onClick={() => props.onCancel()}
        >
          Cancel
        </button>
      </div>
    </form>
  );
};

export default PartnerForm;
