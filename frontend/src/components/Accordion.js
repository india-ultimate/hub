import { AccordionDownIcon } from "../icons";

// A native disclosure: the browser handles Space/Enter, aria-expanded and
// find-in-page. The chevron turns with CSS, so there is no script to re-run.
const Accordion = props => (
  <details
    class="group mb-3 rounded-2xl border border-gray-200 bg-white"
    open={props.open}
    name={props.group}
  >
    <summary
      id={`accordion-heading-${props.id}`}
      class="flex min-h-[44px] cursor-pointer list-none items-center justify-between gap-2 rounded-2xl px-4 py-4 text-left font-display text-lg font-bold text-gray-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-field-indigo-500 focus-visible:ring-offset-2 md:px-5 [&::-webkit-details-marker]:hidden"
    >
      <span class="min-w-0 [overflow-wrap:anywhere]">{props.title}</span>
      <span class="flex items-center gap-2">
        {props.badge}
        <AccordionDownIcon />
      </span>
    </summary>
    <div id={`accordion-body-${props.id}`} class="px-4 pb-5 pt-1 md:px-5">
      {props.children}
    </div>
  </details>
);

export default Accordion;
