import { createForm, required } from "@modular-forms/solid";
import { A, useParams } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { pencilSquare } from "solid-heroicons/solid";
import { createEffect, createSignal, Show } from "solid-js";

import { apiError } from "../apiError";
import { useStore } from "../store";
import { withinUploadLimits } from "../uploads";
import { errorText, getCookie, getPlayer, isCollegeIdActive } from "../utils";
import Error from "./alerts/Error";
import CollegeIDInformation from "./CollegeIDInformation";
import DocumentPage from "./DocumentPage";
import FileInput from "./FileInput";
import StatusStepper from "./StatusStepper";
import TextInput from "./TextInput";
import Button from "./ui/Button";
import Card from "./ui/Card";
import DiscSpinner from "./ui/DiscSpinner";
import SuccessMoment from "./ui/SuccessMoment";

const CollegeID = () => {
  const [store, { setPlayerById }] = useStore();

  const initialValues = {};
  const [_accreditationForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const [edit, setEdit] = createSignal(false);
  const [loading, setLoading] = createSignal(false);
  const [player, setPlayer] = createSignal();
  const [saved, setSaved] = createSignal(false);
  const [status, setStatus] = createSignal("");
  const [error, setError] = createSignal("");

  const params = useParams();
  createEffect(() => {
    const player = getPlayer(store.data, Number(params.playerId));
    setPlayer(player);
  });

  // handleSubmit function to handle form submission
  const handleSubmit = async values => {
    setLoading(true);
    const { card_front, card_back, ...collegeIdData } = values;
    let data = { ...collegeIdData, player_id: player()?.id };

    const formData = new FormData();
    formData.append("college_id", JSON.stringify(data));
    formData.append("card_front", card_front);
    formData.append("card_back", card_back);

    setSaved(false);
    setStatus("");
    setError("");

    try {
      const response = await fetch("/api/college-id", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: formData
      });
      if (response.ok) {
        setSaved(true);
        const data = await response.json();
        setPlayerById({ ...player(), college_id: data });
        setEdit(false);
      } else {
        setError((await apiError(response)).message);
      }
    } catch (error) {
      setError(errorText(error));
    }
    setLoading(false);
  };

  return (
    <DocumentPage
      crumb="College ID"
      title={`College ID details for ${player()?.full_name}`}
      player={player()}
      missing={`College ID information for player ${params.playerId} not accessible.`}
    >
      <Show when={saved()}>
        <div class="mb-4">
          <SuccessMoment celebrate text="College ID saved." />
        </div>
      </Show>
      <Show
        when={
          !edit() &&
          player()?.occupation === "College-Student" &&
          !player()?.guardian &&
          !isCollegeIdActive(player()?.college_id)
        }
      >
        <p class="mb-4 text-sm text-gray-700 dark:text-gray-300">
          Finished college?{" "}
          <A
            href={`/edit/registration/${player()?.id}`}
            class="font-semibold text-blue-600 underline dark:text-blue-500"
          >
            Update your profile to change your occupation
          </A>{" "}
          and this step goes away.
        </p>
      </Show>
      <Show when={player()?.college_id && !edit()}>
        <CollegeIDInformation college_id={player()?.college_id} />
        <Button
          variant="ghost"
          class="my-4"
          onClick={() => {
            setSaved(false);
            setEdit(!edit());
          }}
        >
          <Icon path={pencilSquare} class="h-5 w-5" aria-hidden="true" />
          Edit
        </Button>
        <StatusStepper player={player()} />
      </Show>
      <Show when={!player()?.college_id || edit()}>
        <Card as="div">
          <Form class="space-y-6" onSubmit={values => handleSubmit(values)}>
            <Field
              name="card_front"
              type="File"
              validate={[
                required("Please upload your College ID Card's Front Side."),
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
                  label="Upload College ID Card's Front Side"
                  subLabel="Note: Uploading directly from Google Drive is not supported. Please download to device and upload as a file."
                  required
                />
              )}
            </Field>
            <Field
              name="card_back"
              type="File"
              validate={[
                required("Please upload your College ID Card's Back Side."),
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
                  label="Upload College ID Card's Back Side"
                  subLabel="Note: Uploading directly from Google Drive is not supported. Please download to device and upload as a file."
                  required
                />
              )}
            </Field>
            <Field
              name="expiry"
              validate={[
                required("Please enter expiry date of College ID Card.")
              ]}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="date"
                  label="Expiry Date of College ID Card"
                  required
                />
              )}
            </Field>
            <Show when={error() || status()}>
              <Error text={error() || status()} />
            </Show>
            <Button type="submit" disabled={loading()} class="w-full sm:w-auto">
              <Show when={loading()} fallback={"Submit"}>
                <DiscSpinner />
                <span class="sr-only">Submitting</span>
              </Show>
            </Button>
          </Form>
        </Card>
      </Show>
    </DocumentPage>
  );
};

export default CollegeID;
