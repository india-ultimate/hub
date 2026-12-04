import { useParams } from "@solidjs/router";
import { createQuery } from "@tanstack/solid-query";
import { trophy } from "solid-heroicons/solid";
import { Show } from "solid-js";

import { fetchTournamentBySlug } from "../queries";
import { Bar, Loading, PageHeaderSkeleton } from "../skeletons/primitives";
import { rulesClassMap } from "../ui";
import { getTournamentBreadcrumbName } from "../utils";
import Error from "./alerts/Error";
import Breadcrumbs from "./Breadcrumbs";
import PartnerRow from "./partners/PartnerRow";
import StyledMarkdown from "./StyledMarkdown";
import Card from "./ui/Card";
import FetchNotFound from "./ui/FetchNotFound";
import PageTitle from "./ui/PageTitle";

const TournamentRules = () => {
  const params = useParams();

  const tournamentQuery = createQuery(
    () => ["tournaments", params.slug],
    () => fetchTournamentBySlug(params.slug)
  );

  return (
    <Show
      when={!tournamentQuery.isLoading}
      fallback={
        <Loading label="Loading tournament">
          <PageHeaderSkeleton breadcrumbs title={false} />
          <Bar class="mt-6 h-7 w-1/2" />
          <Bar class="mt-4 h-4 w-full" />
          <Bar class="mt-3 h-4 w-full" />
          <Bar class="mt-3 h-4 w-5/6" />
          <Bar class="mt-6 h-7 w-1/3" />
          <Bar class="mt-4 h-4 w-full" />
          <Bar class="mt-3 h-4 w-4/5" />
        </Loading>
      }
    >
      <Show
        when={
          !tournamentQuery.data?.message &&
          !(tournamentQuery.isError && !tournamentQuery.data)
        }
        fallback={
          <FetchNotFound
            message={tournamentQuery.data?.message}
            error={!tournamentQuery.data && tournamentQuery.error}
            onRetry={() => tournamentQuery.refetch()}
          />
        }
      >
        <Breadcrumbs
          icon={trophy}
          pageList={[
            { url: "/tournaments", name: "All Tournaments" },
            {
              url: `/tournament/${params.slug}`,
              name: getTournamentBreadcrumbName(
                tournamentQuery.data?.event?.slug || "",
                tournamentQuery.data?.event?.title
              )
            }
          ]}
        />
        <PageTitle
          eyebrow={tournamentQuery.data?.event?.title}
          title="Rules & format"
        />
        <PartnerRow tournament={tournamentQuery.data} />
        <Show when={tournamentQuery.isError}>
          <Error text="The tournament could not be loaded. Please try again." />
        </Show>
        <Show
          when={tournamentQuery.data?.rules}
          fallback={
            <Show when={tournamentQuery.isSuccess}>
              <p class="text-gray-600">
                No rules posted for this tournament yet.
              </p>
            </Show>
          }
        >
          <Card>
            <StyledMarkdown
              markdown={tournamentQuery.data.rules}
              classMap={rulesClassMap}
            />
          </Card>
        </Show>
      </Show>
    </Show>
  );
};

export default TournamentRules;
