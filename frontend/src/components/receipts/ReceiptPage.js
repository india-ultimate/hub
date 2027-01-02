import { A, useParams } from "@solidjs/router";
import { createSignal, Show } from "solid-js";

import { Bar, Loading } from "../../skeletons/primitives";
import Button from "../ui/Button";
import Card from "../ui/Card";

const ReceiptPage = () => {
  const params = useParams();
  const [height, setHeight] = createSignal(1200);
  const [loaded, setLoaded] = createSignal(false);
  const fit = event => {
    setLoaded(true);
    const doc = event.currentTarget.contentDocument;
    // body, not documentElement: the latter is clamped to the iframe's
    // current height, so it only ever grows and leaves grey space below.
    if (doc?.body) setHeight(doc.body.scrollHeight + 8);
  };
  return (
    <div class="mx-auto max-w-4xl">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <A
          href="/dashboard"
          class="inline-flex min-h-[44px] items-center rounded-lg text-sm font-semibold text-field-indigo-500 underline hover:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
        >
          ← Back to dashboard
        </A>
        <Button as="a" variant="ghost" href={`/api/receipts/${params.id}/pdf`}>
          Download PDF
        </Button>
      </div>
      <Card class="relative overflow-hidden !p-2">
        <Show when={!loaded()}>
          <Loading label="Loading receipt" class="absolute inset-x-2 top-2">
            <Bar class="h-[600px] max-h-screen w-full !rounded-xl" />
          </Loading>
        </Show>
        <iframe
          title="Receipt"
          src={`/api/receipts/${params.id}/page`}
          onLoad={fit}
          onError={() => setLoaded(true)}
          class="w-full border-0"
          style={{ height: `${height()}px` }}
        />
      </Card>
    </div>
  );
};

export default ReceiptPage;
