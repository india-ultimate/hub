import { createForm, required } from "@modular-forms/solid";
import { createMutation } from "@tanstack/solid-query";
import { createEffect, createSignal, Show } from "solid-js";

import { submitMatchScore } from "../../queries";
import { saveErrorMessage } from "../../utils";
import Error from "../alerts/Error";
import Info from "../alerts/Info";
import TextInput from "../TextInput";

const MatchScoreForm = componentProps => {
  const initialValues = {
    team_1_score: null,
    team_2_score: null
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

  const submitMatchScoreMutation = createMutation({
    mutationFn: submitMatchScore,
    onSuccess: match => {
      setStatus(
        match?.status === "COM"
          ? "Score saved. Both teams agree, so it's final."
          : "Score sent. It's final once the other team's score matches yours."
      );
    },
    onError: e => setError(saveErrorMessage(e, "score"))
  });

  const handleSubmit = async values => {
    setStatus("");
    setError("");

    submitMatchScoreMutation.mutate({
      match_id: componentProps?.match?.id,
      body: values
    });
  };

  return (
    <Form class="mt-2" onSubmit={values => handleSubmit(values)}>
      <fieldset class="space-y-8" disabled={submitMatchScoreMutation.isLoading}>
        <Field
          name={`team_${componentProps.currTeamNo}_score`}
          validate={required("Please add the team's score.")}
        >
          {(field, props) => (
            <TextInput
              {...props}
              padding
              value={field.value}
              error={field.error}
              type="number"
              label={
                componentProps.match[`team_${componentProps.currTeamNo}`].name
              }
              required
            />
          )}
        </Field>
        <Field
          name={`team_${componentProps.oppTeamNo}_score`}
          validate={required("Please add the team's score.")}
        >
          {(field, props) => (
            <TextInput
              {...props}
              padding
              value={field.value}
              error={field.error}
              type="number"
              label={
                componentProps.match[`team_${componentProps.oppTeamNo}`].name
              }
              required
            />
          )}
        </Field>
        <button
          type="submit"
          disabled={submitMatchScoreMutation.isLoading}
          aria-busy={submitMatchScoreMutation.isLoading}
          class="w-full rounded-lg bg-blue-700 px-5 py-2.5 text-center text-sm font-medium text-white hover:bg-blue-800 focus:outline-none focus:ring-2 focus:ring-field-indigo-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-blue-600 dark:hover:bg-blue-700 dark:focus:ring-blue-800 sm:w-auto"
        >
          {submitMatchScoreMutation.isLoading ? "Submitting…" : "Submit Score"}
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
  );
};

export default MatchScoreForm;
