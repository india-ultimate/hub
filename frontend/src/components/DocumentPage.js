import { inboxStack } from "solid-heroicons/solid";
import { Show } from "solid-js";

import Breadcrumbs from "./Breadcrumbs";
import Button from "./ui/Button";
import NotFound from "./ui/NotFound";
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
      fallback={
        <NotFound
          title={props.missing}
          action={<Button href="/dashboard">Go to dashboard</Button>}
        />
      }
    >
      <PageTitle title={props.title} />
      {props.children}
    </Show>
  </div>
);

export default DocumentPage;
