import {
  createForm,
  getValue,
  required,
  setValues
} from "@modular-forms/solid";
import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { createMutation, useQueryClient } from "@tanstack/solid-query";
import { createAsyncOptions, Select } from "@thisbeyond/solid-select";
import { userGroup } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Show } from "solid-js";

import { stateChoices, teamCategoryChoices } from "../../constants";
import { Spinner } from "../../icons";
import {
  fetchTeamBySlug,
  fetchTeamCities,
  searchUsers,
  updateTeam
} from "../../queries";
import { Bar, Circle, Loading } from "../../skeletons/primitives";
import { withinUploadLimits } from "../../uploads";
import Error from "../alerts/Error";
import Success from "../alerts/Success";
import Breadcrumbs from "../Breadcrumbs";
import FileInput from "../FileInput";
import InputError from "../InputError";
import InputLabel from "../InputLabel";
import DefaultSelect from "../Select";
import DuplicateTeamsNotice from "../team-merge/DuplicateTeamsNotice";
import TextInput from "../TextInput";
import Button from "../ui/Button";
import Card from "../ui/Card";
import PageTitle from "../ui/PageTitle";

const Edit = () => {
  const params = useParams();

  const [teamData, setTeamData] = createSignal();

  const [status, setStatus] = createSignal("");
  const [error, setError] = createSignal("");
  const [selectedValues, setSelectedValues] = createSignal();

  const teamQuery = createQuery(
    () => ["teams", params.slug],
    () => fetchTeamBySlug(params.slug)
  );

  const citiesQuery = createQuery(() => ["teams", "cities"], fetchTeamCities);

  const initialValues = {};
  const [updateTeamForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  createEffect(() => {
    if (teamQuery.status === "success" && teamQuery.data) {
      setTeamData(teamQuery.data);
      setValues(updateTeamForm, teamData());
      setSelectedValues([...teamData().admins]);
    }
  });

  const hasLogo = () =>
    !!(
      getValue(updateTeamForm, "image") ||
      teamQuery.data?.image ||
      teamQuery.data?.image_url
    );

  const onChange = selected => {
    console.log(selected);
    setSelectedValues(selected);
  };
  const selectProps = createAsyncOptions(searchUsers);
  let adminsRef;
  createEffect(() => {
    const chosen = selectedValues() ?? [];
    queueMicrotask(() =>
      adminsRef
        ?.querySelectorAll(".solid-select-multi-value-remove")
        .forEach((button, i) =>
          button.setAttribute(
            "aria-label",
            `Remove ${chosen[i]?.full_name ?? ""}`
          )
        )
    );
  });
  // A team's current admins come without a username; search results have one.
  const selectFormat = item =>
    item.full_name && item.username
      ? `${item.full_name} (${item.username})`
      : item.full_name || item.username;

  const queryClient = useQueryClient();
  const updateTeamMutation = createMutation({
    mutationFn: updateTeam,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["teams"] });
      setStatus("Updated Team!");
    },
    onError: e => {
      console.log(e);
      setError(e.message);
    }
  });

  const handleSubmit = async values => {
    const { image, ...teamData } = values;
    const data = { ...teamData };
    data.id = teamQuery.data?.id;

    // All of them, even none: the server refuses an empty list in words.
    if (selectedValues()) {
      data["admin_ids"] = selectedValues().map(value => value.id);
    }

    const formData = new FormData();
    formData.append("team_details", JSON.stringify(data));
    formData.append("image", image);

    setStatus("");
    setError("");

    updateTeamMutation.mutate(formData);
  };

  return (
    <div class="mx-auto max-w-[640px] pb-8">
      <Breadcrumbs
        icon={userGroup}
        pageList={[{ url: "/teams", name: "Teams" }, { name: "Edit Team" }]}
      />
      {/* Above the long form, where an admin with a duplicate will see it. */}
      <Show when={teamQuery.data?.id}>
        <DuplicateTeamsNotice teamId={teamQuery.data.id} />
      </Show>
      <PageTitle title="Edit team" tone="peacock" />
      <div class="mb-4">
        <Card class="flex items-center gap-x-4">
          <Show
            when={!teamQuery.isLoading}
            fallback={
              <Loading label="Loading team" class="flex items-center gap-x-6">
                <Circle class="h-20 w-20" />
                <Bar class="h-7 w-40" />
              </Loading>
            }
          >
            <div>
              <img
                class="h-20 w-20 rounded-full object-cover p-1 ring-2 ring-gray-200"
                src={teamQuery.data?.image ?? teamQuery.data?.image_url}
                alt="Bordered avatar"
              />
            </div>
            <div class="min-w-0 font-display text-xl font-extrabold text-gray-900 [overflow-wrap:anywhere]">
              {teamQuery.data?.name}
            </div>
          </Show>
        </Card>
      </div>
      <Show when={teamQuery.isLoading}>
        <Loading label="Loading team form" class="space-y-6">
          <Bar class="h-16 w-full !rounded-xl" />
          <Bar class="h-16 w-full !rounded-xl" />
          <Bar class="h-16 w-full !rounded-xl" />
          <Bar class="h-28 w-full !rounded-xl" />
          <Bar class="h-16 w-full !rounded-xl" />
        </Loading>
      </Show>
      <div classList={{ hidden: teamQuery.isLoading }}>
        <Card>
          <Form class="space-y-5" onSubmit={handleSubmit}>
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
                value =>
                  value || hasLogo() ? "" : "Please add your team's logo.",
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
                  currentLabel="Current logo"
                  subLabel="Note: Uploading directly from Google Drive is not supported. Please download to device and upload as a file."
                  required={!hasLogo()}
                />
              )}
            </Field>
            <div ref={adminsRef}>
              <InputLabel
                name="admins"
                label="Select the admins"
                subLabel="Search by name or email"
                required={true}
              />
              <Select
                name="admins"
                multiple
                format={selectFormat}
                onChange={onChange}
                initialValue={selectedValues()}
                isOptionDisabled={value =>
                  selectedValues()
                    .map(user => user.id)
                    .includes(value.id)
                }
                {...selectProps}
              />
              <InputError name="admins" error={""} />
            </div>

            <Button
              type="submit"
              class="w-full sm:w-auto"
              disabled={updateTeamMutation.isLoading}
            >
              <Show when={updateTeamMutation.isLoading} fallback="Update">
                <Spinner height={20} width={20} />
                <span class="sr-only">Updating...</span>
              </Show>
            </Button>
          </Form>
        </Card>
        <Show when={error()}>
          <div class="mt-4">
            <Error text={error()} />
          </div>
        </Show>
        <Show when={status()}>
          <div class="mt-4">
            <Success text={status()} />
          </div>
        </Show>
        <Card class="mt-6">
          <h2 class="font-display text-lg font-extrabold text-gray-900">
            Made this team twice?
          </h2>
          <p class="mt-1 text-sm text-gray-600">
            Merge the copies so its tournaments, rosters and players are all in
            one place.
          </p>
          <Button
            variant="ghost"
            class="mt-3"
            href={`/team/${params.slug}/merge`}
          >
            Merge duplicate teams
          </Button>
        </Card>
      </div>
    </div>
  );
};

export default Edit;
