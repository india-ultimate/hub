import { For } from "solid-js";

import {
  Bar,
  Loading,
  PageHeaderSkeleton,
  TableRowsSkeleton
} from "./primitives";

const TabsSkeleton = () => (
  <div class="mb-6 flex h-[52px] items-center space-x-2 px-1">
    <Bar class="h-11 w-20 !rounded-full" />
    <Bar class="h-11 w-20 !rounded-full" />
    <Bar class="h-11 w-20 !rounded-full" />
  </div>
);

const DetailsSkeleton = () => (
  <>
    <div class="mb-6 h-[110px] md:h-[84px]">
      <Bar class="h-10 w-64 max-w-full" />
      <div class="mt-4 flex flex-wrap gap-2">
        <Bar class="h-7 w-24 !rounded-full" />
        <Bar class="h-7 w-32 !rounded-full" />
        <Bar class="h-7 w-24 !rounded-full" />
      </div>
    </div>
    <div class="mb-10 grid grid-cols-2 gap-3 md:grid-cols-4">
      <For each={[0, 1, 2, 3]}>
        {() => <Bar class="h-[106px] !rounded-2xl md:h-[132px]" />}
      </For>
    </div>
    <div class="mb-6 flex h-8 items-center md:h-9">
      <Bar class="h-7 w-56" />
    </div>
  </>
);

export const TournamentPageSkeleton = props => (
  <Loading label="Loading tournament">
    <PageHeaderSkeleton breadcrumbs title={props.details ? false : undefined} />
    {props.details && <DetailsSkeleton />}
    {props.tabs && <TabsSkeleton />}
    {props.tabs && <TableRowsSkeleton rows={6} cols={3} />}
  </Loading>
);

export const TeamPageSkeleton = () => (
  <Loading label="Loading page">
    <PageHeaderSkeleton breadcrumbs title={false} />
    <Bar class="mb-6 h-[118px] w-full !rounded-2xl md:h-[138px]" />
    <TabsSkeleton />
    <Bar class="h-[392px] w-full !rounded-2xl" />
  </Loading>
);

export { TabsSkeleton };
