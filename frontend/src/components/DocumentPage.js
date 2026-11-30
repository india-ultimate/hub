import { inboxStack } from "solid-heroicons/solid";
import { Show } from "solid-js";

import Breadcrumbs from "./Breadcrumbs";
import PageTitle from "./ui/PageTitle";

const DocumentPage = props => (
  <div class="mx-auto max-w-2xl pb-8">
    <Breadcrumbs
      icon={inboxStack}
      pageList={[
        { url: "/dashboard", name: "Dashboard" },
        { name: props.crumb }
      ]}
    />
    <Show
      when={props.player}
      fallback={<p class="mt-2 text-base text-gray-700">{props.missing}</p>}
    >
      <PageTitle title={props.title} />
      {props.children}
    </Show>
  </div>
);

export default DocumentPage;
