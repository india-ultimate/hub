import { createForm, required } from "@modular-forms/solid";
import { useParams } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { pencilSquare } from "solid-heroicons/solid-mini";
import { createEffect, createSignal, Show } from "solid-js";

import { useStore } from "../../store";
import { withinUploadLimits } from "../../uploads";
import { getCookie, getPlayer } from "../../utils";
import Error from "../alerts/Error";
import DocumentPage from "../DocumentPage";
import FileInput from "../FileInput";
import StatusStepper from "../StatusStepper";
import Button from "../ui/Button";
import Card from "../ui/Card";
import SuccessMoment from "../ui/SuccessMoment";
import AccreditationInformation from "./AccreditationInformation";

const Accreditation = () => {
  const [store, { setPlayerById }] = useStore();

  const initialValues = {};
  const [_accreditationForm, { Form, Field }] = createForm({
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
    const { certificate } = values;
    const data = { player_id: player()?.id };

    const formData = new FormData();
    formData.append("accreditation", JSON.stringify(data));
    formData.append("certificate", certificate);

    setSaved(false);
    setStatus("");
    setError("");

    try {
      const response = await fetch("/api/accreditation", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: formData
      });
      if (response.ok) {
        setSaved(true);
        const data = await response.json();
        setPlayerById({ ...player(), accreditation: data });
        setEdit(false);
      } else {
        const message = await response.json();
        const text = message?.message || JSON.stringify(message);
        setStatus(`${text}`);
      }
    } catch (error) {
      setError(
        `An error occurred while submitting accreditation data: ${error}`
      );
    }
  };

  return (
    <DocumentPage
      crumb="Accreditation"
      title={`Accreditation details for ${player()?.full_name}`}
      player={player()}
      missing={`Accreditation information for player ${params.playerId} not accessible.`}
    >
      <Show when={saved()}>
        <div class="mb-4">
          <SuccessMoment celebrate text="Accreditation saved." />
        </div>
      </Show>
      <Show when={player()?.accreditation && !edit()}>
        <AccreditationInformation accreditation={player()?.accreditation} />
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
      <Show when={!player()?.accreditation || edit()}>
        <Card as="div">
          <Form class="space-y-6" onSubmit={values => handleSubmit(values)}>
            <Field
              name="certificate"
              type="File"
              validate={[
                required("Please upload your accreditation certificate."),
                withinUploadLimits
              ]}
            >
              {(field, props) => (
                <FileInput
                  {...props}
                  class="!px-0"
                  accept={"application/pdf"}
                  value={field.value}
                  error={field.error}
                  label="Upload Accreditation Certificate (PDF)"
                  subLabel="Upload the PDF you downloaded from WFDF Academy. We read the level, dates and Certificate Code from it, and the name on it must match the player's. Certificates from the old rules.wfdf.sport site can't be added. Uploading directly from Google Drive is not supported, so download it to your device first."
                  required
                />
              )}
            </Field>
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

export default Accreditation;
