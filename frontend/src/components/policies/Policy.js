import { useParams } from "@solidjs/router";
import { documentText } from "solid-heroicons/solid";
import { Show } from "solid-js";

import Breadcrumbs from "../Breadcrumbs";
import StyledMarkdown from "../StyledMarkdown";
import Button from "../ui/Button";
import Card from "../ui/Card";
import NotFound from "../ui/NotFound";
import PageTitle from "../ui/PageTitle";
import { findPolicy } from "./data";

const link =
  "font-medium text-field-indigo-500 underline underline-offset-2 hover:text-field-indigo-700";

const Policy = () => {
  const params = useParams();
  const policy = () => findPolicy(params.slug);

  return (
    <div class="mx-auto max-w-3xl pb-8">
      <Breadcrumbs
        icon={documentText}
        pageList={[
          { url: "/policy", name: "Policies" },
          { name: policy()?.title ?? "Not found" }
        ]}
      />
      <Show
        when={policy()}
        fallback={
          <NotFound
            title="We couldn't find that policy"
            action={<Button href="/policy">See all policies</Button>}
          />
        }
      >
        <PageTitle title={policy().title} />
        <p class="mt-1 text-base text-gray-600 dark:text-gray-400">
          Questions? Email{" "}
          <a href={`mailto:${policy().email}`} class={link}>
            {policy().email}
          </a>
          .
        </p>
        {/* No class map: the typography plugin's prose styles set a readable
            size, line height and measure for long text on a phone. */}
        <Card class="prose mt-4 max-w-none text-base leading-relaxed prose-headings:font-display prose-headings:font-extrabold prose-a:text-field-indigo-500 [&_h2:first-child]:mt-0 [&_p:first-child]:mt-0">
          <StyledMarkdown markdown={policy().text} classMap={{}} wrapTables />
        </Card>
      </Show>
    </div>
  );
};

export default Policy;
