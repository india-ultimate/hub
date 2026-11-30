import clsx from "clsx";
import { Show } from "solid-js";

import { chip, divisionChip } from "../../ui";

const TYPE_TONE = {
  Mixed: divisionChip.MXD,
  Opens: divisionChip.OPN,
  Womens: divisionChip.WMN
};

const SeriesChips = props => (
  <div class="flex flex-wrap gap-1.5">
    <Show when={props.series?.category}>
      <span class={clsx(chip, "bg-gray-100 text-gray-700")}>
        {props.series.category}
      </span>
    </Show>
    <Show when={TYPE_TONE[props.series?.type]}>
      <span class={clsx(chip, TYPE_TONE[props.series.type])}>
        {props.series.type}
      </span>
    </Show>
  </div>
);

export default SeriesChips;
