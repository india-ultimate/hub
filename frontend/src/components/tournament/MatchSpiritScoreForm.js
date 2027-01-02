import { createForm, custom, maxLength, required } from "@modular-forms/solid";
import { createMutation, createQuery } from "@tanstack/solid-query";
import { createEffect, createSignal, Show } from "solid-js";

import {
  fetchTournamentBySlug,
  fetchTournamentTeamBySlug,
  submitMatchSpiritScore
} from "../../queries";
import { saveErrorMessage } from "../../utils";
import Error from "../alerts/Error";
import Info from "../alerts/Info";
import Select from "../Select";
import TextInput from "../TextInput";

const MatchSpiritScoreForm = componentProps => {
  const initialValues = {
    opponent: {
      rules: 2,
      fouls: 2,
      fair: 2,
      positive: 2,
      communication: 2
    },
    self: {
      rules: 2,
      fouls: 2,
      fair: 2,
      positive: 2,
      communication: 2
    }
  };

  const [_tournamentForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const [status, setStatus] = createSignal("");
  const [error, setError] = createSignal("");
  let message;
  createEffect(
    () => (status() || error()) && message?.scrollIntoView({ block: "nearest" })
  );

  const tournamentQuery = createQuery(
    () => ["tournaments", componentProps.tournamentSlug],
    () => fetchTournamentBySlug(componentProps.tournamentSlug)
  );

  const oppRosterQuery = createQuery(
    () => [
      "tournament-roster",
      componentProps.tournamentSlug,
      componentProps.match[`team_${componentProps.oppTeamNo}`].slug
    ],
    () =>
      fetchTournamentTeamBySlug(
        componentProps.tournamentSlug,
        componentProps.match[`team_${componentProps.oppTeamNo}`].slug,
        tournamentQuery.data.use_uc_registrations
      ),
    {
      get enabled() {
        return tournamentQuery.data?.use_uc_registrations !== undefined;
      }
    }
  );

  const submitSpiritScoreMutation = createMutation({
    mutationFn: submitMatchSpiritScore,
    onSuccess: () => setStatus("Spirit score saved. Thanks!"),
    onError: e => setError(saveErrorMessage(e, "spirit score"))
  });

  const handleSubmit = async values => {
    setStatus("");
    setError("");

    submitSpiritScoreMutation.mutate({
      match_id: componentProps?.match?.id,
      team_id: componentProps?.match[`team_${componentProps.curTeamNo}`].id,
      body: values
    });
  };

  const isValidScore = score => {
    return score >= 0 && score <= 4;
  };

  return (
    <div>
      <Form class="mt-2" onSubmit={values => handleSubmit(values)}>
        <fieldset
          class="space-y-8"
          disabled={submitSpiritScoreMutation.isLoading}
        >
          <h2 class="text-bold text-center text-2xl text-blue-600 dark:text-blue-500">
            {componentProps.match[`team_${componentProps.oppTeamNo}`].name}
          </h2>
          <Field
            name="opponent.rules"
            validate={[
              required("Please add Rules Knowledge and Use score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Rules Knowledge and Use"
                required
              />
            )}
          </Field>
          <Field
            name="opponent.fouls"
            validate={[
              required("Please add Fouls and Body Contact score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Fouls and Body Contact"
                required
              />
            )}
          </Field>
          <Field
            name="opponent.fair"
            validate={[
              required("Please add Fair-Mindedness score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Fair-Mindedness"
                required
              />
            )}
          </Field>
          <Field
            name="opponent.positive"
            validate={[
              required("Please add Positive Attitude and Self-Control score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Positive Attitude and Self-Control"
                required
              />
            )}
          </Field>
          <Field
            name="opponent.communication"
            validate={[
              required("Please add Communication score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Communication"
                required
              />
            )}
          </Field>
          <Field name="opponent.mvp_id">
            {(field, fieldProps) => (
              <Select
                {...fieldProps}
                padding
                value={field.value}
                error={field.error}
                options={oppRosterQuery.data?.map(r => {
                  return {
                    value: tournamentQuery.data?.use_uc_registrations
                      ? r.person.id.toString()
                      : r.player.id.toString(),
                    label: tournamentQuery.data?.use_uc_registrations
                      ? r.person.first_name + " " + r.person.last_name
                      : r.player.full_name
                  };
                })}
                type="text"
                label="MVP"
                placeholder="Choose a Player"
              />
            )}
          </Field>
          <Field name="opponent.msp_id">
            {(field, fieldProps) => (
              <Select
                {...fieldProps}
                padding
                value={field.value}
                error={field.error}
                options={oppRosterQuery.data?.map(r => {
                  return {
                    value: tournamentQuery.data?.use_uc_registrations
                      ? r.person.id.toString()
                      : r.player.id.toString(),
                    label: tournamentQuery.data?.use_uc_registrations
                      ? r.person.first_name + " " + r.person.last_name
                      : r.player.full_name
                  };
                })}
                type="text"
                label="MSP"
                placeholder="Choose a Player"
              />
            )}
          </Field>

          <h2 class="text-bold text-center text-2xl text-blue-600 dark:text-blue-500">
            Self Score
            <br />(
            {componentProps.match[`team_${componentProps.curTeamNo}`].name})
          </h2>
          <Field
            name="self.rules"
            validate={[
              required("Please add Rules Knowledge and Use (self) score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Rules Knowledge and Use (self)"
                required
              />
            )}
          </Field>
          <Field
            name="self.fouls"
            validate={[
              required("Please add Fouls and Body Contact (self) score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Fouls and Body Contact (self)"
                required
              />
            )}
          </Field>
          <Field
            name="self.fair"
            validate={[
              required("Please add Fair-Mindedness (self) score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Fair-Mindedness (self)"
                required
              />
            )}
          </Field>
          <Field
            name="self.positive"
            validate={[
              required(
                "Please add Positive Attitude and Self-Control (self) score."
              ),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Positive Attitude and Self-Control (self)"
                required
              />
            )}
          </Field>
          <Field
            name="self.communication"
            validate={[
              required("Please add Communication (self) score."),
              custom(isValidScore, "Please enter a score between 0 to 4")
            ]}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                type="number"
                label="Communication (self)"
                required
              />
            )}
          </Field>
          <Field
            name="self.comments"
            validate={maxLength(400, "Maximum length is 400 characters")}
          >
            {(field, props) => (
              <TextInput
                {...props}
                padding
                value={field.value}
                error={field.error}
                label="Comments (if any)"
              />
            )}
          </Field>
          <button
            type="submit"
            disabled={submitSpiritScoreMutation.isLoading}
            aria-busy={submitSpiritScoreMutation.isLoading}
            class="w-full rounded-lg bg-blue-700 px-5 py-2.5 text-center text-sm font-medium text-white hover:bg-blue-800 focus:outline-none focus:ring-2 focus:ring-field-indigo-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-blue-600 dark:hover:bg-blue-700 dark:focus:ring-blue-800 sm:w-auto"
          >
            {submitSpiritScoreMutation.isLoading
              ? "Submitting…"
              : "Submit Spirit Score"}
          </button>
          <div ref={message}>
            <Show when={error()}>
              <Error text={error()} />
            </Show>
            <Show when={status()}>
              <Info text={status()} />
            </Show>
          </div>
        </fieldset>
      </Form>
    </div>
  );
};

export default MatchSpiritScoreForm;
