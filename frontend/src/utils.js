import {
  create,
  parseCreationOptionsFromJSON
} from "@github/webauthn-json/browser-ponyfill";
import { Icon } from "solid-heroicons";
import { checkCircle, exclamationCircle } from "solid-heroicons/solid-mini";
import { createSignal } from "solid-js";

import { matchCardColors } from "./colors";
import { subscriptionStartDate } from "./constants";
import { dayYear } from "./homeTones";

export const getCookie = name => {
  const cookies = document.cookie.split(";").reduce((acc, x) => {
    const [key, val] = x.trim().split("=");
    return { ...acc, [key]: val };
  }, {});
  return cookies[name];
};

// Mirror of the HttpOnly session cookie, set by AuthHintCookieMiddleware, so the
// SPA can tell it is signed out without taking a 401. A hint, not an auth check.
export const hasAuthHint = () => getCookie("hub_auth") === "1";

export const canManageTournaments = user =>
  Boolean(user?.is_staff || (user?.directed_tournament_ids || []).length);

export const filterManageableTournaments = (tournaments, user) => {
  if (!user) return [];
  if (user.is_staff) return tournaments || [];
  const ids = new Set(user.directed_tournament_ids || []);
  return (tournaments || []).filter(t => ids.has(t.id));
};

// A hung /api/me must not leave the header waiting; a test may lower it
// AbortSignal.timeout is missing before iOS 16: no timeout there, no crash
export const meTimeoutSignal = () =>
  AbortSignal.timeout?.(window.__meTimeoutMs ?? 15000);

let inFlight;

export const fetchUserData = (successCallback, failureCallback) => {
  if (!hasAuthHint()) {
    failureCallback();
    return Promise.resolve();
  }
  if (inFlight) return inFlight;
  inFlight = fetch("/api/me", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    signal: meTimeoutSignal()
  })
    .then(response => {
      if (response.status == 200) {
        return response.json().then(data => {
          successCallback(data);
        });
      }
      failureCallback();
    })
    .catch(error => {
      console.log(error);
      failureCallback();
    })
    .finally(() => {
      inFlight = undefined;
    });
  return inFlight;
};

// A bare "YYYY-MM-DD" is a day, not UTC midnight; timestamps stay as they are.
const toDate = value =>
  /^\d{4}-\d{2}-\d{2}$/.test(value) ? parseLocalDate(value) : new Date(value);

export const displayDate = dateString => dayYear(dateString);

export const displayDateShort = dateString => dayYear(dateString);

export const razorpayScriptExists = () => {
  var scripts = document.getElementsByTagName("script");
  for (var i = scripts.length; i--;) {
    if (scripts[i].src == "https://checkout.razorpay.com/v1/checkout.js")
      return true;
  }
  return false;
};

export const loadRazorpayScript = () => {
  return new Promise(resolve => {
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.onload = () => {
      resolve(true);
    };
    script.onerror = () => {
      resolve(false);
    };
    document.body.appendChild(script);
  });
};

export const fetchUrl = (url, successHandler, errorHandler) => {
  fetch(url, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  })
    .then(successHandler)
    .catch(errorHandler);
};

export const subscriptionYearOptions = () => {
  // Get the current date
  const currentDate = new Date();
  const currentMonth = currentDate.getMonth() + 1;
  const year = currentDate.getFullYear();
  const [_, subscriptionEndMonth] = subscriptionStartDate;

  let renewalOptions = [];

  if (currentMonth <= subscriptionEndMonth) {
    renewalOptions.push(year - 1);
    if (currentMonth == subscriptionEndMonth) {
      renewalOptions.push(year);
    }
  } else if (currentMonth >= subscriptionEndMonth) {
    renewalOptions.push(year);
  }

  return renewalOptions;
};

export const findPlayerById = (data, id) => {
  if (data.player?.id === id) {
    return data.player;
  } else {
    return data.wards?.filter(p => p.id === id)?.[0];
  }
};

export const getPlayer = (data, id) => {
  if (data.player?.id === id) {
    return data.player;
  } else {
    return data.wards?.filter(p => p.id === id)?.[0];
  }
};

export const getLabel = (choices, value) => {
  const choice = choices.find(item => item.value === value);
  return choice?.label;
};

export const playerMatches = (player, text, selectedTeam) => {
  const term = text.toLowerCase();
  if (
    selectedTeam &&
    !player.teams.map(team => team["id"].toString()).includes(selectedTeam)
  ) {
    return false;
  }
  return (
    player.full_name.toLowerCase().includes(term) ||
    player.city.toLowerCase().includes(term)
  );
};

export const getAge = (value, on = todayIST()) => {
  const dobDate = typeof value === "string" ? toDate(value) : new Date(value);
  const yearDiff = on.getFullYear() - dobDate.getFullYear();
  const monthDiff = on.getMonth() - dobDate.getMonth();
  const dayDiff = on.getDate() - dobDate.getDate();
  return yearDiff + monthDiff / 12 + dayDiff / 365;
};

// Images still there and not past expiry. An expired card counts as missing,
// so a student is asked for this year's.
export const isCollegeIdActive = collegeId =>
  Boolean(collegeId) &&
  !collegeId.images_removed_at &&
  parseLocalDate(collegeId.expiry) >= todayIST();

export const getStatusAndPercent = player => {
  const status = {
    profile: !!player?.id,
    // vaccine: !!player?.vaccination,
    // ucLink: !!player?.ultimate_central_id,
    subscription: player?.subscription?.is_active,
    waiver: player?.subscription?.waiver_valid,
    coc: player?.subscription?.coc_agreed,
    accreditation: player?.accreditation?.is_valid,
    commentary_info: !!player?.commentary_info,
    college_id:
      player?.occupation === "College-Student"
        ? isCollegeIdActive(player.college_id)
        : true
  };
  const percent = Math.round(
    (Object.values(status).filter(x => x).length * 100) /
      Object.keys(status).length
  );
  return { status, percent };
};

export const showPlayerStatus = player => {
  const { percent } = getStatusAndPercent(player);
  const incomplete = percent < 100;
  return (
    <span
      class={incomplete ? "text-field-saffron-700" : "text-field-green-700"}
    >
      <Icon
        path={incomplete ? exclamationCircle : checkCircle}
        style={{ width: "24px", display: "inline-block" }}
      />
    </span>
  );
};

export const assetURL = name =>
  process.env.NODE_ENV === "production"
    ? `/static/assets/${name}`
    : `/assets/${name}`;

export const showMatchSeed = (match, seeded) =>
  seeded !== false ||
  !(match?.pool || (match?.swiss_round && match?.sequence_number === 1));

export const matchTeamLabel = (match, teamNo, seeded) => {
  const name = match?.[`team_${teamNo}`]?.name;
  const seed = match?.[`placeholder_seed_${teamNo}`];
  return showMatchSeed(match, seeded) && seed != null
    ? `${name} (${seed})`
    : name;
};

export const getMatchCardColor = match => {
  let color = "";
  if (match && match.pool) {
    const poolColors = matchCardColors["pool"];
    color = poolColors[(match.pool.sequence_number - 1) % poolColors.length];
  } else if (match && match.cross_pool) {
    const cpColors = matchCardColors["cross_pool"];
    color = cpColors[(match.sequence_number - 1) % cpColors.length];
  } else if (match && match.bracket) {
    const bracketGroups = matchCardColors["bracket"];
    const groupColors =
      bracketGroups[(match.bracket.sequence_number - 1) % bracketGroups.length];
    color = groupColors[(match.sequence_number - 1) % groupColors.length];
  } else if (match && match.position_pool) {
    const ppColors = matchCardColors["position_pool"];
    color =
      ppColors[(match.position_pool.sequence_number - 1) % ppColors.length];
  } else if (match && match.swiss_round) {
    const swissGroups = matchCardColors["swiss_round"];
    const groupColors =
      swissGroups[(match.swiss_round.sequence_number - 1) % swissGroups.length];
    color = groupColors[(match.sequence_number - 1) % groupColors.length];
  }
  return color;
};

// The event's own title; Breadcrumbs truncates a long one and shows it in full
// as a tooltip. Only an event without a title falls back to the slug.
export const saveErrorMessage = (e, what) =>
  e instanceof TypeError || e instanceof SyntaxError
    ? `Hub didn't save your ${what}. Check your connection and try again.`
    : errorText(e);

// Sign in, then come back to this page.
export const signInHref = () =>
  `/login?redirect=${encodeURIComponent(
    window.location.pathname + window.location.search
  )}`;

// What to tell a person about any thrown value. fetch() throws a TypeError
// when Hub can't be reached at all.
export const errorText = e => {
  if (e instanceof TypeError)
    return "Couldn't reach Hub. Check your connection and try again.";
  if (typeof e?.message === "string" && e.message) return e.message;
  return e ? String(e) : "";
};

// Try again that says it's trying until the retry settles.
export const useRetry = props => {
  const [retrying, setRetrying] = createSignal(false);
  const retry = async () => {
    if (retrying()) return;
    setRetrying(true);
    try {
      await props.onRetry();
    } finally {
      setRetrying(false);
    }
  };
  return {
    retrying,
    retry,
    label: () => (retrying() ? "Trying…" : "Try again")
  };
};

export const getTournamentBreadcrumbName = (tournamentSlug, title) => {
  if (title?.trim()) return title.trim();
  let category = "",
    level = "",
    area = "";

  const slugWords = new Set(tournamentSlug.toLowerCase().split("-"));

  // Category
  if (slugWords.has("ncs")) {
    category = "Mixed";
  } else if (slugWords.has("nocs")) {
    category = "Opens";
  } else if (slugWords.has("nwcs")) {
    category = "Womens";
  } else if (slugWords.has("beach")) {
    category = "Beach";
  } else if (slugWords.has("ncuc") || slugWords.has("college")) {
    category = "College";
  } else if (slugWords.has("nsuc") || slugWords.has("school")) {
    category = "School";
  } else if (slugWords.has("masters")) {
    category = "Masters";
  } else if (slugWords.has("sakkath")) {
    category = "Sakkath";
  } else if (slugWords.has("u24")) {
    category = "U24";
  } else if (slugWords.has("bharat")) {
    category = "States";
  }

  // Level
  if (slugWords.has("sectionals")) {
    level = "Sectionals";
  } else if (slugWords.has("regionals")) {
    level = "Regionals";
  } else if (slugWords.has("nationals") || slugWords.has("ncuc")) {
    level = "Nationals";
  } else if (slugWords.has("qualifiers")) {
    level = "Qualifiers";
  }

  // Area: It can be either north or south not both
  if (slugWords.has("north")) {
    area = "N";
  } else if (slugWords.has("south")) {
    area = "S";
  } else if (slugWords.has("nw")) {
    area = "NW";
  } else if (slugWords.has("ne")) {
    area = "NE";
  } else if (slugWords.has("sw")) {
    area = "SW";
  } else if (slugWords.has("se")) {
    area = "SE";
  }

  // Append west or east to empty or north/south already in area string to accommodate NW / SE etc.
  if (slugWords.has("west")) {
    area += "W";
  }
  if (slugWords.has("east")) {
    area += "E";
  }

  let name = "";
  if (category.length > 0) {
    name += category;
  }
  if (level.length > 0) {
    name += level;
  }
  if (area.length > 0) {
    name += ` (${area})`;
  }

  if (name.length === 0) {
    name = title || tournamentSlug.split("-")[0];
  }

  return name;
};

/**
 * @param {number} delay_ms Delay in milliseconds
 */
export function delay(delay_ms) {
  return new Promise(res => setTimeout(async () => res(), delay_ms));
}

const PASSKEY_FAILED = "Couldn't set up a passkey. Try again.";

const passkeyError = async response => {
  try {
    const data = await response.json();
    return { error: data.message || PASSKEY_FAILED };
  } catch {
    return { error: PASSKEY_FAILED };
  }
};

export const registerPasskey = async () => {
  const creationOptions = await fetch("/api/passkey/create/start", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!creationOptions.ok) return passkeyError(creationOptions);

  const creationOptionsData = await creationOptions.json();

  let credential;
  try {
    credential = await create(
      parseCreationOptionsFromJSON(
        JSON.parse(creationOptionsData["passkey_response"])
      )
    );
  } catch {
    return { error: PASSKEY_FAILED };
  }

  const creationResponse = await fetch("/api/passkey/create/finish", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    body: JSON.stringify({ passkey_request: JSON.stringify(credential) })
  });
  if (!creationResponse.ok) return passkeyError(creationResponse);

  return { success: "Passkey created." };
};

export const todayIST = () => {
  const now = new Date();
  const utc = now.getTime() + now.getTimezoneOffset() * 60000;
  const ist = new Date(utc + 5.5 * 3600000);
  return new Date(ist.getFullYear(), ist.getMonth(), ist.getDate());
};

// A local Date as "YYYY-MM-DD", the inverse of parseLocalDate.
export const isoDay = d => {
  const pad = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};

// Today in India as "YYYY-MM-DD", for date inputs and day comparisons.
export const todayISTString = () => isoDay(todayIST());

/** Parse "YYYY-MM-DD" as local midnight, matching todayIST(). */
export const parseLocalDate = dateStr => {
  if (!dateStr) return new Date(NaN);
  const [y, m, d] = dateStr.split("-").map(Number);
  return new Date(y, m - 1, d);
};

export const latestDate = (...dates) => {
  const valid = dates.filter(Boolean).map(d => parseLocalDate(d).getTime());
  return valid.length > 0 ? Math.max(...valid) : NaN;
};

export const ifTodayInBetweenDates = (start, end) => {
  const currentDate = todayIST();
  const startDate =
    typeof start === "string" ? parseLocalDate(start) : new Date(start);
  const endDate = typeof end === "string" ? parseLocalDate(end) : new Date(end);
  return currentDate >= startDate && currentDate <= endDate;
};

// Teams can still sign up (late window included).
export const isTeamRegistrationOpen = event =>
  Boolean(event?.team_registration_start_date) &&
  ifTodayInBetweenDates(
    event.team_registration_start_date,
    latestDate(
      event.team_late_penalty_end_date,
      event.team_registration_end_date
    )
  );

// Players can still sign up (late window included).
export const isPlayerRegistrationOpen = event =>
  Boolean(event?.player_registration_start_date) &&
  ifTodayInBetweenDates(
    event.player_registration_start_date,
    latestDate(
      event.player_late_penalty_end_date,
      event.player_registration_end_date
    )
  );

// Registration while a tournament is being scheduled; its page otherwise
// (drafts included, which only staff and directors see).
export const tournamentLink = tournament => {
  const slug = tournament?.event?.slug;
  return tournament?.status === "SCH"
    ? `/tournament/${slug}/register`
    : `/tournament/${slug}`;
};

// A crumb back to the tournament from one of its team pages. "all" keeps
// the registration list from sending a one-team admin straight back.
export const tournamentCrumb = tournament => {
  const link = tournamentLink(tournament);
  return link.endsWith("/register") ? `${link}?all` : link;
};

export const calculateLatePenalty = (
  regEndDate,
  penaltyPerDay,
  penaltyEndDate
) => {
  const today = todayIST();
  const regEnd = parseLocalDate(regEndDate);

  if (today <= regEnd || penaltyPerDay <= 0) return { daysLate: 0, penalty: 0 };

  if (penaltyEndDate) {
    const penaltyEnd = parseLocalDate(penaltyEndDate);
    if (today > penaltyEnd) return { daysLate: 0, penalty: 0 };
  }

  const daysLate = Math.round((today - regEnd) / (1000 * 60 * 60 * 24));
  return { daysLate, penalty: daysLate * penaltyPerDay };
};

const relativeTime = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const timeUnits = [
  ["day", 86400],
  ["hour", 3600],
  ["minute", 60]
];

// "just now", "5 minutes ago", "yesterday"; a date once it's over a week old.
export const timeAgo = iso => {
  // Never in the future: the device's clock may run behind the server's.
  const seconds = Math.min(0, (new Date(iso) - Date.now()) / 1000);
  if (-seconds >= 7 * 86400) return displayDateShort(iso);
  const [unit, size] = timeUnits.find(([, s]) => Math.abs(seconds) >= s) || [];
  return unit
    ? relativeTime.format(Math.round(seconds / size), unit)
    : "just now";
};

// "Community Subscription" reads as "Community" under a Tier heading.
export const tierWord = name => name?.replace(/ Subscription$/, "");
