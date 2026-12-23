import { createMutation, createQuery } from "@tanstack/solid-query";
import { createSignal, For, Show } from "solid-js";

import {
  fetchReminderPreferences,
  updateReminderPreference
} from "../../queries";
import { errorText } from "../../utils";
import Switch from "./Switch";

const DESCRIPTIONS = {
  team_admin: "What your teams still need before a tournament",
  playing:
    "What you need to finish before you can play, and membership or accreditation running out",
  match_day: "Reminders to submit scores and spirit scores",
  director: "Readiness and score issues for tournaments you direct",
  staff: "Daily list of tickets, requests and payments waiting on staff",
  announcements: "News and updates from India Ultimate"
};

const EmailSettings = () => {
  const query = createQuery({
    queryKey: () => ["reminder-preferences"],
    queryFn: fetchReminderPreferences
  });
  const [overrides, setOverrides] = createSignal({});
  const [saved, setSaved] = createSignal("");
  const [errors, setErrors] = createSignal({});

  const on = row => overrides()[row.group] ?? row.on;

  const mutation = createMutation({
    mutationFn: updateReminderPreference,
    onSuccess: (_, { group }) => {
      setSaved(group);
      setTimeout(() => setSaved(s => (s === group ? "" : s)), 3000);
    },
    onError: (e, { group, on }) => {
      setOverrides(o => ({ ...o, [group]: !on }));
      setErrors(x => ({ ...x, [group]: errorText(e) }));
    }
  });

  const change = (row, value) => {
    setSaved("");
    setErrors(x => ({ ...x, [row.group]: "" }));
    setOverrides(o => ({ ...o, [row.group]: value }));
    mutation.mutate({ group: row.group, on: value });
  };

  return (
    <div class="mx-auto max-w-2xl">
      <h1 class="mb-2 text-2xl font-bold text-gray-900 dark:text-white">
        Email settings
      </h1>
      <p class="mb-4 text-sm text-gray-600 dark:text-gray-400">
        Choose which emails Hub sends you.
      </p>
      <Show when={query.isError}>
        <p role="alert" class="text-sm text-red-700 dark:text-red-400">
          Could not load your email settings. Please try again later.
        </p>
      </Show>
      <ul class="divide-y divide-gray-200 rounded-lg border border-gray-200 px-4 dark:divide-gray-700 dark:border-gray-700">
        <For each={query.data}>
          {row => (
            <li class="py-3">
              <div class="flex items-center justify-between gap-3">
                <div class="min-w-0">
                  <p
                    id={`pref-label-${row.group}`}
                    class="font-medium text-gray-900 dark:text-white"
                  >
                    {row.label}
                  </p>
                  <p class="text-sm text-gray-600 dark:text-gray-400">
                    {DESCRIPTIONS[row.group]}
                  </p>
                </div>
                <Switch
                  id={`pref-${row.group}`}
                  labelledby={`pref-label-${row.group}`}
                  on={on(row)}
                  onChange={value => change(row, value)}
                />
              </div>
              <p
                aria-live="polite"
                class="text-sm text-green-700 dark:text-green-400"
              >
                {saved() === row.group ? "Saved" : ""}
              </p>
              <Show when={errors()[row.group]}>
                <p role="alert" class="text-sm text-red-700 dark:text-red-400">
                  {errors()[row.group]}
                </p>
              </Show>
            </li>
          )}
        </For>
      </ul>
    </div>
  );
};

export default EmailSettings;
