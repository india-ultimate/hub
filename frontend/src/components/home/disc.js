import { onCleanup, onMount } from "solid-js";

const L = "0 0 1 1",
  FLY = ".3 .55 .45 1",
  EO = ".2 .7 .4 1",
  EI = ".6 0 .85 .45",
  IO = ".45 0 .55 1";

let uid = 0;
const nextId = p => `${p}${uid++}`;

const mk = D => ({
  at: (type, values, kt, ks) =>
    `<animateTransform attributeName="transform" type="${type}" values="${values}" keyTimes="${kt}" calcMode="spline" keySplines="${ks}" dur="${D}" repeatCount="indefinite"/>`,
  op: (values, kt, mode = "discrete") =>
    `<animate attributeName="opacity" values="${values}" keyTimes="${kt}" calcMode="${mode}" dur="${D}" repeatCount="indefinite"/>`,
  motion: (path, t0, t1) =>
    `<animateMotion path="${path}" keyPoints="0;0;1;1" keyTimes="0;${t0};${t1};1" calcMode="spline" keySplines="${L};${FLY};${L}" dur="${D}" repeatCount="indefinite"/>`,
  burst: (x, y, t, r) =>
    `<circle cx="${x}" cy="${y}" r="0" fill="none" stroke="#FFC20E" stroke-width="3"><animate attributeName="r" values="0;0;${r};${r}" keyTimes="0;${t};${t + 0.15};1" dur="${D}" repeatCount="indefinite"/><animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;${t};${t + 0.01};${t + 0.15};1" dur="${D}" repeatCount="indefinite"/></circle>`
});

const DISC = w => {
  const id = nextId("disc");
  return `<g transform="translate(${-w / 2},${-w * 0.2}) scale(${w / 60})">
  <defs><clipPath id="${id}"><ellipse cx="30" cy="11" rx="27" ry="8.5"/></clipPath></defs>
  <ellipse cx="30" cy="13.5" rx="28" ry="9" fill="#A45A06"/><ellipse cx="30" cy="11" rx="28" ry="9" fill="#F7941D"/>
  <g clip-path="url(#${id})"><g class="marks" fill="#FFC20E"><rect x="6" y="5" width="4" height="12" rx="2" transform="skewX(-20)"/><rect x="26" y="5" width="4" height="12" rx="2" transform="skewX(-20)"/><rect x="46" y="5" width="4" height="12" rx="2" transform="skewX(-20)"/></g></g>
  <ellipse cx="30" cy="11" rx="17" ry="5.2" fill="none" stroke="#FFC20E" stroke-width="1.6"/></g>`;
};

const TEAM = { off: ["#21388E", "#172966"], def: ["#0A8A4E", "#076238"] };
const ARM = {
  down: "M-6 -18 L-10 -10 M6 -18 L10 -10",
  up: "M-6 -19 L-9 -29 M6 -19 L9 -29",
  mark: "M-6 -18 L-15 -15 M6 -18 L15 -15",
  block: "M-6 -19 L-12 -28 M6 -19 L2 -31",
  fhWind: "M6 -18 L10 -10 M-6 -18 L-16 -11",
  fhRel: "M6 -18 L10 -10 M-6 -18 L-3 -27"
};
const P = (team, arms) => {
  const [j, h] = TEAM[team];
  return `<ellipse cx="0" cy="1" rx="7" ry="2.2" fill="#111827" opacity=".12"/>
  <path d="M-2.5 -9 L-3.5 0 M2.5 -9 L3.5 0" stroke="#111827" stroke-width="2.8" stroke-linecap="round"/>
  <rect x="-6" y="-21" width="12" height="13" rx="4" fill="${j}"/>${arms
    .map(
      ([pose, vis]) =>
        `<g>${vis || ""}<path d="${ARM[pose]}" stroke="${j}" stroke-width="2.8" stroke-linecap="round" fill="none"/></g>`
    )
    .join("")}<circle cy="-26" r="4.8" fill="${h}"/>`;
};
const swap = (a, b, t, op) => [
  [a, op("1;0", `0;${t}`)],
  [b, op("0;1", `0;${t}`)]
];

const FH = {
  wind: "fhWind",
  rel: "fhRel",
  hold: [219.9, 106.3],
  step: "230 117",
  tilt: -24,
  path: "M219.9 106.3 C 70 50, 85 210, 258 174.1"
};

const forehand = () => {
  const T = FH;
  const { at, op, motion, burst } = mk("4.8s");
  const R = 0.16,
    C = 0.6;
  const gd = nextId("gd");
  const fade = op("0;1;1;0;0", "0;.04;.9;.97;1", "linear");
  return `<svg class="scene block h-auto w-full" viewBox="0 0 480 300" role="img" aria-label="A forehand curves out past the sideline and back in to a receiver in the endzone">
  <defs><linearGradient id="${gd}" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#E7F5EE"/><stop offset="1" stop-color="#E7F5EE" stop-opacity="0"/></linearGradient></defs>
  <polygon points="0,300 480,300 330,80 150,80" fill="url(#${gd})"/>
  <path d="M150 80 L0 300 M330 80 L480 300" stroke="#0A8A4E" stroke-opacity=".18" stroke-width="2"/>
  <polygon points="44,238 436,238 480,300 0,300" fill="#0A8A4E" opacity=".1">${op(".1;.1;.22;.15;.1;.1", `0;${C};${C + 0.05};${C + 0.2};.9;1`, "linear")}</polygon>
  <path d="M44 238 H436" stroke="#0A8A4E" stroke-width="3" stroke-opacity=".6"/>
  <path transform="translate(44 238) scale(1.4)" d="M-5 0 L0 -12 L5 0 Z" fill="#F7941D"/><path transform="translate(436 238) scale(1.4)" d="M-5 0 L0 -12 L5 0 Z" fill="#F7941D"/>
  <g>${fade}
    <path d="${T.path}" fill="none" stroke="#F7941D" stroke-width="2" stroke-linecap="round" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1" opacity="0">
      <animate attributeName="stroke-dashoffset" values="1;1;0;0" keyTimes="0;${R};${C};1" calcMode="spline" keySplines="${L};${FLY};${L}" dur="4.8s" repeatCount="indefinite"/>
      ${op("0;0;.4;.4;0;0", `0;${R};${R + 0.01};${C + 0.06};${C + 0.18};1`, "linear")}</path>
    <g>${at("translate", `234 116;${T.step};234 116;234 116`, `0;${R - 0.02};${R + 0.08};1`, `${EO};${EO};${L}`)}<g transform="scale(.88)">${P("off", swap(T.wind, T.rel, R, op))}</g></g>
    <g transform="translate(${T.hold})">${op("1;0", `0;${R}`)}${DISC(10)}</g>
    <g transform="translate(252 122) scale(.9)">${P("def", swap("mark", "block", R - 0.02, op))}</g>
    <g>${at("translate", "338 214;338 214;306 280;306 280", `0;.16;${C};1`, `${L};${EO};${L}`)}
      <g>${at("translate", "0 0;0 0;0 -12;0 0;0 0", `0;${C - 0.06};${C + 0.02};${C + 0.1};1`, `${L};${EO};${EI};${L}`)}
        <g>${at("scale", "1.9;1.9;2.75;2.75", `0;.16;${C};1`, `${L};${EO};${L}`)}${P("def", swap("down", "block", C - 0.1, op))}</g></g></g>
    <g>${at("translate", "300 206;300 206;258 290;258 290", `0;.14;${C - 0.02};1`, `${L};${EO};${L}`)}
      <g>${at("translate", "0 0;0 0;0 -26;0 0;0 0", `0;${C - 0.09};${C};${C + 0.09};1`, `${L};${EO};${EI};${L}`)}
        <g>${at("scale", "1.9;1.9;2.9;2.9", `0;.14;${C - 0.02};1`, `${L};${EO};${L}`)}${P("off", swap("down", "up", C - 0.15, op))}<g transform="translate(0 -31)">${op("0;1", `0;${C}`)}${DISC(19)}</g></g></g></g>
    <g opacity="0">${op("0;1;0", `0;${R};${C}`)}<g>${motion(T.path, R, C)}<g>${at("scale", "1;1;5.5;5.5", `0;${R};${C};1`, `${L};${FLY};${L}`)}<g>${at("rotate", `${T.tilt};${T.tilt};${T.tilt * 0.4};0;0`, `0;${R};${(R + C) / 2};${C};1`, `${L};${L};${EO};${L}`)}${DISC(10)}</g></g></g></g>
    ${burst(258, 174.1, C, 48)}
  </g></svg>`;
};

const hk = D => ({
  at: (type, values, kt, ks) =>
    `<animateTransform attributeName="transform" type="${type}" values="${values}" keyTimes="${kt}" calcMode="spline" keySplines="${ks}" dur="${D}" repeatCount="indefinite"/>`,
  op: (values, kt, mode = "discrete") =>
    `<animate attributeName="opacity" values="${values}" keyTimes="${kt}" calcMode="${mode}" dur="${D}" repeatCount="indefinite"/>`,
  morph: (open, shut, t) =>
    `<animate attributeName="d" values="${open};${open};${shut};${shut}" keyTimes="0;${t};${t + 0.05};1" calcMode="spline" keySplines="${L};.5 0 .2 1;${L}" dur="${D}" repeatCount="indefinite"/>`,
  ring: (x, y, t, r) =>
    `<circle cx="${x}" cy="${y}" r="0" fill="none" stroke="#FFC20E" stroke-width="2.5"><animate attributeName="r" values="0;0;${r};${r}" keyTimes="0;${t};${t + 0.14};1" dur="${D}" repeatCount="indefinite"/><animate attributeName="opacity" values="0;0;1;0;0" keyTimes="0;${t};${t + 0.01};${t + 0.14};1" dur="${D}" repeatCount="indefinite"/></circle>`,
  D
});
const FING = (x, i) => {
  const len = [12, 14, 13.5, 11.5][i],
    tip = -9 - len,
    sp = (x / 6.6) * 2.2;
  return [
    `M${x} -9 Q${x + sp * 0.5} ${-9 - len * 0.55} ${x + sp} ${tip}`,
    `M${x} -9 Q${x * 0.9} ${-9 - len * 1.45} ${x * 0.55} ${-9 - len * 0.78}`
  ];
};
const XS = [-6.6, -2.2, 2.2, 6.6],
  TOPEN = "M-7 -3 Q-12 -7 -13.5 -13",
  TSHUT = "M-7 -3 Q-9.5 -8 -8 -13";

const armBack = (
  K,
  sleeve,
  hand,
  t,
  holding
) => `<path d="M0 6 V96" stroke="${sleeve}" stroke-width="20" stroke-linecap="round"/><g transform="scale(1.6)">
  <rect x="-8" y="-1" width="16" height="7" rx="3.5" fill="${sleeve}"/>
  <path d="${TOPEN}" stroke="${hand}" stroke-width="4.4" stroke-linecap="round" fill="none">${holding ? K.morph(TOPEN, TSHUT, t) : ""}</path>
  <rect x="-8.6" y="-11" width="17.2" height="13" rx="5.5" fill="${hand}"/>
  ${holding ? `<g transform="translate(0 -17)">${K.op("0;1", `0;${t}`)}${DISC(46)}</g>` : ""}</g>`;
const armFront = (K, hand, t, holding) =>
  `<g transform="scale(1.6)">${XS.map((x, i) => {
    const [o, s] = FING(x, i);
    return `<path d="${o}" stroke="${hand}" stroke-width="4.2" stroke-linecap="round" fill="none">${holding ? K.morph(o, s, t) : ""}</path>`;
  }).join("")}</g>`;
const flyer = (
  K,
  C,
  from
) => `<g opacity="0">${K.op("0;0;1;1;0;0", `0;.04;.1;${C};${C};1`, "linear")}
  <g><animateMotion path="${from} 128.4 108.9" keyPoints="0;0;1;1" keyTimes="0;.04;${C};1" calcMode="spline" keySplines="${L};${FLY};${L}" dur="${K.D}" repeatCount="indefinite"/>
    <g>${K.at("scale", "1.6;1.6;5.25;5.25", `0;.04;${C};1`, `${L};${FLY};${L}`)}${DISC(14)}</g></g></g>`;

const hands = ({ green, vb, D }) => {
  const K = hk(D),
    C = 0.5;
  const ind = "<g transform='translate(126 136) rotate(5)'>";
  const rise = K.at(
    "translate",
    "0 110;0 110;0 0;0 10;0 10",
    "0;.2;.5;.62;1",
    `${L};${EO};${IO};${L}`
  );
  const fade = K.op("0;1;1;0;0", "0;.05;.82;.9;1", "linear");
  const from = green
    ? "M280 20 C 240 -4, 150 30,"
    : "M230 40 C 210 20, 150 40,";
  const greenArm = green
    ? `<g>${K.at("translate", "0 110;0 110;0 0;0 30;0 30", "0;.24;.52;.7;1", `${L};${EO};${IO};${L}`)}<g transform="translate(190 146) rotate(-7)">${armBack(K, "#0A8A4E", "#076238", 0, false)}${armFront(K, "#076238", 0, false)}</g></g>`
    : "";
  const body = `${greenArm}<g>${rise}${ind}${armBack(K, "#21388E", "#172966", C, true)}</g></g>${flyer(K, C, from)}<g>${rise}${ind}${armFront(K, "#172966", C, true)}</g></g>`;
  return `<svg class="scene block h-auto w-full" viewBox="${vb}" role="img" aria-label="A hand reaches up and catches the disc"><g>${fade}${body}${K.ring(128.4, 108.9, C, green ? 56 : 40)}</g></svg>`;
};

const reducedMotion = () =>
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const Scene = props => {
  let box;
  onMount(() => {
    const svg = box.querySelector("svg");
    const rest = () => {
      svg.pauseAnimations();
      svg.setCurrentTime(props.rest);
      svg.classList.add("rest");
    };
    if (reducedMotion()) return rest();
    const timer = setTimeout(rest, props.plays * props.dur * 1000);
    onCleanup(() => clearTimeout(timer));
  });
  // eslint-disable-next-line solid/no-innerhtml
  return <div ref={box} innerHTML={props.svg} />;
};

export const ForehandScene = props => (
  <Scene svg={forehand()} plays={props.plays ?? 3} dur={4.8} rest={3.9} />
);

export const HandsScene = props => {
  const dur = props.dur ?? 3.2;
  return (
    <Scene
      svg={hands({
        green: props.green ?? true,
        vb: props.viewBox ?? "76 62 152 118",
        D: `${dur}s`
      })}
      plays={props.plays ?? 3}
      dur={dur}
      rest={dur * 0.72}
    />
  );
};

export const Disc = props => (
  <svg
    class={props.class}
    width={props.size}
    height={props.size * 0.43}
    viewBox="-30 -12 60 26"
    aria-hidden="true"
    // eslint-disable-next-line solid/no-innerhtml
    innerHTML={DISC(60)}
  />
);

export const MiniDisc = () => (
  <svg
    width="26"
    height="12"
    viewBox="-8 -8 30 14"
    aria-hidden="true"
    // eslint-disable-next-line solid/no-innerhtml
    innerHTML={`<g class="mini">${DISC(12)}</g>`}
  />
);

export const RestDisc = props => (
  <svg
    class="block h-auto w-full"
    viewBox={props.viewBox ?? "0 0 200 110"}
    aria-hidden="true"
    // eslint-disable-next-line solid/no-innerhtml
    innerHTML={`<path d="M30 80 H170" stroke="#E5E7EB" stroke-width="2"/><g class="rDisc"><g class="rTilt">${DISC(34)}</g></g>`}
  />
);

export const DroppedDisc = () => (
  <svg
    class="block h-auto w-full"
    viewBox="52 30 96 58"
    aria-hidden="true"
    // eslint-disable-next-line solid/no-innerhtml
    innerHTML={`<path d="M30 80 H170" stroke="#E5E7EB" stroke-width="2"/><g class="eSkid"><g class="eTilt">${DISC(34)}</g></g>`}
  />
);
