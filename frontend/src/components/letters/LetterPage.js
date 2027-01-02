import { A, useParams } from "@solidjs/router";
import { createSignal, Show } from "solid-js";

import { Bar, Loading } from "../../skeletons/primitives";
import Button from "../ui/Button";
import Card from "../ui/Card";

// A player's own letter at /letters/:id, or anyone's check of one at
// /verify/:token, which needs no sign-in.
const LetterPage = () => {
  const params = useParams();
  const [height, setHeight] = createSignal(1200);
  const [loaded, setLoaded] = createSignal(false);
  const [title, setTitle] = createSignal("Letter");
  const src = () =>
    params.token
      ? `/api/letters/verify/${params.token}`
      : `/api/letters/${params.id}/page`;
  const fit = event => {
    setLoaded(true);
    const doc = event.currentTarget.contentDocument;
    // body, not documentElement: see ReceiptPage.
    if (doc?.body) setHeight(doc.body.scrollHeight + 8);
    // The letter's own title says which kind it is, or that it's a check.
    if (doc?.title) setTitle(doc.title);
  };
  return (
    <div class="mx-auto max-w-4xl">
      <Show when={params.id}>
        <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
          <A
            href="/dashboard"
            class="inline-flex min-h-[44px] items-center rounded-lg text-sm font-semibold text-field-indigo-500 underline hover:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2"
          >
            ← Back to dashboard
          </A>
          <Button as="a" variant="ghost" href={`/api/letters/${params.id}/pdf`}>
            Download PDF
          </Button>
        </div>
      </Show>
      <Card class="relative overflow-hidden !p-2">
        <Show when={!loaded()}>
          <Loading label="Loading letter" class="absolute inset-x-2 top-2">
            <Bar class="h-[600px] max-h-screen w-full !rounded-xl" />
          </Loading>
        </Show>
        <iframe
          title={title()}
          src={src()}
          onLoad={fit}
          onError={() => setLoaded(true)}
          class="w-full border-0"
          style={{ height: `${height()}px` }}
        />
      </Card>
    </div>
  );
};

export default LetterPage;
