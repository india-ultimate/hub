import { createForm, getValue, required } from "@modular-forms/solid";
import { A } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import { userGroup } from "solid-heroicons/solid";
import { createMemo, createSignal, For, Show } from "solid-js";

import { stateChoices, teamCategoryChoices } from "../../constants";
import { Spinner } from "../../icons";
import { createTeam, fetchTeamCities, fetchTeams } from "../../queries";
import { withinUploadLimits } from "../../uploads";
import Error from "../alerts/Error";
import Breadcrumbs from "../Breadcrumbs";
import FileInput from "../FileInput";
import DefaultSelect from "../Select";
import TextInput from "../TextInput";
import Button from "../ui/Button";
import Card from "../ui/Card";
import PageTitle from "../ui/PageTitle";
import SuccessMoment from "../ui/SuccessMoment";

// As server/duplicates/teams/suggest.py matches copies.
const normalizedName = name =>
  (name || "").toLowerCase().replace(/[^a-z0-9]/g, "");

const Create = () => {
  const [created, setCreated] = createSignal();
  const [error, setError] = createSignal("");

  const initialValues = {};
  const [createTeamForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const teamsQuery = createQuery(() => ["teams"], fetchTeams);
  const citiesQuery = createQuery(() => ["teams", "cities"], fetchTeamCities);
  const sameName = createMemo(() => {
    const key = normalizedName(getValue(createTeamForm, "name"));
    return key
      ? (Array.isArray(teamsQuery.data) ? teamsQuery.data : []).filter(
          team => normalizedName(team.name) === key
        )
      : [];
  });

  const queryClient = useQueryClient();
  const createTeamMutation = createMutation({
    mutationFn: createTeam,
    onSuccess: team => {
      queryClient.invalidateQueries({ queryKey: ["teams"] });
      queryClient.invalidateQueries({ queryKey: ["me"] });
      setCreated(team);
    },
    onError: e => {
      setError(e.message);
    }
  });

  const handleSubmit = async values => {
    const { image, ...teamData } = values;
    const data = { ...teamData };

    const formData = new FormData();
    formData.append("team_details", JSON.stringify(data));
    formData.append("image", image);

    setError("");

    createTeamMutation.mutate(formData);
  };

  return (
    <div class="mx-auto max-w-[640px] pb-8">
      <Breadcrumbs
        icon={userGroup}
        pageList={[{ url: "/teams", name: "Teams" }, { name: "New Team" }]}
      />
      <PageTitle
        title={created() ? "Team created" : "New team"}
        tone="peacock"
      />
      <Show
        when={!created()}
        fallback={
          <div class="space-y-4">
            <SuccessMoment celebrate text="Your team is ready." />
            <div class="flex flex-wrap gap-2">
              <Show when={created().slug}>
                <Button href={`/team/${created().slug}`}>View the team</Button>
              </Show>
              <Button variant="ghost" href="/teams">
                All teams
              </Button>
            </div>
          </div>
        }
      >
        <Card>
          <Form class="space-y-5" onSubmit={handleSubmit}>
            <Field
              name="name"
              validate={required("Please enter the team's name.")}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  value={field.value}
                  error={field.error}
                  padding
                  type="text"
                  label="Name"
                  placeholder="Your team name"
                  aria-describedby="name-hint"
                  required
                />
              )}
            </Field>
            <p id="name-hint" class="-mt-3 text-sm text-gray-600">
              Use one team for every division and format: Opens, Mixed, Womens,
              5v5, beach. Each tournament gets its own roster.
            </p>
            <div aria-live="polite">
              <Show when={sameName().length > 0}>
                <div
                  id="team-name-taken"
                  class="rounded-xl bg-field-marigold-50 p-4 text-sm text-field-marigold-700"
                >
                  <p class="font-semibold">
                    {sameName().length === 1
                      ? "There's already a team with this name"
                      : "There are already teams with this name"}
                  </p>
                  <ul class="mt-1 list-disc pl-5">
                    <For each={sameName()}>
                      {team => (
                        <li>
                          <A
                            href={`/team/${team.slug}`}
                            class="inline-flex min-h-[44px] items-center font-bold underline hover:no-underline"
                          >
                            {team.name.trim()}
                          </A>
                          <Show when={team.city}> · {team.city}</Show>
                        </li>
                      )}
                    </For>
                  </ul>
                  <p class="mt-2">
                    {sameName().length === 1
                      ? "If it's yours, ask its admins to add you instead of making a new one. Different team? Go ahead."
                      : "If one is yours, ask its admins to add you instead of making a new one. Different team? Go ahead."}
                  </p>
                </div>
              </Show>
            </div>
            <Field
              name="category"
              validate={required("Please select a category.")}
            >
              {(field, props) => (
                <DefaultSelect
                  {...props}
                  padding
                  value={field.value}
                  options={teamCategoryChoices}
                  error={field.error}
                  label="Category"
                  placeholder="Select your team's category"
                  required
                />
              )}
            </Field>
            <Field
              name="state_ut"
              validate={required("Please select a State or UT.")}
            >
              {(field, props) => (
                <DefaultSelect
                  {...props}
                  padding
                  value={field.value}
                  options={stateChoices}
                  error={field.error}
                  label="Which State/UT team is based in?"
                  placeholder="Select State/UT"
                  required
                />
              )}
            </Field>
            <Field
              name="city"
              validate={required("Please enter the city name.")}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  value={field.value}
                  error={field.error}
                  padding
                  type="text"
                  label="City"
                  placeholder="Start typing, e.g. Bengaluru"
                  list="team-cities"
                  required
                />
              )}
            </Field>
            <datalist id="team-cities">
              <For each={citiesQuery.data}>
                {city => <option value={city} />}
              </For>
            </datalist>
            <Field
              name="image"
              type="File"
              validate={[
                required("Please add your team's logo."),
                withinUploadLimits
              ]}
            >
              {(field, props) => (
                <FileInput
                  {...props}
                  class="!px-0"
                  accept={"image/*"}
                  value={field.value}
                  error={field.error}
                  label="Upload Team Logo (Square Image Only)"
                  subLabel="Note: Uploading directly from Google Drive is not supported. Please download to device and upload as a file."
                  required
                />
              )}
            </Field>
            <Button
              type="submit"
              class="w-full sm:w-auto"
              disabled={createTeamMutation.isLoading}
            >
              <Show when={createTeamMutation.isLoading} fallback="Submit">
                <Spinner height={20} width={20} />
                <span class="sr-only">Creating...</span>
              </Show>
            </Button>
          </Form>
        </Card>
        <Show when={error()}>
          <div class="mt-4">
            <Error text={error()} />
          </div>
        </Show>
      </Show>
    </div>
  );
};

export default Create;
