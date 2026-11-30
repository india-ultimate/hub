import {
  createForm,
  maxRange,
  minRange,
  required,
  setValues
} from "@modular-forms/solid";
import { useNavigate, useParams } from "@solidjs/router";
import { createEffect, createSignal, Show } from "solid-js";

import { useStore } from "../store";
import { getCookie, getPlayer } from "../utils";
import Error from "./alerts/Error";
import DocumentPage from "./DocumentPage";
import TextAreaInput from "./TextAreaInput";
import TextInput from "./TextInput";
import Button from "./ui/Button";
import Card from "./ui/Card";

const CommentaryInfo = () => {
  const [store, { setPlayerById }] = useStore();

  const initialValues = {};
  const [commentaryInfoForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const [player, setPlayer] = createSignal();
  const [status, setStatus] = createSignal("");
  const [error, setError] = createSignal("");

  const params = useParams();
  const navigate = useNavigate();

  createEffect(() => {
    const player = getPlayer(store.data, Number(params.playerId));
    setPlayer(player);

    if (player?.commentary_info) {
      setValues(commentaryInfoForm, player.commentary_info);
    }
  });

  // handleSubmit function to handle form submission
  const handleSubmit = async values => {
    let data = { ...values, player_id: player()?.id };

    setStatus("");
    setError("");

    try {
      const response = await fetch("/api/commentary-info", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: JSON.stringify(data)
      });

      if (response.ok) {
        const data = await response.json();
        setPlayerById({ ...player(), commentary_info: data });

        navigate("/dashboard", { replace: true });
      } else {
        const message = await response.json();
        const text = message?.message || JSON.stringify(message);
        setStatus(`${text}`);
      }
    } catch (error) {
      setError(`An error occurred while submitting commentary info: ${error}`);
    }
  };

  return (
    <DocumentPage
      crumb="Commentary Info"
      title={`Commentary Info for ${player()?.full_name}`}
      player={player()}
      missing={`Commentary info for player ${params.playerId} not accessible.`}
    >
      <Card as="div">
        <Form class="space-y-6" onSubmit={values => handleSubmit(values)}>
          <Field
            name="jersey_number"
            validate={[
              required("Enter your Jersey Number"),
              minRange(0, "Jersey Number should be greater than 0"),
              maxRange(9999, "Jersey Number should be less than 9999")
            ]}
          >
            {(field, props) => (
              <TextInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="number"
                label="Jersey Number"
                placeholder="99"
                required
              />
            )}
          </Field>
          <Field
            name="ultimate_origin"
            validate={[required("Enter your story!")]}
          >
            {(field, props) => (
              <TextAreaInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="text"
                label="Which year did you first play ultimate, and in which team/city did you start playing with?"
                placeholder="2018, BPHC Ultimate, Hyderabad"
                required
              />
            )}
          </Field>
          <Field name="ultimate_attraction">
            {(field, props) => (
              <TextAreaInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="text"
                label="What attracted you to Ultimate and made you join the sport?"
                placeholder="Mixed Gender & Self Refereed"
              />
            )}
          </Field>
          <Field name="ultimate_fav_role">
            {(field, props) => (
              <TextAreaInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="text"
                label="What's your favorite thing to do while playing Ultimate? (eg, type of throw, role, playing position)"
                placeholder="Cutting & IO Hucks"
              />
            )}
          </Field>
          <Field name="ultimate_fav_exp">
            {(field, props) => (
              <TextAreaInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="text"
                label="Share something about your Ultimate tournament experiences (eg. Favorite tournaments, national / state campaigns)"
                placeholder="Sakkath 2022"
              />
            )}
          </Field>
          <Field name="interests">
            {(field, props) => (
              <TextAreaInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="text"
                label="Share something about your profession / career interests"
                placeholder="Love to code!"
              />
            )}
          </Field>
          <Field name="fun_fact">
            {(field, props) => (
              <TextAreaInput
                padding
                {...props}
                value={field.value}
                error={field.error}
                type="text"
                label="Share a fun fact about you"
                placeholder="Dropped a pull every tournament xD"
              />
            )}
          </Field>

          <Button type="submit" class="w-full sm:w-auto">
            Save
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
          <Error text={status()} />
        </div>
      </Show>
    </DocumentPage>
  );
};

export default CommentaryInfo;
