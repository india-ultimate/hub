import { Show } from "solid-js";

import { addend, oppPart, shown } from "./formulaColumns.mjs";

// A ranking table's three formula columns: Avg Opponent Rating, Avg Score
// Differential, Power Rating, each with its chart colour. Below sm the two parts
// fold under the Power Rating, so a phone shows the whole sum without a
// sideways scroll. head: the header cells; otherwise a row's opp, diff, rating,
// each undefined until the pool has a result, and optionally the unrounded
// rating with how many decimals to show it to (see ratingDecimals).
const FormulaColumns = props => {
  const opp = () => oppPart(props.opp, props.diff, props.rating);
  return (
    <Show
      when={props.head}
      fallback={
        <>
          <td class="hidden px-2 py-3 text-right tabular-nums text-gray-700 sm:table-cell sm:px-3">
            {shown(opp())}
          </td>
          <td class="hidden px-2 py-3 text-right tabular-nums text-gray-700 sm:table-cell sm:px-3">
            {shown(props.diff)}
          </td>
          <td class="px-2 py-3 text-right tabular-nums sm:px-3">
            <span class="font-bold text-gray-900">
              {props.digits > 2 && props.exact !== undefined
                ? shown(props.exact, props.digits)
                : shown(props.rating)}
            </span>
            {/* The operator stays "+"; a negative part carries its own sign.
              Named for screen readers, since only colour tells them apart. */}
            <Show when={props.rating !== undefined}>
              <span class="block whitespace-nowrap text-xs sm:hidden">
                <span class="sr-only">: Avg Opponent Rating </span>
                <span class="text-field-peacock-700">{shown(opp())}</span>
                {" + "}
                <span class="sr-only">Avg Score Differential </span>
                <span class="text-field-saffron-700">{addend(props.diff)}</span>
              </span>
            </Show>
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
        {/* Words as well as swatches, so the fold below never rests on colour. */}
        <span
          class="mt-1 flex items-center justify-end gap-1 whitespace-nowrap font-normal normal-case tracking-normal sm:hidden"
          aria-hidden="true"
        >
          <span class="h-2 w-3 rounded-sm bg-field-peacock-500" />
          Opp +
          <span class="h-2 w-3 rounded-sm bg-field-saffron-500" />
          Diff
        </span>
      </th>
    </Show>
  );
};

export default FormulaColumns;
