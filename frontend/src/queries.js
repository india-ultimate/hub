import { apiError } from "./apiError";
import { getCookie, hasAuthHint, meTimeoutSignal } from "./utils";

// Pages built before apiError show a refusal's message as their data (a
// FetchNotFound with it); keep that, and throw what they can't show. A crash
// throws too, so a failed refresh keeps the data already on screen.
const dataOrError = async response => {
  if (response.ok) return response.json();
  const error = await apiError(response);
  if (response.status < 500 && typeof error.body?.message === "string")
    return error.body;
  throw error;
};

export const fetchHomeStats = async () => {
  const response = await fetch("/api/home/stats");
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

// null when the signed-in user has no player profile.
export const fetchHomeSeason = async () => {
  const response = await fetch("/api/home/season", {
    credentials: "same-origin"
  });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchHomeChampions = async () => {
  const response = await fetch("/api/home/champions");
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchPublicMatches = async () => {
  const response = await fetch("/api/public/matches");
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchTransactions = async () => {
  const response = await fetch("/api/transactions", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchReceipts = async () => {
  const response = await fetch("/api/receipts", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchLetters = async () => {
  const response = await fetch("/api/letters", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchAllManualTransactions = async () => {
  const response = await fetch(
    "/api/transactions?user_only=false&only_manual=True",
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchEvents = async () => {
  const response = await fetch("/api/events?include_all=true", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchAllInvalidManualTransactions = async () => {
  const response = await fetch(
    "/api/transactions?user_only=false&only_invalid=true&only_manual=true",
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchPlayers = async () => {
  const response = await fetch("/api/players", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchPlayerById = async playerId => {
  const response = await fetch(`/api/players/${playerId}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchTeams = async () => {
  const response = await fetch("/api/teams", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchTeamCities = () => fetchJson("/api/teams/cities");

export const fetchSeasons = async () => {
  const response = await fetch("/api/seasons", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

// null when no season covers today. Don't derive this from fetchSeasons.
export const fetchCurrentSeason = async () => {
  const response = await fetch("/api/seasons/current", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (response.status === 404) {
    return null;
  }
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

// The tiers on sale for a season, priced by the server. Passing a player
// also says whether each tier is available to them and, when they are moving
// up, the difference they owe rather than the full price. Never price a
// subscription in the browser.
export const fetchSeasonPlans = async (seasonId, playerId) => {
  const params = playerId ? `?player_id=${playerId}` : "";
  const response = await fetch(`/api/seasons/${seasonId}/plans${params}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

// For each person asked about: the tier they hold this season, and what they
// could be bought at what checkout charges.
export const fetchSeasonQuotes = async (seasonId, playerIds) => {
  if (!seasonId || playerIds.length === 0) {
    return [];
  }
  const response = await fetch(
    `/api/seasons/${seasonId}/quotes?player_ids=${playerIds.join(",")}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchPlayerSubscriptions = async playerId => {
  const response = await fetch(`/api/players/${playerId}/subscriptions`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

const fetchJson = async url => {
  const response = await fetch(url);
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchHomeLeaders = () => fetchJson("/api/home/leaders");

export const fetchHomeContributors = () => fetchJson("/api/home/contributors");

const teamParams = ({ text, city, type, active } = {}) => {
  const params = new URLSearchParams();
  if (text) params.set("text", text);
  if (city) params.set("city", city);
  if (type) params.set("type", type);
  if (active) params.set("active", "1");
  return params;
};

export const fetchTeamFacets = (filters = {}) => {
  const params = teamParams({ ...filters, type: undefined }).toString();
  return fetchJson(`/api/teams/facets${params ? `?${params}` : ""}`);
};

export const searchTeams = async (pagination, filters = {}) => {
  const params = teamParams(filters);
  if (pagination.pageIndex) {
    params.set("page", pagination.pageIndex + 1);
  }
  const query = params.toString();

  const response = await fetch(`/api/teams/search${query ? `?${query}` : ""}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const searchUsers = async searchText => {
  let baseUrl = "/api/users/search";
  let params = new URLSearchParams();
  if (searchText) {
    params.set("text", searchText);
  }
  if (params.toString().length > 0) {
    baseUrl = baseUrl + "?" + params.toString();
  }
  const response = await fetch(baseUrl, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchTournamentDirectors = async tournamentId => {
  const response = await fetch(`/api/tournament/${tournamentId}/directors`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const addTournamentDirector = async ({ tournamentId, userId }) => {
  const response = await fetch(`/api/tournament/${tournamentId}/directors`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ user_id: userId })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const removeTournamentDirector = async ({ tournamentId, userId }) => {
  const response = await fetch(
    `/api/tournament/${tournamentId}/directors/${userId}`,
    {
      method: "DELETE",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const searchPlayers = async (searchText, pagination) => {
  let baseUrl = "/api/players/search";
  let params = new URLSearchParams();
  if (searchText) {
    params.set("text", searchText);
  }
  if (pagination.pageIndex) {
    params.set("page", pagination.pageIndex + 1);
  }
  if (params.toString().length > 0) {
    baseUrl = baseUrl + "?" + params.toString();
  }
  const response = await fetch(baseUrl, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const getRecommendedPlayers = async (teamSlug, pagination) => {
  let baseUrl = "/api/players/recommend";
  let params = new URLSearchParams();
  if (teamSlug) {
    params.set("team_slug", teamSlug);
  }
  if (pagination.pageIndex) {
    params.set("page", pagination.pageIndex + 1);
  }
  if (params.toString().length > 0) {
    baseUrl = baseUrl + "?" + params.toString();
  }
  const response = await fetch(baseUrl, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchTeamBySlug = async team_slug => {
  const response = await fetch(`/api/team/${team_slug}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

export const fetchAllSeries = async () => {
  const response = await fetch("/api/series/all", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchSeriesBySlug = async series_slug => {
  const response = await fetch(`/api/series/?slug=${series_slug}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchSeriesInvitations = async series_slug => {
  const response = await fetch(
    `/api/series/${series_slug}/invitations-received`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchTeamSeriesInvitationsSent = async (
  series_slug,
  team_slug
) => {
  const response = await fetch(
    `/api/series/${series_slug}/team/${team_slug}/invitations-sent`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchSeriesTeamBySlug = async (series_slug, team_slug) => {
  const response = await fetch(`/api/series/${series_slug}/team/${team_slug}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchTeamSeriesRoster = async (series_slug, team_slug) => {
  const response = await fetch(
    `/api/series/${series_slug}/team/${team_slug}/roster`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

// Live tournaments first; otherwise the server's order (newest first).
const liveFirst = (a, b) => (b.status === "LIV") - (a.status === "LIV");

export const fetchTournaments = async () => {
  const response = await fetch("/api/tournaments", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const tournaments = await response.json();
  return tournaments.sort(liveFirst);
};

// query: "?year=2025", "?recent=1", or "" for this year and upcoming.
export const fetchTournamentCards = async (query = "") => {
  const response = await fetch(`/api/tournaments/public${query}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  data.tournaments.sort(liveFirst);
  return data;
};

export const fetchCalendar = async ({ from, to, teams = [] }) => {
  const params = new URLSearchParams({ from, to });
  if (teams.length) params.set("teams", teams.join(","));
  const response = await fetch(`/api/calendar?${params}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data?.message || JSON.stringify(data));
  }
  return data;
};

export const fetchCalendarFeed = async () => {
  const response = await fetch("/api/calendar/feed", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data?.message || JSON.stringify(data));
  }
  return data;
};

export const resetCalendarFeed = async () => {
  const response = await fetch("/api/calendar/feed/reset", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data?.message || JSON.stringify(data));
  }
  return data;
};

export const fetchTournament = async tournament_id => {
  const response = await fetch(`/api/tournament?id=${tournament_id}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

/**
 *
 * @param {string} tournament_slug
 * @returns
 */
export const fetchTournamentBySlug = async tournament_slug => {
  const response = await fetch(`/api/tournament?slug=${tournament_slug}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

const partnersRequest = async (url, { method = "GET", json, form } = {}) => {
  const headers = { "X-CSRFToken": getCookie("csrftoken") };
  if (json !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api/partners${url}`, {
    method,
    headers,
    credentials: "same-origin",
    body: form ?? (json === undefined ? undefined : JSON.stringify(json))
  });
  if (response.status === 204) return null;
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json().catch(() => ({}));
  return data;
};

export const fetchPartnerCatalog = text =>
  partnersRequest(`/catalog?${new URLSearchParams({ text })}`);

export const createPartner = form =>
  partnersRequest("/catalog", { method: "POST", form });

export const updatePartner = ({ id, form }) =>
  partnersRequest(`/catalog/${id}`, { method: "POST", form });

export const fetchTournamentPartners = tournamentId =>
  partnersRequest(`/tournament/${tournamentId}`);

export const addTournamentPartner = ({ tournamentId, partnerId, role, note }) =>
  partnersRequest(`/tournament/${tournamentId}`, {
    method: "POST",
    json: { partner_id: partnerId, role, note }
  });

export const updatePlacement = ({ id, role, note }) =>
  partnersRequest(`/placement/${id}`, { method: "PUT", json: { role, note } });

export const reorderPlacements = ({ tournamentId, ids }) =>
  partnersRequest(`/tournament/${tournamentId}/order`, {
    method: "POST",
    json: { ids }
  });

export const removePlacement = id =>
  partnersRequest(`/placement/${id}`, { method: "DELETE" });

const reportParams = filters =>
  new URLSearchParams(
    Object.entries(filters).filter(([, value]) => value != null && value !== "")
  );

export const fetchPartnerReport = filters =>
  partnersRequest(`/report?${reportParams(filters)}`);

export const partnerReportCsvUrl = filters =>
  `/api/partners/report.csv?${reportParams(filters)}`;

export const fetchSharedPartnerReport = ({ token, period }) =>
  partnersRequest(
    `/shared/${encodeURIComponent(token)}?${reportParams({ period })}`
  );

export const sharedPartnerReportCsvUrl = ({ token, period }) =>
  `/api/partners/shared/${encodeURIComponent(token)}.csv?${reportParams({ period })}`;

export const makePartnerShareLink = ({ slug, fresh = false }) =>
  partnersRequest(`/${slug}/share${fresh ? "?new=true" : ""}`, {
    method: "POST"
  });

export const turnOffPartnerShareLink = slug =>
  partnersRequest(`/${slug}/share`, { method: "DELETE" });

export const postTournamentVisit = async tournamentId => {
  await fetch("/api/partners/visit", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ tournament_id: tournamentId })
  });
};

/**
 * @typedef {object} TournamentField
 * @property {number} id
 * @property {string} name
 * @property {boolean} is_broadcasted
 */

/**
 * @param {number} tournament_id
 * @returns {Promise<TournamentField[]>}
 * @throws
 */
export const fetchFieldsByTournamentId = async tournament_id => {
  const response = await fetch(`/api/tournament/${tournament_id}/fields`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

/**
 * @param {string} slug
 * @returns {Promise<TournamentField[]>}
 * @throws
 */

export const fetchFieldsByTournamentSlug = async slug => {
  const response = await fetch(`/api/tournament/slug/${slug}/fields`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchPools = async tournament_id => {
  const response = await fetch(`/api/tournament/pools?id=${tournament_id}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

export const fetchPoolsBySlug = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/pools?slug=${tournament_slug}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchCrossPool = async tournament_id => {
  const response = await fetch(
    `/api/tournament/cross-pool?id=${tournament_id}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchCrossPoolBySlug = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/cross-pool?slug=${tournament_slug}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchBrackets = async tournament_id => {
  const response = await fetch(`/api/tournament/brackets?id=${tournament_id}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

export const fetchBracketsBySlug = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/brackets?slug=${tournament_slug}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchPositionPools = async tournament_id => {
  const response = await fetch(
    `/api/tournament/position-pools?id=${tournament_id}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchPositionPoolsBySlug = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/position-pools?slug=${tournament_slug}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchSwissRounds = async tournament_id => {
  const response = await fetch(
    `/api/tournament/swiss-rounds?id=${tournament_id}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchSwissRoundsBySlug = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/swiss-rounds?slug=${tournament_slug}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchMatches = async tournament_id => {
  const response = await fetch(`/api/tournament/${tournament_id}/matches`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

export const fetchMatch = async match_id => {
  const response = await fetch(`/api/match/${match_id}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

export const fetchMatchStats = async match_id => {
  const response = await fetch(`/api/match/${match_id}/stats`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) throw await apiError(response);
  return await response.json();
};

export const fetchMatchesBySlug = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/slug/${tournament_slug}/matches`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

// The site-wide Watch page; `params` is a URLSearchParams of its filters.
export const fetchWatchVideos = async (params, offset) => {
  const query = new URLSearchParams(params);
  query.set("offset", offset);
  const response = await fetch(`/api/videos?${query}`);
  return await dataOrError(response);
};

// `type` and `india` narrow the counts to what they list.
export const fetchWatchFilters = async (type, india) =>
  dataOrError(
    await fetch(
      `/api/videos/filters?${new URLSearchParams({ type: type ?? "", ...(india && { india }) })}`
    )
  );

export const fetchTournamentVideos = async slug => {
  const response = await fetch(`/api/tournament/slug/${slug}/videos`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  return await dataOrError(response);
};

const sendVideo = async (url, method, body) => {
  const response = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: body && JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const addMatchVideo = ({ match_id, url }) =>
  sendVideo(`/api/match/${match_id}/videos`, "POST", { url });

export const removeMatchVideo = ({ match_id, video_id }) =>
  sendVideo(`/api/match/${match_id}/videos/${video_id}`, "DELETE");

export const moveVideo = ({ video_id, match_id }) =>
  sendVideo(`/api/videos/${video_id}/move`, "POST", { match_id });

export const setVideoHidden = ({ video_id, hidden }) =>
  sendVideo(`/api/videos/${video_id}/hidden`, "POST", { hidden });

export const fetchUnmatchedVideos = async tournament_id => {
  const response = await fetch(
    `/api/tournament/${tournament_id}/videos/unmatched`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const searchSeriesRosterPlayers = async (
  tournament_slug,
  team_slug,
  searchText,
  pagination
) => {
  let baseUrl = `/api/tournament/${tournament_slug}/team/${team_slug}/players/search`;
  let params = new URLSearchParams();
  if (searchText) {
    params.set("text", searchText);
  }
  if (pagination.pageIndex) {
    params.set("page", pagination.pageIndex + 1);
  }
  if (params.toString().length > 0) {
    baseUrl = baseUrl + "?" + params.toString();
  }
  console.log(baseUrl);
  const response = await fetch(baseUrl, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchTournamentTeamMatches = async (
  tournament_slug,
  team_slug
) => {
  const response = await fetch(
    `/api/tournament/${tournament_slug}/team/${team_slug}/matches`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  return await dataOrError(response);
};

export const fetchTournamentTeamBySlug = async (
  tournament_slug,
  team_slug,
  use_uc_registrations
) => {
  if (use_uc_registrations) {
    return await fetchTournamentTeamBySlugV1(tournament_slug, team_slug);
  }
  return await fetchTournamentTeamBySlugV2(tournament_slug, team_slug);
};

export const fetchTournamentTeamBySlugV1 = async (
  tournament_slug,
  team_slug
) => {
  const response = await fetch(
    `/api/v1/tournament/${tournament_slug}/team/${team_slug}/roster`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchTournamentTeamBySlugV2 = async (
  tournament_slug,
  team_slug
) => {
  const response = await fetch(
    `/api/v2/tournament/${tournament_slug}/team/${team_slug}/roster`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchTournamentTeamPointsBySlugV2 = async (
  tournament_slug,
  team_slug
) => {
  const response = await fetch(
    `/api/v2/tournament/${tournament_slug}/team/${team_slug}/roster-points`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchUserAccessByTournamentSlug = async tournament_slug => {
  if (!hasAuthHint()) {
    return {
      is_staff: false,
      is_tournament_admin: false,
      is_tournament_director: false,
      is_tournament_volunteer: false,
      playing_team_id: null,
      admin_team_ids: []
    };
  }
  const response = await fetch(
    `/api/me/access?tournament_slug=${tournament_slug}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchUser = async () => {
  if (!hasAuthHint()) {
    throw new Error("Not authenticated");
  }
  const response = await fetch("/api/me", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    signal: meTimeoutSignal()
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchUserRegistrations = async () => {
  // Same empty list the API returns for a user with no player profile.
  if (!hasAuthHint()) {
    return [];
  }
  const response = await fetch("/api/me/registrations", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchMine = async () => {
  const response = await fetch("/api/merge-accounts/mine", {
    credentials: "same-origin"
  });
  if (!response.ok) throw await apiError(response);
  return response.json();
};

// Mutations ----------------

export const createTournament = async formData => {
  const response = await fetch("/api/tournaments", {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: formData
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const createTournamentFromEvent = async formData => {
  const response = await fetch("/api/tournaments/event", {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: formData
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const updateSeeding = async ({ id, teamSeeding }) => {
  let seedToTeamId = {};
  teamSeeding.forEach(
    (teamId, seeding) => (seedToTeamId[(seeding + 1).toString()] = teamId)
  );
  const response = await fetch(`/api/tournament/update/${id}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ seeding: seedToTeamId })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

const seedingRequest = async (path, options) => {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const setTournamentSeeded = ({ id, seeded }) =>
  seedingRequest(`/api/tournament/${id}/seeded`, {
    method: "PUT",
    body: JSON.stringify({ seeded })
  });

export const drawTournamentSeeding = ({ id }) =>
  seedingRequest(`/api/tournament/${id}/draw`, { method: "POST" });

export const deleteTournament = async ({ id }) => {
  const response = await fetch(`/api/tournament/delete/${id}`, {
    method: "DELETE",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const addTeamSeriesRegistration = async ({ series_slug, body }) => {
  const response = await fetch(`/api/series/${series_slug}/register-team`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const removeTeamSeriesRegistration = async ({ series_slug, body }) => {
  const response = await fetch(`/api/series/${series_slug}/deregister-team`, {
    method: "DELETE",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const invitePlayerToSeries = async ({
  series_slug,
  team_slug,
  body
}) => {
  const response = await fetch(
    `/api/series/${series_slug}/team/${team_slug}/invitation`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify(body)
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const revokeInvitation = async ({ invitation_id }) => {
  const response = await fetch(`/api/series/invitation/${invitation_id}`, {
    method: "DELETE",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const getSeriesInvitationFromEmail = async ({ token }) => {
  const response = await fetch(
    `/api/series/invitation/details?token=${encodeURIComponent(token)}`
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return response.json();
};

export const acceptSeriesInvitationFromEmail = async ({ token }) => {
  const response = await fetch(`/api/series/invitation/accept?token=${token}`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    }
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const declineSeriesInvitationFromEmail = async ({ token }) => {
  const response = await fetch(
    `/api/series/invitation/decline?token=${token}`,
    {
      method: "GET",
      headers: {
        "Content-Type": "application/json"
      }
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const acceptSeriesInvitation = async ({ invitation_id }) => {
  const response = await fetch(
    `/api/series/invitation/${invitation_id}/accept`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const declineSeriesInvitation = async ({ invitation_id }) => {
  const response = await fetch(
    `/api/series/invitation/${invitation_id}/decline`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const registerYourselfToSeries = async ({ series_slug, team_slug }) => {
  const response = await fetch(
    `/api/series/${series_slug}/team/${team_slug}/roster/add-self`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const addTeamRegistration = async ({ tournament_id, body }) => {
  const response = await fetch(
    `/api/tournament/${tournament_id}/register-team`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify(body)
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const removeTeamRegistration = async ({ tournament_id, body }) => {
  const response = await fetch(
    `/api/tournament/${tournament_id}/deregister-team`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify(body)
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const removeFromRoster = async ({
  event_id,
  team_id,
  registration_id
}) => {
  const response = await fetch(
    `/api/tournament/${event_id}/team/${team_id}/roster/${registration_id}`,
    {
      method: "DELETE",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const updatePlayerRegistration = async ({
  event_id,
  team_id,
  registration_id,
  body
}) => {
  const response = await fetch(
    `/api/tournament/${event_id}/team/${team_id}/roster/${registration_id}`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify(body)
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const createField = async ({ tournament_id, body }) => {
  const response = await fetch(`/api/tournament/${tournament_id}/field`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const updateField = async ({ field_id, body }) => {
  const response = await fetch(`/api/tournament/field/${field_id}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const deleteField = async ({ field_id }) => {
  const response = await fetch(`/api/tournament/field/${field_id}`, {
    method: "DELETE",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const createPool = async ({
  tournament_id,
  seq_num,
  name,
  seeding_list,
  ranking = "WIN",
  fixtures = []
}) => {
  const response = await fetch(`/api/tournament/pool/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({
      seeding: JSON.parse(seeding_list),
      sequence_number: parseInt(seq_num),
      name: name,
      ranking,
      fixtures: fixtures.length ? fixtures : null
    })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const createSwissRound = async ({
  tournament_id,
  num_rounds,
  seeding,
  sequence_number,
  name
}) => {
  const response = await fetch(`/api/tournament/swiss-round/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({
      num_rounds: parseInt(num_rounds),
      seeding: JSON.parse(seeding),
      sequence_number: parseInt(sequence_number),
      name
    })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const rerunSwissRound = async ({ swiss_round_id }) => {
  const response = await fetch(
    `/api/tournament/swiss-round/${swiss_round_id}/rerun`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const createCrossPool = async ({ tournament_id }) => {
  const response = await fetch(`/api/tournament/cross-pool/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const createBracket = async ({ tournament_id, seq_num, name }) => {
  const response = await fetch(`/api/tournament/bracket/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({
      sequence_number: parseInt(seq_num),
      name: name
    })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const createPositionPool = async ({
  tournament_id,
  seq_num,
  name,
  seeding_list
}) => {
  const response = await fetch(
    `/api/tournament/position-pool/${tournament_id}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify({
        seeding: JSON.parse(seeding_list),
        sequence_number: parseInt(seq_num),
        name: name
      })
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const createMatch = async ({ tournament_id, body }) => {
  const response = await fetch(`/api/tournament/match/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const updateMatch = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/update`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const dryRunTournament = async ({ tournament_id }) => {
  const response = await fetch(`/api/tournament/${tournament_id}/dry-run`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  }).catch(() => {
    // The browser's own words ("Failed to fetch", "Load failed") mean nothing to staff.
    throw new Error(
      "Hub could not be reached. Check your connection and run the test again."
    );
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const startTournament = async ({ tournament_id }) => {
  const response = await fetch(`/api/tournament/start/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const generateTournamentFixtures = async ({ tournament_id }) => {
  const response = await fetch(
    `/api/tournament/generate-fixtures/${tournament_id}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const addMatchScore = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/score`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

// A completed Power Ranking Phase game's score, fixed before any placement game.
export const correctMatchScore = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/correct-score`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const submitMatchScore = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/submit-score`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const submitMatchSpiritScore = async ({ match_id, team_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/submit-spirit-score`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ ...body, team_id })
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const addMatchSpiritScore = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/update`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const deleteMatch = async ({ match_id }) => {
  const response = await fetch(`/api/match/${match_id}`, {
    method: "DELETE",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const updateTournamentRules = async ({ tournament_id, body }) => {
  const response = await fetch(`/api/tournament/rules/${tournament_id}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const createTeam = async formData => {
  const response = await fetch("/api/teams", {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: formData
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const updateTeamName = async body => {
  const response = await fetch("/api/teams/edit-name", {
    method: "PUT",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const updateTeam = async formData => {
  const response = await fetch("/api/teams/edit", {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: formData
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const fetchTournamentLeaderboard = async tournament_slug => {
  const response = await fetch(
    `/api/tournament/${tournament_slug}/leaderboard`,
    {
      method: "GET",
      headers: {
        "Content-Type": "application/json",
        XrCSRFToken: getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const createMatchStats = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/stats`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const createMatchStatsEvent = async ({ match_id, body }) => {
  const response = await fetch(`/api/match/${match_id}/stats/event`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const matchStatsSwitchOffense = async ({ match_id }) => {
  const response = await fetch(`/api/match/${match_id}/stats/switch-offense`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const matchStatsUndo = async ({ match_id }) => {
  const response = await fetch(`/api/match/${match_id}/stats/event/undo`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const matchStatsHalfTime = async ({ match_id }) => {
  const response = await fetch(`/api/match/${match_id}/stats/half-time`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const matchStatsFullTime = async ({ match_id }) => {
  const response = await fetch(`/api/match/${match_id}/stats/full-time`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

// Ticket API functions
export const fetchTickets = async ({
  q = "",
  status = [],
  category = "",
  mine = false,
  assigned = false,
  upvoted = false,
  excludePrivate = false,
  sort = "",
  page = 1
} = {}) => {
  const queryParams = new URLSearchParams();
  if (q) queryParams.set("q", q);
  status.forEach(value => queryParams.append("status", value));
  if (category) queryParams.set("category", category);
  if (mine) queryParams.set("mine", "true");
  if (assigned) queryParams.set("assigned", "true");
  if (upvoted) queryParams.set("upvoted", "true");
  if (excludePrivate) queryParams.set("exclude_private", "true");
  if (sort) queryParams.set("sort", sort);
  if (page > 1) queryParams.set("page", String(page));

  const response = await fetch(`/api/ticket/?${queryParams}`, {
    method: "GET",
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchTicketDetail = async ticketId => {
  const response = await fetch(`/api/ticket/${ticketId}`, {
    method: "GET",
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const createTicket = async data => {
  const response = await fetch("/api/ticket/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const addTicketMessage = async (ticketId, data) => {
  const formData = new FormData();
  formData.append("message_details", JSON.stringify({ message: data.message }));
  if (data.attachment) {
    formData.append("attachment", data.attachment);
  }

  const response = await fetch(`/api/ticket/${ticketId}/message`, {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
      // Do not set Content-Type; browser will set it for FormData
    },
    credentials: "same-origin",
    body: formData
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

const changeTicketMessage = async (ticketId, messageId, options) => {
  const response = await fetch(`/api/ticket/${ticketId}/message/${messageId}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json().catch(() => ({}));
  return responseData;
};

export const editTicketMessage = (ticketId, messageId, message) =>
  changeTicketMessage(ticketId, messageId, {
    method: "PATCH",
    body: JSON.stringify({ message })
  });

export const deleteTicketMessage = (ticketId, messageId) =>
  changeTicketMessage(ticketId, messageId, { method: "DELETE" });

export const setTicketUpvote = async (ticketId, upvote) => {
  const response = await fetch(`/api/ticket/${ticketId}/upvote`, {
    method: upvote ? "POST" : "DELETE",
    headers: { "X-CSRFToken": getCookie("csrftoken") },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const updateTicket = async (ticketId, data) => {
  const response = await fetch(`/api/ticket/${ticketId}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

// JSON requests with the CSRF header, then the committee API functions
const jsonRequest = async (url, method = "GET", data) => {
  const response = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    ...(data && { body: JSON.stringify(data) })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const body = await response.json().catch(() => null);
  return body;
};

export const fetchNationalTeams = () => jsonRequest("/api/national-teams");

export const fetchSquad = slug => jsonRequest(`/api/national-teams/${slug}`);

const manage = "/api/national-teams/manage";

export const fetchManageEvents = () => jsonRequest(`${manage}/events`);

export const saveManageEvent = ({ slug, ...data }) =>
  slug
    ? jsonRequest(`${manage}/events/${slug}`, "PUT", data)
    : jsonRequest(`${manage}/events`, "POST", data);

export const deleteManageEvent = slug =>
  jsonRequest(`${manage}/events/${slug}`, "DELETE");

export const createManageSquad = ({ event, ...data }) =>
  jsonRequest(`${manage}/events/${event}/squads`, "POST", data);

export const fetchManageSquad = slug => jsonRequest(`${manage}/squads/${slug}`);

export const updateManageSquad = ({ slug, ...data }) =>
  jsonRequest(`${manage}/squads/${slug}`, "PUT", data);

export const deleteManageSquad = slug =>
  jsonRequest(`${manage}/squads/${slug}`, "DELETE");

export const addSquadMember = ({ slug, ...data }) =>
  jsonRequest(`${manage}/squads/${slug}/members`, "POST", data);

export const pasteSquadNames = ({ slug, text }) =>
  jsonRequest(`${manage}/squads/${slug}/paste`, "POST", { text });

export const updateSquadMember = ({ id, ...data }) =>
  jsonRequest(`${manage}/members/${id}`, "PUT", data);

export const deleteSquadMember = id =>
  jsonRequest(`${manage}/members/${id}`, "DELETE");

export const importWfdfEvent = url =>
  jsonRequest(`${manage}/import`, "POST", { url });

export const searchManagePlayers = text =>
  jsonRequest(`${manage}/players?text=${encodeURIComponent(text)}`);

export const fetchCommittees = () => jsonRequest("/api/committees/");

export const fetchCommittee = slug => jsonRequest(`/api/committees/${slug}`);

export const saveCommittee = ({ slug, ...data }) =>
  slug
    ? jsonRequest(`/api/committees/${slug}`, "PUT", data)
    : jsonRequest("/api/committees/", "POST", data);

export const addCommitteeRole = ({ slug, ...data }) =>
  jsonRequest(`/api/committees/${slug}/roles`, "POST", data);

export const updateCommitteeRole = ({ id, ...data }) =>
  jsonRequest(`/api/committees/roles/${id}`, "PUT", data);

export const deleteCommitteeRole = id =>
  jsonRequest(`/api/committees/roles/${id}`, "DELETE");

export const fetchTicketCategories = ({ all = false } = {}) =>
  jsonRequest(`/api/ticket/categories${all ? "?all=true" : ""}`);

export const fetchComposeHelp = data =>
  jsonRequest("/api/ticket/assist/compose", "POST", data);

export const fetchAiEnabled = () => jsonRequest("/api/ai/enabled");

export const fetchAnnouncementCheck = data =>
  jsonRequest("/api/announcements/assist/check", "POST", data);

export const fetchTicketStats = () => jsonRequest("/api/ticket/stats");

export const chooseOnAIReply = (ticketId, choice) =>
  jsonRequest(`/api/ticket/${ticketId}/ai-reply/choice`, "POST", { choice });

export const rateAIReply = (ticketId, rating) =>
  jsonRequest(`/api/ticket/${ticketId}/ai-reply/rating`, "POST", { rating });

export const fetchActionKinds = () => jsonRequest("/api/ticket/actions/kinds");

export const lookupActionField = (kind, q, { event, team } = {}) => {
  const params = new URLSearchParams({ kind, q });
  if (event) params.set("event", event);
  if (team) params.set("team", team);
  return jsonRequest(`/api/ticket/actions/lookup?${params}`);
};

export const prepareTicketAction = (ticketId, body) =>
  jsonRequest(`/api/ticket/${ticketId}/actions`, "POST", body);

export const editTicketAction = (ticketId, actionId, params) =>
  jsonRequest(`/api/ticket/${ticketId}/actions/${actionId}`, "PUT", {
    params
  });

export const setTicketActionOptions = (ticketId, actionId, options) =>
  jsonRequest(`/api/ticket/${ticketId}/actions/${actionId}/options`, "PUT", {
    options
  });

export const runTicketAction = (ticketId, actionId, options) =>
  jsonRequest(`/api/ticket/${ticketId}/actions/${actionId}/run`, "POST", {
    options
  });

export const dismissTicketAction = (ticketId, actionId) =>
  jsonRequest(`/api/ticket/${ticketId}/actions/${actionId}/dismiss`, "POST");

export const answerTicketQuestion = (ticketId, questionId, answers) =>
  jsonRequest(
    `/api/ticket/${ticketId}/questions/${questionId}/answer`,
    "POST",
    { answers }
  );

export const askAIToPrepare = ticketId =>
  jsonRequest(`/api/ticket/${ticketId}/actions/ask-ai`, "POST");

export const addTicketCategory = name =>
  jsonRequest("/api/ticket/categories", "POST", { name });

export const updateTicketCategory = ({ key, ...data }) =>
  jsonRequest(`/api/ticket/categories/${key}`, "PUT", data);

export const fetchTicketRoutes = () => jsonRequest("/api/ticket/routes");

export const saveTicketRoute = ({ category, committees }) =>
  jsonRequest(`/api/ticket/routes/${category}`, "PUT", { committees });

export const setTicketAssignee = ({ ticketId, userId, assigned }) =>
  jsonRequest(
    `/api/ticket/${ticketId}/assignees/${userId}`,
    assigned ? "POST" : "DELETE"
  );

export const deleteCommittee = slug =>
  jsonRequest(`/api/committees/${slug}`, "DELETE");

// Announcement API functions
export const fetchAnnouncement = slug =>
  jsonRequest(`/api/announcements/${slug}`);

export const saveAnnouncement = ({ slug, ...data }) =>
  slug
    ? jsonRequest(`/api/announcements/${slug}`, "PUT", data)
    : jsonRequest("/api/announcements/", "POST", data);

export const deleteAnnouncement = slug =>
  jsonRequest(`/api/announcements/${slug}`, "DELETE");

// audience: "all" or "members" (staff), or "test" to send to yourself.
export const emailAnnouncement = ({ slug, audience }) =>
  audience === "test"
    ? jsonRequest(`/api/announcements/${slug}/email/test`, "POST")
    : jsonRequest(`/api/announcements/${slug}/email`, "POST", { audience });

// Multipart, so fetch can't report progress; resolves with the image's URL.
// Sends `fields` and the file as a form, reporting progress; resolves to the
// JSON answer. Only the Hub gets the CSRF token: Cloudinary refuses the header.
const uploadWithProgress = (url, fields, file, onProgress) =>
  new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", url);
    if (url.startsWith("/")) {
      request.setRequestHeader("X-CSRFToken", getCookie("csrftoken"));
    }
    request.upload.onprogress = e =>
      e.lengthComputable && onProgress(e.loaded / e.total);
    request.onerror = () => reject(new Error("Upload failed. Try again."));
    request.onload = () => {
      let body = null;
      try {
        body = JSON.parse(request.responseText);
      } catch {
        // The server's error page; the default message below covers it.
      }
      if (request.status < 300) return resolve(body);
      const message = body?.message || body?.detail || body?.error?.message;
      reject(new Error(message || "Upload failed."));
    };
    const form = new FormData();
    Object.entries(fields).forEach(([name, value]) => form.append(name, value));
    form.append("file", file);
    request.send(form);
  });

export const uploadAnnouncementImage = async (file, onProgress) =>
  (await uploadWithProgress("/api/announcements/images", {}, file, onProgress))
    .url;

// Too big for the Hub's machines: the Hub signs the upload and the browser
// sends it straight to Cloudinary.
export const uploadAnnouncementVideo = async (file, onProgress) => {
  const { url, fields } = await jsonRequest(
    "/api/announcements/videos",
    "POST"
  );
  return (await uploadWithProgress(url, fields, file, onProgress)).secure_url;
};

// Election API functions
export const createElection = async data => {
  const response = await fetch("/api/election/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const fetchElections = async () => {
  const response = await fetch("/api/election/", {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchElection = async electionId => {
  const response = await fetch(`/api/election/${electionId}/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const updateElection = async (electionId, data) => {
  const response = await fetch(`/api/election/${electionId}/`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const deleteElection = async electionId => {
  const response = await fetch(`/api/election/${electionId}/`, {
    method: "DELETE",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const createCandidate = async (electionId, data) => {
  const response = await fetch(`/api/election/${electionId}/candidates/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json();
};

export const fetchCandidates = async electionId => {
  const response = await fetch(`/api/election/${electionId}/candidates/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const getVoterVerification = async electionId => {
  const response = await fetch(`/api/election/${electionId}/verify/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json();
};

export const castRankedVote = async (electionId, data) => {
  const response = await fetch(`/api/election/${electionId}/vote/`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json();
};

export const fetchEligibleVoters = async electionId => {
  const response = await fetch(`/api/election/${electionId}/eligible-voters/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const importEligibleVoters = async (electionId, formData) => {
  const response = await fetch(`/api/election/${electionId}/eligible-voters/`, {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: formData
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const generateElectionResults = async electionId => {
  const response = await fetch(
    `/api/election/${electionId}/generate-results/`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json();
};

export const getElectionResults = async electionId => {
  const response = await fetch(`/api/election/${electionId}/results/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json();
};

export const getMyWards = async electionId => {
  const response = await fetch(`/api/election/${electionId}/my-wards/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const castRankedVoteForWard = async (electionId, wardId, data) => {
  const response = await fetch(
    `/api/election/${electionId}/vote-for-ward/?ward_id=${wardId}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify(data)
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json();
};

export const getElectionVoteCount = async electionId => {
  const response = await fetch(`/api/election/${electionId}/vote-count/`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const sendElectionNotification = async electionId => {
  const response = await fetch(
    `/api/election/${electionId}/send-notification/`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const getEmailWorkerStatus = async () => {
  const response = await fetch("/api/election/email-worker-status/", {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchSubscriptionStatus = async () => {
  // Same shape the API returns for a user with no subscription.
  if (!hasAuthHint()) {
    return { has_subscription: false, is_active: false };
  }
  const response = await fetch("/api/me/subscription", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

// Profile Picture API functions
export const uploadProfilePicture = async file => {
  const formData = new FormData();
  formData.append("profile_pic", file);

  const response = await fetch("/api/profile-pic", {
    method: "POST",
    headers: {
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: formData
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

// Service Request API functions
export const fetchServiceRequests = async () => {
  const response = await fetch("/api/service-requests/", {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

// Wrapped API functions
export const fetchWrappedData = async () => {
  const response = await fetch("/api/wrapped/", {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const fetchWrappedDataByYear = async year => {
  const response = await fetch(`/api/wrapped/${year}`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json"
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const createServiceRequest = async data => {
  const response = await fetch("/api/service-requests/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

// Forms ----------------------------------------------------------------------

export const fetchForms = async () => {
  const response = await fetch("/api/forms/", {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const fetchForm = async slug => {
  const response = await fetch(`/api/forms/${slug}`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const createForm = async data => {
  const response = await fetch("/api/forms/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const updateForm = async ({ slug, data }) => {
  const response = await fetch(`/api/forms/${slug}`, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(data)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const submitFormResponse = async ({ slug, answers }) => {
  const response = await fetch(`/api/forms/${slug}/responses`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ answers })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const responseData = await response.json();
  return responseData;
};

export const fetchFormResponses = async slug => {
  const response = await fetch(`/api/forms/${slug}/responses`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

const postFormRefund = async (url, reason) => {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ reason })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  return await response.json();
};

export const refundFormResponse = ({ slug, id, reason }) =>
  postFormRefund(`/api/forms/${slug}/responses/${id}/refund`, reason);

export const refundAllFormResponses = ({ slug, reason }) =>
  postFormRefund(`/api/forms/${slug}/refund-all`, reason);

export const downloadFormResponsesCsv = async slug => {
  const response = await fetch(`/api/forms/${slug}/responses/csv`, {
    method: "GET",
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${slug}-responses.csv`;
  a.click();
  URL.revokeObjectURL(url);
};

export const fetchMyFormResponses = async slug => {
  const response = await fetch(`/api/forms/${slug}/my-responses`, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    return [];
  }
  return await response.json();
};

// Tournament Agent API
export const fetchTournamentAgentHistory = async tournamentId => {
  const response = await fetch(
    `/api/tournament-agent/history?tournament_id=${tournamentId}`,
    {
      method: "GET",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const sendTournamentAgentMessage = async ({
  tournament_id,
  message
}) => {
  const response = await fetch("/api/tournament-agent/send_message", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify({ tournament_id, message })
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

/**
 * Consume a Server-Sent Events response body, invoking onEvent per frame.
 *
 * EventSource is not usable here: it is GET-only and cannot send the CSRF
 * header, so we read the fetch body and parse the frames ourselves.
 */
const consumeSSE = async (response, onEvent) => {
  if (!response.body) {
    throw new Error("Streaming is not supported by this browser");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatch = frame => {
    let name = "message";
    const dataLines = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith("event:")) name = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    }
    if (!dataLines.length) return;
    try {
      onEvent({ name, data: JSON.parse(dataLines.join("\n")) });
    } catch (e) {
      // A malformed frame should not tear down the rest of the turn.
    }
  };

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    // Frames are separated by a blank line; the tail may be a partial frame.
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    frames.forEach(dispatch);
  }
  // Flush: a multi-byte character split across the last two chunks is still
  // held inside the decoder, and player names and em dashes are full of them.
  buffer += decoder.decode();
  if (buffer.trim()) dispatch(buffer);
};

const streamAgentRequest = async (url, body, { signal, onEvent }) => {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body),
    signal
  });
  if (!response.ok) {
    // Failures before the turn starts are real status codes carrying one frame.
    let message = `Request failed (${response.status})`;
    try {
      const text = await response.text();
      const match = text.match(/data: (.+)/);
      if (match) message = JSON.parse(match[1]).message || message;
    } catch (e) {
      // fall through to the generic message
    }
    throw new Error(message);
  }
  await consumeSSE(response, onEvent);
};

export const streamTournamentAgentMessage = ({
  tournament_id,
  message,
  signal,
  onEvent
}) =>
  streamAgentRequest(
    "/api/tournament-agent/stream_message",
    { tournament_id, message },
    { signal, onEvent }
  );

export const streamTournamentAgentAnswer = ({
  questionId,
  body,
  signal,
  onEvent
}) =>
  streamAgentRequest(
    `/api/tournament-agent/questions/${questionId}/answer_stream`,
    body,
    { signal, onEvent }
  );

export const answerTournamentAgentQuestion = async (questionId, body) => {
  const response = await fetch(
    `/api/tournament-agent/questions/${questionId}/answer`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin",
      body: JSON.stringify(body)
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const confirmTournamentAgentProposal = async proposalId => {
  const response = await fetch(
    `/api/tournament-agent/proposals/${proposalId}/confirm`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const rejectTournamentAgentProposal = async proposalId => {
  const response = await fetch(
    `/api/tournament-agent/proposals/${proposalId}/reject`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const clearTournamentAgentHistory = async tournamentId => {
  const response = await fetch(
    `/api/tournament-agent/clear_history?tournament_id=${tournamentId}`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken")
      },
      credentials: "same-origin"
    }
  );
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

const setupRequest = async (path, json) => {
  const response = await fetch(`/api/payment-accounts/setup${path}`, {
    method: json === undefined ? "GET" : "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: json === undefined || json === null ? undefined : JSON.stringify(json)
  });
  if (!response.ok) throw await apiError(response);
  return await response.json();
};

export const fetchSetupInvite = token => setupRequest(`/invites/${token}`);
export const saveInviteKeys = (token, keys) =>
  setupRequest(`/invites/${token}/keys`, keys);
export const fetchSetupState = slug => setupRequest(`/${slug}`);
export const saveSetupKeys = (slug, keys) =>
  setupRequest(`/${slug}/keys`, keys);
export const makeWebhookSecret = slug =>
  setupRequest(`/${slug}/webhook-secret`, null);
export const startSetupCheck = slug => setupRequest(`/${slug}/checks`, null);
export const fetchSetupCheck = (slug, id) =>
  setupRequest(`/${slug}/checks/${id}`);
export const retrySetupRefund = (slug, id) =>
  setupRequest(`/${slug}/checks/${id}/refund`, null);

const paymentAccountParams = ({ event, status, q, page }) => {
  const params = new URLSearchParams();
  if (event) params.set("event", String(event));
  if (status) params.set("status", status);
  if (q) params.set("q", q);
  if (page > 1) params.set("page", String(page));
  return params;
};

export const fetchPaymentAccountTransactions = async ({ slug, ...filters }) => {
  const response = await fetch(
    `/api/payment-accounts/${slug}/transactions?${paymentAccountParams(
      filters
    )}`,
    { method: "GET", credentials: "same-origin" }
  );
  if (response.status === 404) throw new Error("not-found");
  if (!response.ok) throw await apiError(response);
  return await response.json();
};

const viewersRequest = async (slug, method, path = "", json) => {
  const response = await fetch(`/api/payment-accounts/${slug}/viewers${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: json === undefined ? undefined : JSON.stringify(json)
  });
  if (!response.ok) throw await apiError(response);
  return await response.json();
};

export const fetchPaymentViewers = slug => viewersRequest(slug, "GET");
export const addPaymentViewer = (slug, userId) =>
  viewersRequest(slug, "POST", "", { user_id: userId });
export const removePaymentViewer = (slug, userId) =>
  viewersRequest(slug, "DELETE", `/${userId}`);

export const paymentAccountCsvUrl = ({ slug, ...filters }) =>
  `/api/payment-accounts/${slug}/transactions.csv?${paymentAccountParams({
    ...filters,
    page: 1
  })}`;

const registrationBase = ({ eventSlug, teamSlug }) =>
  `/api/registration/${eventSlug}/team/${teamSlug}`;

// Every team registration call throws an Error carrying the HTTP status and
// the parsed body, so the page can tell a 409 quote change from a failure.
const registrationRequest = async (url, options = {}) => {
  const response = await fetch(url, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    ...options
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const body =
    response.status === 204 ? null : await response.json().catch(() => null);
  return body;
};

export const fetchRegistrationStatus = args =>
  registrationRequest(registrationBase(args), { method: "GET" });

// Without a role, someone already listed keeps theirs.
export const addRosterEntry = ({ playerId, role, ...args }) =>
  registrationRequest(`${registrationBase(args)}/roster`, {
    method: "POST",
    body: JSON.stringify({ player_id: playerId, ...(role && { role }) })
  });

export const fetchRosterCandidates = ({ text = "", page = 1, ...args }) =>
  registrationRequest(
    `${registrationBase(args)}/candidates?${new URLSearchParams({
      text,
      page
    })}`,
    { method: "GET" }
  );

export const setRosterRole = ({ playerId, role, ...args }) =>
  registrationRequest(`${registrationBase(args)}/roster/${playerId}/role`, {
    method: "PUT",
    body: JSON.stringify({ role })
  });

export const removeRosterEntry = ({ playerId, ...args }) =>
  registrationRequest(`${registrationBase(args)}/roster/${playerId}`, {
    method: "DELETE"
  });

export const swapRosterPlayer = ({ outId, inId, ...args }) =>
  registrationRequest(`${registrationBase(args)}/swap`, {
    method: "POST",
    body: JSON.stringify({ out_player_id: outId, in_player_id: inId })
  });

export const resendRosterInvite = ({ playerId, ...args }) =>
  registrationRequest(
    `${registrationBase(args)}/roster/${playerId}/resend-invite`,
    { method: "POST" }
  );

export const remindWaiver = ({ playerId, ...args }) =>
  registrationRequest(`${registrationBase(args)}/roster/${playerId}/remind`, {
    method: "POST"
  });

const guardianPath = playerId => `/api/players/${playerId}/guardian`;

export const fetchGuardian = playerId =>
  registrationRequest(guardianPath(playerId), { method: "GET" });

export const saveGuardian = (playerId, body) =>
  registrationRequest(guardianPath(playerId), {
    method: "PUT",
    body: JSON.stringify(body)
  });

export const resendGuardianLink = playerId =>
  registrationRequest(`${guardianPath(playerId)}/link`, { method: "POST" });

const guardianLinkPath = token => `/api/guardians/link/${token}`;

export const fetchGuardianLink = token =>
  registrationRequest(guardianLinkPath(token), { method: "GET" });

export const continueGuardianLink = token =>
  registrationRequest(guardianLinkPath(token), { method: "POST" });

// expectedIds and expectedAmount are what the page showed; the server
// answers 409 with who dropped out and the new total if either changed.
export const checkoutRoster = ({ expectedAmount, expectedIds, ...args }) =>
  registrationRequest(`${registrationBase(args)}/checkout`, {
    method: "POST",
    body: JSON.stringify({
      expected_amount: expectedAmount,
      expected_ids: expectedIds
    })
  });

export const fetchPlayerProfile = async slug => {
  const response = await fetch(`/api/player-profile/${slug}`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      XrCSRFToken: getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

export const teamProfileQueryKey = slug => ["team-profile", slug];

export const fetchTeamProfile = async slug => {
  const response = await fetch(`/api/team-profile/${slug}`, {
    method: "GET",
    headers: {
      "Content-Type": "application/json",
      XrCSRFToken: getCookie("csrftoken")
    },
    credentials: "same-origin"
  });

  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();

  return data;
};

const postTeamMerge = async (path, body) => {
  const response = await fetch(`/api/team-merge/${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const previewTeamMerge = teamIds =>
  postTeamMerge("preview", { team_ids: teamIds });

export const mergeTeams = ({ teamIds, keeperId, logoId, message }) =>
  postTeamMerge("", {
    team_ids: teamIds,
    keeper_id: keeperId,
    logo_id: logoId,
    message
  });

export const teamSuggestionsQueryKey = teamId => [
  "team-merge-suggestions",
  teamId ?? "all"
];

export const fetchTeamSuggestions = async teamId => {
  const url = teamId
    ? `/api/team-merge/suggestions?team_id=${teamId}`
    : "/api/team-merge/suggestions";
  const response = await fetch(url, {
    method: "GET",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin"
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json();
  return data;
};

export const markNotDuplicate = ({ teamId, otherId }) =>
  postTeamMerge("not-duplicates", { team_id: teamId, other_id: otherId });

const reminderRequest = async (url, method, body) => {
  const response = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken")
    },
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (!response.ok) {
    throw await apiError(response);
  }
  const data = await response.json().catch(() => null);
  return data;
};

export const fetchReminderPreferences = () =>
  reminderRequest("/api/reminders/preferences", "GET");

export const updateReminderPreference = ({ group, on }) =>
  reminderRequest("/api/reminders/preferences", "PUT", { group, on });

export const fetchUnsubscribe = token =>
  reminderRequest(
    `/api/reminders/unsubscribe?t=${encodeURIComponent(token)}`,
    "GET"
  );

export const unsubscribeReminders = ({ token, on }) =>
  reminderRequest("/api/reminders/unsubscribe", "POST", { token, on });

export const fetchTournamentReminders = tournamentId =>
  reminderRequest(`/api/reminders/tournaments/${tournamentId}`, "GET");

export const fetchEventEligibility = eventSlug =>
  reminderRequest(`/api/eligibility/${eventSlug}`, "GET");

export const fetchTeamEligibility = (eventSlug, teamSlug) =>
  reminderRequest(`/api/eligibility/${eventSlug}/team/${teamSlug}`, "GET");

export const updateTournamentReminders = ({ tournamentId, paused }) =>
  reminderRequest(`/api/reminders/tournaments/${tournamentId}`, "PUT", {
    paused
  });
