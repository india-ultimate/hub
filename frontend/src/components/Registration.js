import {
  createForm,
  custom,
  // validators
  email,
  getValue,
  maxLength,
  minLength,
  pattern,
  required,
  reset,
  setValue
} from "@modular-forms/solid";
import { useParams } from "@solidjs/router";
import { A } from "@solidjs/router";
import { inboxStack } from "solid-heroicons/solid";
import { createEffect, createSignal, For, Match, Show, Switch } from "solid-js";

import {
  genderChoices,
  majorAge,
  matchUpChoices,
  minAge,
  occupationChoices,
  relationChoices,
  stateChoices
} from "../constants";
import { Bar, Loading } from "../skeletons/primitives";
import { useStore } from "../store";
import { findPlayerById, getAge, getCookie, isoDay, todayIST } from "../utils";
import Error from "./alerts/Error";
import Info from "./alerts/Info";
import Warning from "./alerts/Warning";
import Breadcrumbs from "./Breadcrumbs";
import Checkbox from "./Checkbox";
import RegistrationSuccess from "./RegistrationSuccess";
import Select from "./Select";
import TextInput from "./TextInput";
import Button from "./ui/Button";
import Card from "./ui/Card";
import Dot from "./ui/Dot";
import PageTitle from "./ui/PageTitle";

const Section = props => (
  <Card as="section" aria-labelledby={props.id}>
    <h2
      id={props.id}
      class="mb-4 font-display text-lg font-extrabold text-gray-900"
    >
      {props.title}
      <Dot tone={props.tone ?? "indigo"} />
    </h2>
    <div class="space-y-5">{props.children}</div>
  </Card>
);

const RegistrationForm = props => {
  const csrftoken = getCookie("csrftoken");

  // UI signals
  const [error, setError] = createSignal("");
  const [player, setPlayer] = createSignal();

  const [
    store,
    { setPlayer: setStorePlayer, addWard, setPlayerById, authPending }
  ] = useStore();
  const pending = () => !store.data.id && authPending();

  const today = todayIST();
  const oldest = todayIST();
  oldest.setFullYear(oldest.getFullYear() - minAge);
  const maxDate = isoDay(oldest);

  const validateMinAge = value => {
    const yearEnd = new Date(today.getFullYear(), 11, 31);
    return getAge(value, yearEnd) >= minAge;
  };

  const notUserEmail = value => {
    return store?.data?.email !== value;
  };

  const [ward, setWard] = createSignal(props.ward);

  const validateDateOfBirth = value => {
    const age = getAge(value);
    return ward() ? age < majorAge : true;
  };

  const [selfForm, setSelfForm] = createSignal(!props.ward && !props.others);
  createEffect(() => {
    setSelfForm(!ward() && !props.others);
  });

  const initialValues = {};

  const params = useParams();
  const [editForm, setEditForm] = createSignal(!!params.playerId);

  const [registrationForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  createEffect(() => {
    if (store.data.id) {
      const playerData = findPlayerById(store.data, Number(params.playerId));
      setWard(props.ward || !!playerData?.guardian);
      reset(registrationForm, {
        initialValues: selfForm()
          ? { ...store.data, ...playerData }
          : playerData
      });
      // NOTE: reset above doesn't seem to set this field by default.
      setValue(
        registrationForm,
        "educational_institution",
        playerData?.educational_institution,
        { shouldTouched: true }
      );
    }
  });

  const submitFormData = async formData => {
    // Edits of anyone's profile go to one endpoint; the others only create.
    const url = editForm()
      ? "/api/registration"
      : props.others
        ? "/api/registration/others"
        : props.ward
          ? "/api/registration/ward"
          : getAge(formData.date_of_birth) < majorAge
            ? "/api/registration/guardian"
            : "/api/registration";

    // If match_up field is not shown, use gender as match_up
    if (!formData.match_up) {
      formData.match_up = formData.gender;
    }

    const bodyData = editForm()
      ? { ...formData, player_id: Number(params.playerId) }
      : formData;

    if (ward()) {
      formData.occupation = "Student";
    }

    try {
      const response = await fetch(url, {
        method: editForm() ? "PUT" : "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrftoken
        },
        body: JSON.stringify(bodyData)
      });

      if (response.ok) {
        console.log("Player created successfully");
        const playerData = await response.json();
        setPlayer(playerData);
        if (selfForm()) {
          setStorePlayer(playerData);
        } else if (ward()) {
          editForm() ? setPlayerById(playerData) : addWard(playerData);
        }
        setEditForm(false);
      } else {
        if (response.status == 400) {
          const error = await response.json();
          setError(error.message);
        } else {
          setError(
            `Server returned an error: ${response.statusText} (${response.status})`
          );
        }
      }
    } catch (error) {
      setError(`An error occurred: ${error}`);
    }
  };

  const title = () =>
    props.others
      ? "Register a player"
      : ward()
        ? editForm()
          ? "Your ward's profile"
          : "Register your ward"
        : "Your profile";

  return (
    <div class="mx-auto max-w-[640px]">
      <Breadcrumbs
        icon={inboxStack}
        pageList={[
          { url: "/dashboard", name: "Dashboard" },
          { name: "Registration" }
        ]}
      />
      <Show
        when={!player()}
        fallback={
          <RegistrationSuccess
            player={player()}
            others={props.others}
            ward={ward()}
          />
        }
      >
        <PageTitle eyebrow="Registration" title={title()} />
        <Switch>
          <Match when={props.others}>
            <Warning>
              You are filling up the registration form for a different player.
              Please make sure you enter their details correctly! You will be
              unable to edit the details submitted, unless you have access to
              the email address mentioned here.
            </Warning>
          </Match>
          <Match when={ward()}>
            <Warning>
              You are filling up the registration form for a ward. Please be
              sure that you are legally eligible to fill-up this form!
            </Warning>
          </Match>
        </Switch>
        <Show when={pending()}>
          <Loading label="Loading registration form" class="space-y-4">
            <For each={[0, 1, 2]}>
              {() => <Bar class="h-40 w-full !rounded-2xl" />}
            </For>
            <Bar class="h-11 w-28 !rounded-xl" />
          </Loading>
        </Show>
        <Form
          class={`space-y-4 ${pending() ? "hidden" : ""}`}
          onSubmit={values => submitFormData(values)}
        >
          <Section
            id="about-heading"
            title={selfForm() ? "About you" : "About the player"}
          >
            <Show when={!editForm() && !selfForm() && ward()}>
              <Field
                name="relation"
                validate={required("Please select your relation to the ward.")}
              >
                {(field, props) => (
                  <Select
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    options={relationChoices}
                    type="text"
                    label="Relation to the ward"
                    placeholder="Parent / Legal Guardian ?"
                    required
                  />
                )}
              </Field>
            </Show>
            <Field
              name="first_name"
              validate={required("Please enter first name.")}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="text"
                  label="First Name"
                  placeholder="Maitreyi"
                  required
                />
              )}
            </Field>
            <Field
              name="last_name"
              validate={required("Please enter last name.")}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="text"
                  label="Last Name"
                  placeholder="Devi"
                  required
                />
              )}
            </Field>
            <Field
              name="date_of_birth"
              validate={[
                required("Please enter date of birth."),
                custom(
                  validateMinAge,
                  `Players need to be at least ${minAge} years old by the end of the calendar year to register. They will be allowed to participate in India Ultimate events only if they are ${minAge} years old on the start day of the event.`
                ),
                custom(
                  validateDateOfBirth,
                  editForm()
                    ? "Minors need to have a guardian and adults cannot. Use the correct age!"
                    : ward()
                      ? `Minors need to be under ${majorAge}. Use the adults form, otherwise`
                      : `Use the minors form if the player is less than ${majorAge} years old`
                )
              ]}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="date"
                  max={maxDate}
                  label="Date of Birth"
                  placeholder={maxDate}
                  required
                />
              )}
            </Field>
            <Field name="gender" validate={required("Please select gender.")}>
              {(field, props) => (
                <Select
                  {...props}
                  padding
                  value={field.value}
                  options={genderChoices}
                  error={field.error}
                  label="Gender"
                  placeholder="You identify as a ...?"
                  required
                />
              )}
            </Field>
            <Show when={getValue(registrationForm, "gender") === "O"}>
              <Field
                name="other_gender"
                validate={[
                  maxLength(30, "Gender cannot be more than 30 chars")
                ]}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Other Gender:"
                    placeholder="Non-Binary"
                  />
                )}
              </Field>
              <Field
                name="match_up"
                validate={required(
                  "Please select players you'd like to match-up against."
                )}
              >
                {(field, props) => (
                  <Select
                    {...props}
                    padding
                    value={field.value}
                    options={matchUpChoices}
                    error={field.error}
                    label="Match-up against"
                    placeholder="male-matching/female-matching?"
                    required
                  />
                )}
              </Field>
            </Show>
          </Section>
          <Section id="contact-heading" title="Contact" tone="peacock">
            <Show when={!editForm() && !selfForm()}>
              <Field
                name="email"
                type="string"
                validate={[
                  required("Please enter email address of the player."),
                  email("Please enter a valid email address."),
                  custom(
                    notUserEmail,
                    <p>
                      The player's email ID cannot be the same as the guardian's
                      email. If you are a player, please use the players' form,{" "}
                      <A
                        class="font-medium text-field-indigo-500 underline hover:no-underline"
                        href="/registration/me"
                      >
                        here
                      </A>
                      .
                    </p>
                  )
                ]}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Email of the Player"
                    placeholder="player.name@email.com"
                    required
                  />
                )}
              </Field>
              <Show when={ward()}>
                <Info
                  text={
                    <>
                      Entering an email address for your ward will allow them to
                      edit their profile information or for a smooth transition
                      when they become an adult. If they don't have their own
                      email address you can use a modified version of your own
                      email address with a <code>+tag</code> suffix. For
                      example, if you address is{" "}
                      <code>uncle.ben@gmail.com</code>, you can use{" "}
                      <code>uncle.ben+peter@gmail.com</code> as your wards'
                      email. This <code>+</code> suffix email address is
                      supported by most popular Email services.
                    </>
                  }
                />
              </Show>
            </Show>
            <Field
              name="phone"
              validate={[
                required("Please enter a phone number."),
                pattern(
                  /^\+\d+$/,
                  "Enter a phone number along with the country code"
                ),
                minLength(8, "Phone number must be at least 8 digits long")
              ]}
            >
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="text"
                  label="Phone number"
                  placeholder="+919998887776"
                  required
                />
              )}
            </Field>
          </Section>
          <Section id="play-heading" title="Where you play" tone="green">
            <Show when={!ward()}>
              <Field
                name="occupation"
                validate={required("Please select your occupation.")}
              >
                {(field, props) => (
                  <Select
                    {...props}
                    padding
                    value={field.value}
                    options={occupationChoices}
                    error={field.error}
                    label="Occupation"
                    placeholder="What do you do?"
                    required
                  />
                )}
              </Field>
            </Show>
            <Show
              when={
                ward() ||
                getValue(registrationForm, "occupation") === "Student" ||
                getValue(registrationForm, "occupation") === "College-Student"
              }
            >
              <Field
                name="educational_institution"
                validate={required("Please enter Educational institution.")}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Educational Institution"
                    placeholder="Bangalore Public School"
                    required
                  />
                )}
              </Field>
            </Show>
            <Field name="city" validate={required("Please enter City")}>
              {(field, props) => (
                <TextInput
                  {...props}
                  padding
                  value={field.value}
                  error={field.error}
                  type="text"
                  label="City"
                  placeholder="Bengaluru"
                  required
                />
              )}
            </Field>
            <Field name="not_in_india" type="boolean">
              {(field, props) => (
                <Checkbox
                  {...props}
                  padding
                  checked={field.value}
                  value={field.value}
                  error={field.error}
                  label={
                    selfForm() ? "I'm not in India" : "Player not in India"
                  }
                />
              )}
            </Field>
            <Show when={!getValue(registrationForm, "not_in_india")}>
              <Field
                name="state_ut"
                validate={required("Please select State or UT")}
              >
                {(field, props) => (
                  <Select
                    {...props}
                    padding
                    value={field.value}
                    options={stateChoices}
                    error={field.error}
                    label="State / UT"
                    placeholder="Which State/UT are you in?"
                    required
                  />
                )}
              </Field>
            </Show>
          </Section>
          <Show
            when={
              getAge(getValue(registrationForm, "date_of_birth")) < majorAge &&
              !editForm()
            }
          >
            <Section id="guardian-heading" title="Guardian" tone="saffron">
              <Field
                name="guardian_first_name"
                validate={required("Please enter guardian's first name.")}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Guardian's First Name"
                    placeholder="Maitreyi"
                    required
                  />
                )}
              </Field>
              <Field
                name="guardian_last_name"
                validate={required("Please enter guardian's last name.")}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Guardian's Last Name"
                    placeholder="Devi"
                    required
                  />
                )}
              </Field>
              <Field
                name="guardian_email"
                type="string"
                validate={[
                  required("Please enter your Guardian's email address."),
                  email("Please enter a valid email address."),
                  custom(
                    notUserEmail,
                    <p>
                      If you are a guardian filling up the form for a ward,
                      please use the form{" "}
                      <A
                        class="font-medium text-field-indigo-500 underline hover:no-underline"
                        href="/registration/ward"
                      >
                        here
                      </A>
                    </p>
                  )
                ]}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Guardian's Email"
                    placeholder="guardian.name@email.com"
                    required
                  />
                )}
              </Field>
              <Field
                name="guardian_phone"
                validate={[
                  required("Please enter a phone number for Guardian."),
                  pattern(
                    /^\+\d+$/,
                    "Enter a phone number along with the country code"
                  ),
                  minLength(8, "Phone number must be at least 8 digits long")
                ]}
              >
                {(field, props) => (
                  <TextInput
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    type="text"
                    label="Guardian's Phone number"
                    placeholder="+919998887776"
                    required
                  />
                )}
              </Field>
              <Field
                name="relation"
                validate={required("Please select your guardian's relation.")}
              >
                {(field, props) => (
                  <Select
                    {...props}
                    padding
                    value={field.value}
                    error={field.error}
                    options={relationChoices}
                    type="text"
                    label="Guardian's relation"
                    placeholder="Parent / Legal Guardian ?"
                    required
                  />
                )}
              </Field>
            </Section>
          </Show>
          <Show when={error()}>
            <Error text={error()} />
          </Show>
          <Button type="submit" class="w-full sm:w-auto">
            Submit
          </Button>
        </Form>
      </Show>
    </div>
  );
};

export default RegistrationForm;
