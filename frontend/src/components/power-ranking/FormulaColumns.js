import { Show } from "solid-js";

import { signed } from "../../powerRating";

// A ranking table's three formula columns: Avg Opponent Rating, Avg Score
// Differential, Power Rating, each with its chart colour. Below sm the two parts
// fold under the Power Rating, so a phone shows the whole sum without a
// sideways scroll. head: the header cells; otherwise a row's opp, diff, rating.
const FormulaColumns = props => (
  <Show
    when={props.head}
    fallback={
      <>
        <td class="hidden px-2 py-3 text-right tabular-nums text-gray-700 sm:table-cell sm:px-3">
          {signed(props.opp)}
        </td>
        <td class="hidden px-2 py-3 text-right tabular-nums text-gray-700 sm:table-cell sm:px-3">
          {signed(props.diff)}
        </td>
        <td class="px-2 py-3 text-right tabular-nums sm:px-3">
          <span class="font-bold text-gray-900">{signed(props.rating)}</span>
          {/* The operator stays "+"; a negative part carries its own sign. */}
          <span class="block whitespace-nowrap text-xs sm:hidden">
            <span class="text-field-peacock-700">{signed(props.opp)}</span>
            {" + "}
            <span class="text-field-saffron-700">
              {props.diff < 0
                ? `(${signed(props.diff)})`
                : props.diff.toFixed(2)}
            </span>
          </span>
        </td>
      </>
    }
  >
    <th
      scope="col"
      class="hidden px-2 py-3 text-right font-semibold sm:table-cell sm:px-3"
    >
      <span class="mr-1.5 inline-block h-2 w-3 rounded-sm bg-field-peacock-500 align-middle" />
      Avg Opponent Rating
    </th>
    <th
      scope="col"
      class="hidden px-2 py-3 text-right font-semibold sm:table-cell sm:px-3"
    >
      <span class="mr-1.5 inline-block h-2 w-3 rounded-sm bg-field-saffron-500 align-middle" />
      Avg Score Differential
    </th>
    <th scope="col" class="px-2 py-3 text-right font-semibold sm:px-3">
      <span class="mr-1.5 inline-block h-2.5 w-2.5 rounded-full bg-field-indigo-500 align-middle" />
      Power Rating
      <span
        class="mt-1 flex items-center justify-end gap-1 font-normal sm:hidden"
        aria-hidden="true"
      >
        <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />+
        <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
      </span>
    </th>
  </Show>
);

export default FormulaColumns;
