import { Show } from "solid-js";

import { DISC } from "../home/disc";

const SVG = "http://www.w3.org/2000/svg";
const DISC_W = 26;
const FLIGHT_MS = 450;

export const FIELD_TILE =
  "[background:linear-gradient(90deg,#076238_0_7px,#E7F5EE_7px_calc(100%-7px),#076238_calc(100%-7px))]";

const reduced = () =>
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export const TodayDisc = () => (
  <svg
    class="pointer-events-none absolute -inset-[3px] h-9 w-9"
    viewBox="0 0 36 36"
    aria-hidden="true"
  >
    <circle
      cx="18"
      cy="18"
      r="15.6"
      fill="none"
      stroke="#F7941D"
      stroke-width="2.6"
    />
    <circle
      cx="18"
      cy="18"
      r="11.4"
      fill="none"
      stroke="#FFC20E"
      stroke-width="1.4"
    />
  </svg>
);

const centre = el => {
  const r = el.getBoundingClientRect();
  return [r.left + r.width / 2, r.top + r.height / 2];
};

const fixed = node => {
  node.setAttribute("aria-hidden", "true");
  node.style.cssText =
    "position:fixed;left:0;top:0;z-index:80;pointer-events:none";
  document.body.appendChild(node);
  return node;
};

const catchRing = (x, y) => {
  const ring = fixed(document.createElement("div"));
  Object.assign(ring.style, {
    width: "30px",
    height: "30px",
    borderRadius: "50%",
    border: "2px solid #FFC20E"
  });
  ring
    .animate(
      [
        {
          transform: `translate(${x - 15}px,${y - 15}px) scale(1)`,
          opacity: 0.9
        },
        {
          transform: `translate(${x - 15}px,${y - 15}px) scale(1.9)`,
          opacity: 0
        }
      ],
      { duration: FLIGHT_MS, easing: "ease-out" }
    )
    .finished.then(
      () => ring.remove(),
      () => ring.remove()
    );
};

export const ThrowToToday = (fromEl, toEl) => {
  if (!fromEl || !toEl || reduced() || !fromEl.animate) return;
  const [x0, y0] = centre(fromEl);
  const [x1, y1] = centre(toEl);
  const h = DISC_W * 0.43;
  const at = (x, y, rest) =>
    `translate(${x - DISC_W / 2}px,${y - h / 2}px) ${rest}`;
  const flyer = fixed(document.createElementNS(SVG, "svg"));
  flyer.setAttribute("viewBox", "-30 -12 60 26");
  flyer.setAttribute("width", DISC_W);
  flyer.setAttribute("height", h);
  flyer.innerHTML = DISC(52);
  const mx = (x0 + x1) / 2;
  const my = Math.min(y0, y1) - 90;
  const finish = () => {
    flyer.remove();
    catchRing(x1, y1);
  };
  flyer
    .animate(
      [
        { transform: at(x0, y0, "rotate(-12deg) scale(.8)") },
        {
          transform: at(mx, my, "rotate(8deg) scale(1.15)"),
          offset: 0.45
        },
        { transform: at(x1, y1, "rotate(0) scale(.9)") }
      ],
      { duration: FLIGHT_MS, easing: "cubic-bezier(.3,.55,.45,1)" }
    )
    .finished.then(finish, () => flyer.remove());
};

export const FieldBar = props => (
  <>
    <span
      aria-hidden="true"
      class="absolute inset-y-0 left-[9px] right-[9px] [background:repeating-linear-gradient(90deg,transparent_0_39px,rgba(255,255,255,.06)_39px_40px)]"
    />
    <Show when={props.startsHere}>
      <span
        aria-hidden="true"
        class={`absolute inset-y-0 left-0 w-[9px] ${props.cap}`}
      />
    </Show>
    <Show when={props.endsHere}>
      <span
        aria-hidden="true"
        class={`absolute inset-y-0 right-0 w-[9px] ${props.cap}`}
      />
    </Show>
  </>
);

const RING = 47.12;

export const CountdownRing = props => (
  <svg class="h-[22px] w-[22px]" viewBox="0 0 20 20" aria-hidden="true">
    <circle
      cx="10"
      cy="10"
      r="7.5"
      fill="none"
      class="stroke-gray-200"
      stroke-width="2.6"
    />
    <circle
      cx="10"
      cy="10"
      r="7.5"
      fill="none"
      stroke="currentColor"
      stroke-width="2.6"
      stroke-linecap="round"
      stroke-dasharray={RING}
      stroke-dashoffset={RING * (1 - Math.max(props.daysLeft, 0.4) / 10)}
      transform="rotate(-90 10 10)"
    />
  </svg>
);

const CONES = [34, 74, 146, 186];

export const ConesScene = () => (
  <svg
    class="block h-auto w-full"
    viewBox="4 60 212 38"
    aria-hidden="true"
    // eslint-disable-next-line solid/no-innerhtml
    innerHTML={`<path d="M8 92H212" stroke="#E5E7EB" stroke-width="2"/><path d="M60 92 L160 92" stroke="#FFC20E" stroke-width="2" stroke-dasharray="4 6"/>${CONES.map(x => `<g transform="translate(${x} 92)"><path d="M-9 0 L-3 -27 H3 L9 0Z" fill="#F7941D"/><path d="M-6.3 -11 H6.3 L5.4 -15 H-5.4Z" fill="#fff" fill-opacity=".85"/><rect x="-12" y="-2.5" width="24" height="4.5" rx="1.5" fill="#A45A06"/></g>`).join("")}<g transform="translate(110 86)">${DISC(34)}</g>`}
  />
);
