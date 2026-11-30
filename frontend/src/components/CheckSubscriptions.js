import { createForm, required } from "@modular-forms/solid";
import { createSignal, For, Show } from "solid-js";

import { apiError } from "../apiError";
import { table } from "../ui";
import { withinUploadLimits } from "../uploads";
import { errorText, getCookie } from "../utils";
import Info from "./alerts/Info";
import FileInput from "./FileInput";
import Button from "./ui/Button";
import Card from "./ui/Card";
import EmptyState from "./ui/EmptyState";
import PageTitle from "./ui/PageTitle";

const SubscriptionStatusTable = props => {
  if (!props.data || props.data.length === 0) {
    return <EmptyState title="No data found in the CSV" />;
  }

  const columns = Object.keys(props.data[0]);

  return (
    <div class={table.wrap}>
      <table class={table.table}>
        <thead class="bg-gray-50 text-xs font-semibold uppercase tracking-wider text-gray-600">
          <tr>
            <For each={columns}>
              {column => (
                <th scope="col" class="px-4 py-3">
                  {column}
                </th>
              )}
            </For>
          </tr>
        </thead>
        <tbody class={table.body}>
          <For each={props.data}>
            {row => (
              <tr
                class={
                  row.subscription_status
                    ? "bg-field-green-50 text-field-green-700"
                    : "bg-red-50 text-red-700"
                }
              >
                <For each={columns}>
                  {column => {
                    const value = row[column];
                    return (
                      <td class="px-4 py-3">
                        {typeof value === "boolean"
                          ? value
                            ? "Y"
                            : "N"
                          : value}
                      </td>
                    );
                  }}
                </For>
              </tr>
            )}
          </For>
        </tbody>
      </table>
    </div>
  );
};

const CheckSubscriptions = () => {
  const [status, setStatus] = createSignal("");
  const initialValues = {};
  const [_csvForm, { Form, Field }] = createForm({
    initialValues,
    validateOn: "touched",
    revalidateOn: "touched"
  });

  const handleSubmit = async values => {
    const { info_csv } = values;
    const formData = new FormData();
    formData.append("info_csv", info_csv);
    try {
      const response = await fetch("/api/check-subscriptions", {
        method: "POST",
        headers: {
          "X-CSRFToken": getCookie("csrftoken")
        },
        body: formData
      });
      if (response.ok) {
        const data = await response.json();
        setStatus(<SubscriptionStatusTable data={data} />);
      } else {
        setStatus((await apiError(response)).message);
      }
    } catch (error) {
      setStatus(errorText(error));
    }
  };

  return (
    <div class="mx-auto max-w-6xl pb-8">
      <PageTitle
        quiet
        eyebrow="Staff"
        title="Check subscriptions"
        sub="See which people in a CSV have an active subscription."
      />
      <Card class="max-w-2xl">
        <Form class="space-y-5" onSubmit={values => handleSubmit(values)}>
          <Info text="Upload any CSV file which has 'Email' as one of the columns" />
          <Field
            name="info_csv"
            type="File"
            validate={[
              required("Please upload a CSV file."),
              withinUploadLimits
            ]}
          >
            {(field, props) => (
              <FileInput
                {...props}
                class="!px-0"
                accept=".csv"
                value={field.value}
                error={field.error}
                label="Upload CSV File"
                required
              />
            )}
          </Field>
          <Button type="submit">Submit</Button>
        </Form>
      </Card>
      <div class="mt-5">
        <Show when={typeof status() === "string"} fallback={status()}>
          <p role="status" class="text-sm text-gray-700">
            {status()}
          </p>
        </Show>
      </div>
    </div>
  );
};

export default CheckSubscriptions;
