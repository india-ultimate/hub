import { createForm, getValue, required } from "@modular-forms/solid";
import { useParams } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { pencilSquare } from "solid-heroicons/solid-mini";
import { createEffect, createSignal, Match, Show, Switch } from "solid-js";

import { vaccinationChoices } from "../constants";
import { useStore } from "../store";
import { withinUploadLimits } from "../uploads";
import { getCookie, getPlayer } from "../utils";
import Error from "./alerts/Error";
import Checkbox from "./Checkbox";
import DocumentPage from "./DocumentPage";
import FileInput from "./FileInput";
import Select from "./Select";
import StatusStepper from "./StatusStepper";
import TextInput from "./TextInput";
import Button from "./ui/Button";
import Card from "./ui/Card";
import SuccessMoment from "./ui/SuccessMoment";
import VaccinationInformation from "./VaccinationInformation";

const Vaccination = () => {
  const [store, { setPlayerById }] = useStore();

  const initialValues = { is_vaccinated: true };
  const [vaccinationForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const [edit, setEdit] = createSignal(false);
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
    const { certificate, ...vaccinationData } = values;
    const data = { ...vaccinationData, player_id: player()?.id };

    const formData = new FormData();
    formData.append("vaccination", JSON.stringify(data));
    formData.append("certificate", certificate);

    setSaved(false);
    setStatus("");
    setError("");

    try {
      const response = await fetch("/api/vaccination", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: formData
      });
      if (response.ok) {
        setSaved(true);
        const data = await response.json();
        setPlayerById({ ...player(), vaccination: data });
        setEdit(false);
      } else {
        const message = await response.json();
        const text = message?.message || JSON.stringify(message);
        setStatus(`${text}`);
      }
    } catch (error) {
      setError(`An error occurred while submitting vaccination data: ${error}`);
    }
  };

  return (
    <DocumentPage
      crumb="Vaccination"
      title={`Vaccination details for ${player()?.full_name}`}
      player={player()}
      missing={`Vaccination information for player ${params.playerId} not accessible.`}
    >
      <Show when={saved()}>
        <div class="mb-4">
          <SuccessMoment celebrate text="Vaccination details saved." />
        </div>
      </Show>
      <Show when={player()?.vaccination && !edit()}>
        <VaccinationInformation vaccination={player()?.vaccination} />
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
      <Show when={!player()?.vaccination || edit()}>
        <Card as="div">
          <Form class="space-y-6" onSubmit={values => handleSubmit(values)}>
            <Field name="is_vaccinated" type="boolean">
              {(field, props) => (
                <Checkbox
                  {...props}
                  padding
                  checked={field.value}
                  value={field.value}
                  error={field.error}
                  label="Are you vaccinated?"
                />
              )}
            </Field>
            <Switch>
              <Match when={getValue(vaccinationForm, "is_vaccinated")}>
                <div class="space-y-6">
                  <Field
                    name="name"
                    validate={required("Please select your vaccination.")}
                  >
                    {(field, props) => (
                      <Select
                        {...props}
                        padding
                        value={field.value}
                        error={field.error}
                        options={vaccinationChoices}
                        type="text"
                        label="Name of the vaccination"
                        placeholder="Vaccination Name?"
                        required
                      />
                    )}
                  </Field>
                  <Field
                    name="certificate"
                    type="File"
                    validate={[
                      required("Please add your vaccination certificate."),
                      withinUploadLimits
                    ]}
                  >
                    {(field, props) => (
                      <FileInput
                        {...props}
                        class="!px-0"
                        accept={"image/*,application/pdf"}
                        value={field.value}
                        error={field.error}
                        label="Upload Certificate"
                        subLabel="Note: Uploading directly from Google Drive is not supported. Please download to device and upload as a file."
                        required
                      />
                    )}
                  </Field>
                </div>
              </Match>
              <Match when={!getValue(vaccinationForm, "is_vaccinated")}>
                <Field
                  name="explain_not_vaccinated"
                  validate={required(
                    "Please add an explanation for not being vaccinated."
                  )}
                >
                  {(field, props) => (
                    <TextInput
                      {...props}
                      padding
                      value={field.value}
                      error={field.error}
                      type="text"
                      label="Reason for not being vaccinated"
                      placeholder="I have a medical condition..."
                      required
                    />
                  )}
                </Field>
              </Match>
            </Switch>
            <Show when={error() || status()}>
              <Error text={error() || status()} />
            </Show>
            <Button type="submit" class="w-full sm:w-auto">
              Submit
            </Button>
          </Form>
        </Card>
      </Show>
    </DocumentPage>
  );
};

export default Vaccination;
