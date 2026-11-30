import { createForm, required } from "@modular-forms/solid";
import { useParams } from "@solidjs/router";
import { Icon } from "solid-heroicons";
import { chevronDown } from "solid-heroicons/solid";
import { createEffect, createSignal, Show } from "solid-js";

import { useStore } from "../store";
import { getCookie, getPlayer } from "../utils";
import Error from "./alerts/Error";
import Info from "./alerts/Info";
import DocumentPage from "./DocumentPage";
import StatusStepper from "./StatusStepper";
import TextInput from "./TextInput";
import Button from "./ui/Button";
import Card from "./ui/Card";
import DefList from "./ui/DefList";
import DiscSpinner from "./ui/DiscSpinner";
import SuccessMoment from "./ui/SuccessMoment";

const SAVED = "Player's Ultimate Central ID saved!";

const UltimateCentralLogin = () => {
  const [store, { setPlayerById }] = useStore();
  const initialValues = {};
  const [_form, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const [player, setPlayer] = createSignal();
  const [status, setStatus] = createSignal("");
  const [error, setError] = createSignal("");

  const params = useParams();
  createEffect(() => {
    const player = getPlayer(store.data, Number(params.playerId));
    setPlayer(player);
  });

  const handleSubmit = async values => {
    const data = { ...values, player_id: player()?.id };
    setError("");
    setStatus(<DiscSpinner standalone size={24} />);

    try {
      const response = await fetch("/api/upai/me", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: JSON.stringify(data)
      });
      setStatus("");
      if (response.ok) {
        setStatus(SAVED);
        const data = await response.json();
        setPlayerById(data);
      } else {
        const message = await response.json();
        const text =
          response.status === 403 && message.id
            ? `Ultimate Central profile already linked to ${message.full_name} (${message.id}) [${message.email}]`
            : message?.message || JSON.stringify(message);
        setError(`${text}`);
      }
    } catch (error) {
      setError(
        `An error occurred while logging into Ultimate central: ${error}`
      );
    }
  };

  return (
    <DocumentPage
      crumb="Ultimate Central"
      title={`Ultimate Central profile details for ${player()?.full_name}`}
      player={player()}
      missing={`Player information for player ${params.playerId} not accessible.`}
    >
      <Show
        when={!player()?.ultimate_central_id}
        fallback={
          <>
            <Show when={status() === SAVED}>
              <div class="mb-4">
                <SuccessMoment celebrate text={SAVED} />
              </div>
            </Show>
            <DefList
              rows={[
                { label: "ID", value: player()?.ultimate_central_id },
                { label: "Email", value: player()?.uc_person?.email }
              ]}
            />
            <StatusStepper player={player()} />
          </>
        }
      >
        <div class="mb-4">
          <Info text="We only use your Ultimate Central (indiaultimate.org) credentials to authenticate against the Ultimate Central site, and fetch your profile information." />
        </div>
        <details class="group mb-4">
          <summary class="inline-flex min-h-[44px] cursor-pointer items-center gap-1 font-semibold text-field-indigo-500">
            Why we ask for your password
            <Icon
              path={chevronDown}
              class="h-4 w-4 transition-transform duration-150 group-open:rotate-180"
              aria-hidden="true"
            />
          </summary>
          <p class="mt-1 text-gray-700">
            Ultimate Central has a beta implementation of OAuth2, and requires
            us to ask for your password, unlike the OAuth2 implementations by
            other providers like Google or Facebook. The API spec provided by
            Ultimate Central is{" "}
            <a
              href="https://docs.google.com/document/d/148SFmTpsdon5xoGpAeNCokrpaPKKOSDtrLNBHOIq5c4/edit#heading=h.px865pu3sfvw"
              class="font-semibold text-field-indigo-500 underline"
            >
              here
            </a>
            , and our code for authentication is{" "}
            <a
              href="https://github.com/india-ultimate/hub/blob/admin-views/server/api.py#L505"
              class="font-semibold text-field-indigo-500 underline"
            >
              here
            </a>
            , in case you are curious.
          </p>
        </details>
        <Card as="div">
          <Form class="space-y-6" onSubmit={values => handleSubmit(values)}>
            <Field
              name="username"
              validate={required("Please enter the Ultimate Central email.")}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="text"
                  label="Ultimate Central email"
                  placeholder="john.doe@gmail.com"
                  required
                />
              )}
            </Field>
            <Field
              name="password"
              validate={required("Please enter the Ultimate Central password.")}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="password"
                  label="Ultimate Central password"
                  placeholder="**********"
                  required
                />
              )}
            </Field>
            <Show when={error()}>
              <Error text={error()} />
            </Show>
            <Show when={status() && status() !== SAVED}>
              <DiscSpinner standalone size={24} />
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

export default UltimateCentralLogin;
