export const tint = {
  peacock: "bg-field-peacock-50",
  green: "bg-field-green-50",
  saffron: "bg-field-saffron-50",
  marigold: "bg-field-marigold-50",
  indigo: "bg-field-indigo-50",
  gray: "bg-gray-50"
};

export const ink = {
  peacock: "text-field-peacock-700",
  green: "text-field-green-700",
  saffron: "text-field-saffron-700",
  marigold: "text-field-marigold-700",
  indigo: "text-field-indigo-700",
  gray: "text-gray-600"
};

export const plural = (n, one, many) => (n === 1 ? one : many);

const IST = { timeZone: "Asia/Kolkata" };

const asDate = d =>
  d instanceof Date ? d : new Date(d.length === 10 ? `${d}T00:00:00+05:30` : d);

const part = (date, opts) =>
  date.toLocaleDateString("en-US", { ...IST, ...opts });

export const shortDate = day => {
  const date = asDate(day);
  return `${part(date, { day: "numeric" })} ${part(date, { month: "short" })}`;
};

export const dayYear = day =>
  `${shortDate(day)} ${part(asDate(day), { year: "numeric" })}`;

export const monthYear = day => {
  const date = asDate(day);
  return `${part(date, { month: "short" })} ${part(date, { year: "numeric" })}`;
};

export const pastLiveWindow = iso => Date.now() - new Date(iso) > 2 * 3600e3;

export const istDay = iso =>
  new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

export const clock = iso =>
  new Date(iso)
    .toLocaleTimeString("en-IN", {
      timeZone: "Asia/Kolkata",
      hour: "numeric",
      minute: "2-digit",
      hour12: true
    })
    .replace(/\s?(am|pm)/i, (_, p) => ` ${p.toLowerCase()}`);

export const dayTime = iso => `${dayYear(iso)}, ${clock(iso)}`;

export const avatarTones = [
  "bg-field-peacock-50 text-field-peacock-700",
  "bg-field-saffron-50 text-field-saffron-700",
  "bg-field-green-50 text-field-green-700",
  "bg-field-marigold-50 text-field-marigold-700",
  "bg-field-indigo-50 text-field-indigo-700"
];

export const initials = name =>
  name
    .split(" ")
    .map(w => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

export const dateRange = (start, end) => {
  const s = shortDate(start);
  const ys = start.slice(0, 4);
  if (!end || end === start) return `${s} ${ys}`;
  const e = shortDate(end);
  const ye = end.slice(0, 4);
  if (ys !== ye) return `${s} ${ys} – ${e} ${ye}`;
  const [sd, sm] = s.split(" ");
  const [, em] = e.split(" ");
  return sm === em ? `${sd}–${e} ${ye}` : `${s} – ${e} ${ye}`;
};
