import { createForm, required } from "@modular-forms/solid";
import { createSignal } from "solid-js";

import { apiError } from "../apiError";
import { withinUploadLimits } from "../uploads";
import { errorText, getCookie } from "../utils";
import FileInput from "./FileInput";
import TransactionList from "./TransactionList";
import Button from "./ui/Button";
import Card from "./ui/Card";
import PageTitle from "./ui/PageTitle";
import ValidateTransaction from "./ValidateTransaction";

const TransactionStats = props => {
  return (
    <ul class="space-y-1 text-sm text-gray-700">
      <li>
        Total transactions in bank statement:{" "}
        <strong>{props.data.total}</strong>
      </li>
      <li>
        Un-validated transactions found in the database:{" "}
        <strong>{props.data.invalid_found}</strong>
      </li>
      <li>
        Transactions validated: <strong>{props.data.validated}</strong>
      </li>
    </ul>
  );
};

const ValidateTransactions = () => {
  const [invalid, setInvalid] = createSignal(true);
  const [status, setStatus] = createSignal("");
  const [ts, setTs] = createSignal(new Date());

  const [transaction, setTransaction] = createSignal();
  let dialog;

  const initialValues = {};
  const [_bankStatementForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const handleSubmit = async values => {
    const { bank_statement } = values;

    const formData = new FormData();
    formData.append("bank_statement", bank_statement);
    setStatus("");
    try {
      const response = await fetch("/api/transactions/bulk-validate", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: formData
      });
      setTs(new Date());
      if (response.ok) {
        const data = await response.json();
        setStatus(<TransactionStats data={data} />);
      } else {
        setStatus((await apiError(response)).message);
      }
    } catch (error) {
      setStatus(errorText(error));
    }
  };

  return (
    <div class="mx-auto max-w-6xl space-y-5 pb-8">
      <PageTitle
        quiet
        eyebrow="Staff"
        title="Validate transactions"
        sub="Match a bank statement against payments waiting for validation."
      />
      <Card class="max-w-2xl">
        <Form class="space-y-5" onSubmit={values => handleSubmit(values)}>
          <Field
            name="bank_statement"
            type="File"
            validate={[
              required("Please upload a bank statement."),
              withinUploadLimits
            ]}
          >
            {(field, props) => (
              <FileInput
                {...props}
                class="!px-0"
                accept={"application/csv"}
                value={field.value}
                error={field.error}
                label="Upload Bank Statement (CSV)"
                required
              />
            )}
          </Field>
          <Button type="submit">Submit</Button>
          <div role="status" class="text-sm text-gray-700">
            {status()}
          </div>
        </Form>
      </Card>
      <label class="relative inline-flex min-h-[44px] cursor-pointer items-center">
        <input
          type="checkbox"
          value=""
          class="peer sr-only"
          checked={invalid()}
          onChange={() => setInvalid(!invalid())}
        />
        <div class="peer h-6 w-11 shrink-0 rounded-full bg-gray-200 after:absolute after:left-[2px] after:top-1/2 after:h-5 after:w-5 after:-translate-y-1/2 after:rounded-full after:border after:border-gray-300 after:bg-white after:transition-all after:content-[''] peer-checked:bg-field-indigo-500 peer-checked:after:translate-x-full peer-checked:after:border-white peer-focus-visible:ring-2 peer-focus-visible:ring-field-indigo-500 peer-focus-visible:ring-offset-2" />
        <span class="ml-3 text-sm font-medium text-gray-900">
          Show only transactions yet to be validated
        </span>
      </label>
      <TransactionList
        admin={true}
        onlyInvalid={invalid()}
        ts={ts()}
        onValidate={t => {
          setTransaction(t);
          dialog.showModal();
        }}
      />
      <ValidateTransaction
        ref={el => (dialog = el)}
        transaction={transaction()}
        setTs={setTs}
      />
    </div>
  );
};
export default ValidateTransactions;
