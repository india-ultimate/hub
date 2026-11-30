import { createForm, required } from "@modular-forms/solid";
import { createSignal, Show } from "solid-js";

import { apiError } from "../apiError";
import { errorText, getCookie } from "../utils";
import Success from "./alerts/Success";
import Modal from "./Modal";
import TextInput from "./TextInput";
import Button from "./ui/Button";

const ValidateTransaction = props => {
  const [status, setStatus] = createSignal("");

  const initialValues = {};
  const [_validationForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  let dialog;

  const handleSubmit = async values => {
    const data = {
      ...values,
      transaction_id: props.transaction.transaction_id
    };
    try {
      const response = await fetch("/api/transactions/validate", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: JSON.stringify(data),
        credentials: "same-origin"
      });
      if (response.ok) {
        setStatus("Successfully validated transaction! 🎉");
        props.setTs(new Date());
        setTimeout(() => {
          dialog.close();
          setStatus("");
        }, 500);
      } else {
        setStatus((await apiError(response)).message);
      }
    } catch (error) {
      setStatus(errorText(error));
    }
  };

  return (
    <Modal
      ref={el => {
        dialog = el;
        props.ref?.(el);
      }}
      fullWidth
      flush
      title={
        <span class="font-semibold">
          Validate Transaction &mdash; {props.transaction?.transaction_id}
        </span>
      }
    >
      <Form class="space-y-4" onSubmit={values => handleSubmit(values)}>
        <Field
          name="validation_comment"
          validate={required("Enter a comment for validation.")}
        >
          {(field, props) => (
            <TextInput
              {...props}
              value={field.value}
              error={field.error}
              type="text"
              label="Type comment for validation"
              required
            />
          )}
        </Field>
        <div class="flex items-center gap-2">
          <Button type="submit">Accept</Button>
          <Button variant="ghost" onClick={() => dialog.close()}>
            Cancel
          </Button>
        </div>
        <div class="text-sm">
          <Show
            when={status().startsWith("Successfully")}
            fallback={<p role="alert">{status()}</p>}
          >
            <Success text={status()} />
          </Show>
        </div>
      </Form>
    </Modal>
  );
};
export default ValidateTransaction;
