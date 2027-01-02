import { A } from "@solidjs/router";
import {
  createMutation,
  createQuery,
  useQueryClient
} from "@tanstack/solid-query";
import clsx from "clsx";
import {
  createEffect,
  createSignal,
  For,
  Match,
  onMount,
  Show,
  Suspense,
  Switch
} from "solid-js";
import { createStore, reconcile } from "solid-js/store";

// Aliased: this component has its own uploadError signal.
import { apiError } from "../../apiError";
import { shortDate } from "../../homeTones";
import {
  formatFixtures,
  parseFixtures,
  seedsError,
  suggestFixtures
} from "../../powerRating";
import {
  addMatchScore,
  correctMatchScore,
  createBracket,
  createCrossPool,
  createField,
  createMatch,
  createPool,
  createPositionPool,
  createSwissRound,
  deleteField,
  deleteMatch,
  drawTournamentSeeding,
  fetchBrackets,
  fetchCrossPool,
  fetchFieldsByTournamentId,
  fetchMatches,
  fetchPools,
  fetchPositionPools,
  fetchSwissRounds,
  fetchTeams,
  fetchTournaments,
  generateTournamentFixtures,
  rerunSwissRound,
  setTournamentSeeded,
  startTournament,
  updateField,
  updateMatch,
  updateSeeding
} from "../../queries";
import ScheduleSkeleton from "../../skeletons/Schedule";
import { useStore } from "../../store";
import { uploadError as checkUpload } from "../../uploads";
import {
  canManageTournaments,
  errorText,
  filterManageableTournaments,
  getCookie,
  isoDay,
  parseLocalDate
} from "../../utils";
import Error from "../alerts/Error";
import MatchHeader from "../match/MatchHeader";
import Modal from "../Modal";
import PartnersPanel from "../partners/PartnersPanel";
import TournamentReminders from "../reminders/TournamentReminders";
import CreateTournamentForm from "../tournament/CreateTournamentForm";
import ReorderTeams from "../tournament/ReorderTeams";
import RulesMarkdownEditor from "../tournament/RulesMarkdownEditor";
import ScheduleTable from "../tournament/ScheduleTable";
import UpdateSpiritScoreForm from "../tournament/UpdateSpiritScoreForm";
import CreatedFields from "./CreatedFields";
import CreateFieldForm from "./CreateFieldForm";
import DryRun from "./DryRun";
import MatchVideos from "./MatchVideos";
import { sortByName } from "./seedOrder.mjs";
import TournamentDirectors from "./TournamentDirectors";
import UnmatchedVideos from "./UnmatchedVideos";

function getMatchCsvLabel(match) {
  if (match.pool || match.position_pool) {
    return match.name;
  }
  if (match.cross_pool) {
    return `CP ${match.placeholder_seed_1} vs ${match.placeholder_seed_2}`;
  }
  if (match.swiss_round) {
    const m = match.name?.match(/Swiss ([A-Z]+) R(\d+) M(\d+)/);
    return m ? `SW ${m[1]} - ${m[2]} M${m[3]}` : match.name;
  }
  if (match.bracket) {
    return `${match.placeholder_seed_1} vs ${match.placeholder_seed_2}`;
  }
  return match.name;
}

// A match as a director tells it apart: stage label, IST time (stored as UTC) and field.
function videoMatchName(match) {
  const when = match.time
    ? new Date(match.time).toLocaleString("en-GB", {
        day: "numeric",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "UTC"
      })
    : "not scheduled";
  const where = match.field ? `, ${match.field.name}` : "";
  return `${getMatchCsvLabel(match)} (${when}${where}) #${match.id}`;
}

function downloadScheduleCsv(matches, fields, tournamentName) {
  const sortedFields = [...fields].sort((a, b) => a.name.localeCompare(b.name));
  const fieldNames = sortedFields.map(f => f.name);

  // Split into scheduled and unscheduled
  const scheduled = [];
  const unscheduled = [];
  for (const match of matches) {
    if (match.time && match.field) {
      scheduled.push(match);
    } else {
      unscheduled.push(match);
    }
  }

  // Group scheduled matches by time slot: "date|startISO|endISO" → { fieldId → match }
  const timeSlots = new Map();
  for (const match of scheduled) {
    const start = new Date(Date.parse(match.time));
    const end = new Date(start.getTime() + (match.duration_mins || 75) * 60000);
    const key = start.toISOString() + "|" + end.toISOString();
    if (!timeSlots.has(key)) {
      timeSlots.set(key, { start, end, fields: {} });
    }
    timeSlots.get(key).fields[match.field.id] = match;
  }

  // Sort time slots chronologically
  const sortedSlots = [...timeSlots.values()].sort((a, b) => a.start - b.start);

  // Build CSV
  const headers = [
    "Date",
    "Start Time",
    "End Time",
    ...fieldNames,
    "Not Placed Matches"
  ];
  const rows = [headers.join(",")];

  const pad = n => String(n).padStart(2, "0");
  const formatDate = d =>
    `${pad(d.getUTCDate())}/${pad(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}`;
  const formatTime = d =>
    `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(
      d.getUTCSeconds()
    )}`;

  const unplacedCopy = [...unscheduled];

  for (const slot of sortedSlots) {
    const cells = [
      formatDate(slot.start),
      formatTime(slot.start),
      formatTime(slot.end)
    ];
    for (const field of sortedFields) {
      const match = slot.fields[field.id];
      cells.push(match ? getMatchCsvLabel(match) : "");
    }
    // Pop one unplaced match into last column
    cells.push(
      unplacedCopy.length > 0 ? getMatchCsvLabel(unplacedCopy.shift()) : ""
    );
    rows.push(cells.join(","));
  }

  // Remaining unplaced matches
  while (unplacedCopy.length > 0) {
    const emptyCols = Array(3 + sortedFields.length).fill("");
    emptyCols.push(getMatchCsvLabel(unplacedCopy.shift()));
    rows.push(emptyCols.join(","));
  }

  const csv = rows.join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${tournamentName || "tournament"}-schedule.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

const SpiritModal = props => {
  let dialog;
  return (
    <>
      <button
        type="button"
        onClick={() => dialog.showModal()}
        class="block min-h-[44px] rounded-lg bg-blue-700 px-5 py-2.5 text-center text-sm font-medium text-white hover:bg-blue-800 focus:outline-none focus:ring-4 focus:ring-blue-300 dark:bg-blue-600 dark:hover:bg-blue-700 dark:focus:ring-blue-800"
      >
        Add Spirit Score
      </button>
      <Modal
        ref={el => (dialog = el)}
        fullWidth
        flush
        title={<span class="font-semibold">Add Spirit Score</span>}
      >
        <UpdateSpiritScoreForm
          match={props.match}
          tournament={props.tournament}
        />
      </Modal>
    </>
  );
};

const TournamentManager = props => {
  const queryClient = useQueryClient();
  let rulesDialog;
  const [store] = useStore();
  const [selectedTournament, setSelectedTournament] = createSignal();
  const [selectedTournamentID, setSelectedTournamentID] = createSignal(
    props.tournamentId || 0
  );
  const [teams, setTeams] = createSignal([]);
  const [teamsMap, setTeamsMap] = createSignal({});
  const [enteredPoolName, setEnteredPoolName] = createSignal("");
  const [enteredSeedingList, setEnteredSeedingList] = createSignal("[]");
  const [enteredPoolRanking, setEnteredPoolRanking] = createSignal("WIN");
  const [enteredPoolFixtures, setEnteredPoolFixtures] = createSignal("");
  const [enteredGamesPerTeam, setEnteredGamesPerTeam] = createSignal("5");
  const poolFixtures = () => parseFixtures(enteredPoolFixtures());
  const [suggestError, setSuggestError] = createSignal("");
  const suggestPoolFixtures = () => {
    let seeds;
    try {
      seeds = JSON.parse(enteredSeedingList());
    } catch {
      seeds = null;
    }
    const games = parseInt(enteredGamesPerTeam());
    const seedsProblem = seedsError(seeds);
    if (seedsProblem) return setSuggestError(seedsProblem);
    if (!(games >= 2)) {
      return setSuggestError("Suggestions need at least 2 games per team.");
    }
    setSuggestError("");
    setEnteredPoolFixtures(formatFixtures(suggestFixtures(seeds, games)));
  };
  const [enteredSwissName, setEnteredSwissName] = createSignal("");
  const [enteredSwissSeedings, setEnteredSwissSeedings] = createSignal("[]");
  const [enteredSwissNumRounds, setEnteredSwissNumRounds] = createSignal("3");
  const [enteredBracketName, setEnteredBracketName] = createSignal("1-8");
  const [enteredPositionPoolName, setEnteredPositionPoolName] =
    createSignal("");
  const [enteredPositionPoolSeedingList, setEnteredPositionPoolSeedingList] =
    createSignal("[]");
  const [flash, setFlash] = createSignal(-1);
  const [actionError, setActionError] = createSignal(null);
  // Every action here reports a refusal the same way, cleared by the next one.
  const reportsErrors = {
    onMutate: () => setActionError(null),
    onError: setActionError
  };
  const [matchFields, setMatchFields] = createStore();
  const [matchScoreFields, setMatchStoreFields] = createStore();
  const [matchDayTimeFieldMap, setMatchDayTimeFieldMap] = createStore({});
  const [dayFieldMap, setDayFieldMap] = createStore({});
  const [datesList, setDatesList] = createSignal([]);
  const [timesList, setTimesList] = createSignal([]);
  const [updateMatchFields, setUpdateMatchFields] = createStore();
  const [isStandingsEdited, setIsStandingsEdited] = createSignal(false);
  const [addMatchStatus, setAddMatchStatus] = createSignal();
  const durationList = [45, 60, 75, 90, 100];
  const [scheduleFile, setScheduleFile] = createSignal(null);
  const [uploadError, setUploadError] = createSignal("");

  // Classic only lets staff set up a tournament once it is Scheduling.
  const canEditSetup = () => selectedTournament()?.status === "SCH";

  onMount(() => {
    const dt = new Date(1970, 0, 1, 6, 0);
    let newTimesList = [];
    while (dt.getHours() < 22) {
      newTimesList.push(
        dt.toLocaleTimeString("en-US", { hour: "numeric", minute: "numeric" })
      );
      dt.setMinutes(dt.getMinutes() + 5);
    }
    setTimesList(newTimesList);
  });

  createEffect(() => {
    if (props.tournamentId) setSelectedTournamentID(props.tournamentId);
  });

  createEffect(() => {
    if (tournamentsQuery.status === "success") {
      const tournament = tournamentsQuery.data?.filter(
        t => t.id === selectedTournamentID()
      )[0];
      setSelectedTournament(tournament);
      const seeding = tournament?.initial_seeding;

      if (seeding) {
        setTeams(Object.values(seeding));
      }

      // Days as "YYYY-MM-DD", saved exactly as picked.
      let newDatesList = [];
      for (
        let d = parseLocalDate(tournament?.event?.start_date);
        d <= parseLocalDate(tournament?.event?.end_date);
        d.setDate(d.getDate() + 1)
      ) {
        newDatesList.push(isoDay(d));
      }
      setDatesList(newDatesList);
    }
  });

  createEffect(() => {
    if (teamsQuery.status === "success") {
      let newTeamsMap = {};
      teamsQuery.data.map(team => {
        newTeamsMap[team.id] = team.name;
      });
      setTeamsMap(newTeamsMap);
    }
  });

  const mapFieldIdToField = fields => {
    let newFieldsMap = {};
    fields?.map(field => {
      newFieldsMap[field.id] = field;
    });
    return newFieldsMap;
  };

  createEffect(() => {
    if (matchesQuery.status === "success" && !matchesQuery.data?.message) {
      setMatchDayTimeFieldMap(reconcile({}));
      setDayFieldMap(reconcile({}));
      matchesQuery.data?.map(match => {
        if (match.time && match.field) {
          const day = new Date(Date.parse(match.time)).toLocaleDateString(
            "en-US",
            {
              year: "numeric",
              month: "short",
              day: "numeric",
              timeZone: "UTC"
            }
          );
          const startTime = new Date(Date.parse(match.time));
          const endTime = new Date(
            startTime.getTime() + match.duration_mins * 60000
          );
          setMatchDayTimeFieldMap(day, {});
          setMatchDayTimeFieldMap(day, startTime, {});
          setMatchDayTimeFieldMap(day, startTime, endTime, {});
          setMatchDayTimeFieldMap(
            day,
            startTime,
            endTime,
            match.field?.id,
            match
          );

          setDayFieldMap(day, {});
          setDayFieldMap(day, match.field?.id, true);
        }
      });
    }
  });

  const teamsQuery = createQuery(() => ["teams"], fetchTeams);
  const tournamentsQuery = createQuery(() => ["tournaments"], fetchTournaments);
  const manageableTournaments = () =>
    filterManageableTournaments(tournamentsQuery.data, store?.data);

  const fieldsQuery = createQuery(
    () => ["fields", selectedTournamentID()],
    () => fetchFieldsByTournamentId(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );

  const poolsQuery = createQuery(
    () => ["pools", selectedTournamentID()],
    () => fetchPools(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );
  const crossPoolQuery = createQuery(
    () => ["cross-pool", selectedTournamentID()],
    () => fetchCrossPool(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );
  const bracketQuery = createQuery(
    () => ["brackets", selectedTournamentID()],
    () => fetchBrackets(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );
  const postionPoolsQuery = createQuery(
    () => ["position-pools", selectedTournamentID()],
    () => fetchPositionPools(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );
  const swissRoundsQuery = createQuery(
    () => ["swiss-rounds", selectedTournamentID()],
    () => fetchSwissRounds(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );
  const matchesQuery = createQuery(
    () => ["matches", selectedTournamentID()],
    () => fetchMatches(selectedTournamentID()),
    {
      get enabled() {
        return selectedTournamentID() !== 0;
      }
    }
  );

  const updateSeedingMutation = createMutation({
    mutationFn: updateSeeding,
    ...reportsErrors,
    // Returned, so the save counts as busy until the saved order is back:
    // the refetch replaces the list, and would wipe a move made before it lands.
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["tournament-cards"] });
      return queryClient.invalidateQueries({ queryKey: ["tournaments"] });
    }
  });

  const [confirmingSeeding, setConfirmingSeeding] = createSignal(null);
  const [seedingError, setSeedingError] = createSignal("");
  const [seedingSaved, setSeedingSaved] = createSignal("");
  const isSeeded = () => selectedTournament()?.seeded !== false;
  const seedingSaveLabel = () =>
    isSeeded() ? "Update Seeding" : "Save draw order";
  const seedingLocked = () =>
    ["LIV", "COM"].includes(selectedTournament()?.status);
  // From the cache, so it never depends on when the effect above has caught up.
  const showSavedOrder = () =>
    setTeams(
      Object.values(
        queryClient
          .getQueryData(["tournaments"])
          ?.find(t => t.id === selectedTournamentID())?.initial_seeding ?? {}
      )
    );
  // Only when focus was dropped (a disabled or removed button): never pull it back
  // from wherever the director has since moved it.
  const focusSeedingControl = kind =>
    setTimeout(() => {
      if (document.activeElement && document.activeElement !== document.body)
        return;
      document.getElementById(`seeding-${kind}`)?.focus();
    });
  // Cleared first, so a message that repeats is announced again.
  const announceSeeding = message => {
    setSeedingSaved("");
    setTimeout(() => setSeedingSaved(message));
  };
  const seedingChangeMutation = createMutation({
    mutationFn: ({ kind, id }) =>
      kind === "redraw"
        ? drawTournamentSeeding({ id })
        : setTournamentSeeded({ id, seeded: kind === "seeded" }),
    // Awaited, so it stays busy until the new order is back (as Save does).
    onSuccess: async (_, { kind, id }) => {
      ["tournament-cards", "pools", "swiss-rounds"].forEach(key =>
        queryClient.invalidateQueries({ queryKey: [key] })
      );
      await queryClient.invalidateQueries({ queryKey: ["tournaments"] });
      // The director may have picked another event while this one saved.
      if (id !== selectedTournamentID()) return;
      setConfirmingSeeding(null);
      if (queryClient.getQueryState(["tournaments"])?.status === "error") {
        // Saved, but the list on screen is the old one: say so, not "done".
        setSeedingError(
          "Saved, but the new order couldn't load. Reload the page to see it."
        );
        focusSeedingControl(kind);
        return;
      }
      // A draw can land on the saved order, which leaves the query data as it was,
      // so the list is not reset on its own: drop the discarded edits here.
      showSavedOrder();
      setSeedingError("");
      setIsStandingsEdited(false);
      announceSeeding(
        {
          redraw: "Order redrawn.",
          seeded: "Seeded. The order stays as the seeding.",
          unseeded: "Unseeded. The order stays as the draw order."
        }[kind]
      );
      focusSeedingControl(kind);
    },
    onError: (error, { kind, id }) => {
      if (id !== selectedTournamentID()) return;
      setSeedingError(error.message);
      // The button clicked was disabled while it saved, which dropped focus.
      focusSeedingControl(confirmingSeeding() ? "confirm" : kind);
    }
  });
  // A switch asks only because of unsaved edits; once they are saved or gone, stop asking.
  createEffect(() => {
    if (
      !isStandingsEdited() &&
      ["seeded", "unseeded"].includes(confirmingSeeding())
    )
      setConfirmingSeeding(null);
  });
  // One seeding request at a time: each one's refetch would undo the other's edits.
  const seedingBusy = () =>
    updateSeedingMutation.isLoading || seedingChangeMutation.isLoading;
  const askSeeding = kind => {
    setSeedingError("");
    // Switching keeps the saved order, so it asks only when unsaved edits would go.
    if (isStandingsEdited()) {
      setConfirmingSeeding(kind);
    } else {
      // Closes an open Redraw confirm, so Enter after a failed switch can't redraw.
      setConfirmingSeeding(null);
      seedingChangeMutation.mutate({ kind, id: selectedTournamentID() });
    }
  };

  const createFieldMutation = createMutation({
    mutationFn: createField,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["fields", selectedTournamentID()]
      });
    }
  });

  const updateFieldMutation = createMutation({
    mutationFn: updateField,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["fields", selectedTournamentID()]
      });
    }
  });

  const deleteFieldMutation = createMutation({
    mutationFn: deleteField,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["fields", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const createPoolMutation = createMutation({
    mutationFn: createPool,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["pools", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const createSwissRoundMutation = createMutation({
    mutationFn: createSwissRound,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["swiss-rounds", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const rerunSwissRoundMutation = createMutation({
    mutationFn: rerunSwissRound,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["swiss-rounds", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const createCrossPoolMutation = createMutation({
    mutationFn: createCrossPool,
    ...reportsErrors,
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ["cross-pool", selectedTournamentID()]
      })
  });

  const createBracketMutation = createMutation({
    mutationFn: createBracket,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["brackets", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const createPositionPoolMutation = createMutation({
    mutationFn: createPositionPool,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["position-pools", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const createMatchMutation = createMutation({
    mutationFn: createMatch,
    // A reply can land after staff switch tournament: it belongs to the old one.
    onSuccess: (_, { tournament_id }) => {
      queryClient.invalidateQueries({ queryKey: ["matches", tournament_id] });
      if (tournament_id === selectedTournamentID()) {
        setAddMatchStatus("Successfully created the match!");
      }
    },
    onError: (e, { tournament_id }) => {
      if (tournament_id === selectedTournamentID()) {
        setAddMatchStatus(errorText(e));
      }
    }
  });

  const updateMatchMutation = createMutation({
    mutationFn: updateMatch,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const startTournamentMutation = createMutation({
    mutationFn: startTournament,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["tournaments"]
      });
      queryClient.invalidateQueries({ queryKey: ["tournament-cards"] });
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const generateTournamentFixturesMutation = createMutation({
    mutationFn: generateTournamentFixtures,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  const addMatchScoreMutation = createMutation({
    mutationFn: addMatchScore,
    ...reportsErrors,
    onSuccess: () => {
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
    }
  });

  // Re-ranks the Power Ranking, and the brackets' first games follow it.
  const correctScoreMutation = createMutation({
    mutationFn: correctMatchScore,
    ...reportsErrors,
    // Only on success: after an error, the TD's typed score stays to retry.
    onSuccess: (_, { match_id }) => {
      setCorrections(match_id, undefined);
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      });
      queryClient.invalidateQueries({
        queryKey: ["pools", selectedTournamentID()]
      });
    }
  });
  const [corrections, setCorrections] = createStore({});
  // Only until a placement game starts: the server refuses after that.
  const canCorrect = match =>
    match.pool &&
    poolsQuery.data?.find?.(p => p.id === match.pool.id)?.ranking === "PWR" &&
    !matchesQuery.data?.some?.(
      m =>
        (m.bracket || m.cross_pool || m.position_pool) &&
        (m.status === "COM" ||
          m.score_team_1 > 0 ||
          m.score_team_2 > 0 ||
          m.suggested_score_team_1 != null ||
          m.suggested_score_team_2 != null ||
          m.stats)
    );

  const deleteMatchMutation = createMutation({
    mutationFn: deleteMatch,
    ...reportsErrors,
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ["matches", selectedTournamentID()]
      })
  });

  const uploadScheduleMutation = createMutation({
    mutationFn: async ({ tournament_id, file }) => {
      const formData = new FormData();
      formData.append("schedule_file", file);

      const response = await fetch(
        `/api/tournament/${tournament_id}/update-schedule`,
        {
          method: "POST",
          headers: {
            "X-CSRFToken": getCookie("csrftoken")
          },
          body: formData
        }
      );

      if (!response.ok) throw await apiError(response);
      return response.json();
    },
    onSuccess: () => {
      setFlash({ message: "Schedule updated successfully", type: "success" });
      setScheduleFile(null);
      queryClient.invalidateQueries(["matches", selectedTournamentID()]);
    },
    onError: error => {
      setUploadError(errorText(error));
      setFlash({ message: errorText(error), type: "error" });
    }
  });

  const convertTime12to24 = time12h => {
    const [time, modifier] = time12h.split(" ");

    let [hours, minutes] = time.split(":");

    if (hours === "12") {
      hours = "00";
    }

    if (modifier === "PM") {
      hours = parseInt(hours, 10) + 12;
    }

    return `${hours}:${minutes}`;
  };

  return (
    <Show
      when={canManageTournaments(store?.data)}
      fallback={<p>Not Authorised!</p>}
    >
      <Show when={store?.data?.is_staff}>
        <div>
          <h1 class="text-center text-2xl font-bold text-blue-500">
            New Tournament
          </h1>
          <CreateTournamentForm />
          {/* <CreateTournamentFromEventForm />  // Can be added only when needed  */}
        </div>
        <hr class="my-8 h-px border-0 bg-gray-200 dark:bg-gray-700" />
      </Show>
      <div>
        <h1 class="mb-5 text-center text-2xl font-bold text-blue-500">
          Existing Tournaments
        </h1>
        <select
          id="tournaments"
          value={selectedTournamentID()}
          onChange={e => {
            const id = parseInt(e.target.value);
            setSelectedTournamentID(id);
            setIsStandingsEdited(false);
            setConfirmingSeeding(null);
            setSeedingError("");
            setSeedingSaved("");
            setMatchFields(reconcile({}));
            setAddMatchStatus("");
            props.onTournamentSelected?.(id || null);
          }}
          class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500"
        >
          <option value={0}>
            {tournamentsQuery.isLoading
              ? "Loading tournaments..."
              : "Choose a tournament"}
          </option>
          <For each={manageableTournaments()}>
            {t => <option value={t.id}>{t.event.title}</option>}
          </For>
        </select>
        <Show when={tournamentsQuery.isError}>
          <Error
            error={tournamentsQuery.error}
            onRetry={() => tournamentsQuery.refetch()}
          />
        </Show>

        <Show when={selectedTournamentID() > 0 && selectedTournament()}>
          <Show when={store?.data?.is_staff}>
            <TournamentDirectors tournamentId={selectedTournamentID()} />
          </Show>
          <PartnersPanel tournamentId={selectedTournamentID()} />
          <TournamentReminders tournamentId={selectedTournamentID()} />
          <A
            href={`/tournament/${selectedTournament().event.slug}/eligibility`}
            class="my-4 flex min-h-[44px] items-center justify-between gap-3 rounded-2xl border border-gray-200 bg-white px-4 py-3 hover:bg-gray-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-field-indigo-500/30 dark:border-gray-700 dark:bg-gray-900 dark:hover:bg-gray-800"
          >
            <span>
              <span class="block font-display font-bold text-gray-900 dark:text-white">
                Ready to play
              </span>
              <span class="block text-sm text-gray-600 dark:text-gray-400">
                Check every team&apos;s players before the first match
              </span>
            </span>
            <span aria-hidden="true" class="text-field-indigo-500">
              →
            </span>
          </A>
          <div class="relative my-5 overflow-x-auto p-1">
            <div class="mb-4 flex flex-wrap items-center gap-x-6 gap-y-3">
              <h2 class="text-xl font-bold text-blue-500">Seeding</h2>
              <div
                role="group"
                aria-label="Seeding mode"
                class="inline-flex rounded-lg border border-gray-300 dark:border-gray-600"
              >
                <For
                  each={[
                    ["seeded", "Seeded"],
                    ["unseeded", "Unseeded"]
                  ]}
                >
                  {([kind, label], index) => (
                    <button
                      type="button"
                      id={`seeding-${kind}`}
                      aria-pressed={isSeeded() === (kind === "seeded")}
                      aria-describedby={
                        seedingLocked() ? "seeding-locked" : "seeding-mode-hint"
                      }
                      disabled={seedingLocked() || seedingBusy()}
                      onClick={() =>
                        isSeeded() !== (kind === "seeded") && askSeeding(kind)
                      }
                      class={clsx(
                        "min-h-[44px] px-4 py-2 text-sm font-medium focus:z-10 focus:outline-none focus:ring-4 focus:ring-blue-300 disabled:cursor-not-allowed disabled:opacity-60 dark:focus:ring-blue-800",
                        index() === 0 ? "rounded-l-lg" : "rounded-r-lg",
                        isSeeded() === (kind === "seeded")
                          ? "bg-blue-700 text-white dark:bg-blue-600"
                          : "bg-white text-gray-900 hover:bg-gray-100 dark:bg-gray-800 dark:text-gray-300 dark:hover:bg-gray-700",
                        confirmingSeeding() === kind &&
                          !seedingLocked() &&
                          "ring-2 ring-yellow-400"
                      )}
                    >
                      {label}
                    </button>
                  )}
                </For>
              </div>
            </div>
            <Show when={!seedingLocked()}>
              <p
                id="seeding-mode-hint"
                class="-mt-2 mb-4 text-sm text-gray-600"
              >
                Switching between seeded and unseeded keeps the saved order.
              </p>
            </Show>
            {/* Mounted empty, so a screen reader announces it when it fills. */}
            <p id="seeding-status" role="status" class="sr-only">
              {isStandingsEdited()
                ? canEditSetup()
                  ? `Not saved yet. Use ${seedingSaveLabel()} to keep it.`
                  : ""
                : seedingSaved()}
            </p>
            <Show when={seedingLocked()}>
              <p
                id="seeding-locked"
                class="mb-4 text-sm text-gray-600 dark:text-gray-400"
              >
                Seeding is locked once the tournament is live.
              </p>
            </Show>
            {/* Keyed: a confirm that changes kind remounts, so it takes focus again. */}
            <Show when={!seedingLocked() && confirmingSeeding()} keyed>
              <div
                class="mb-4 rounded-lg bg-yellow-50 p-4 text-sm text-yellow-900 dark:bg-gray-800 dark:text-yellow-300"
                role="group"
                aria-label={
                  confirmingSeeding() === "redraw"
                    ? "Confirm redraw"
                    : "Confirm switch"
                }
              >
                <p id="seeding-confirm-text" class="mb-3">
                  <Show when={isStandingsEdited()}>
                    <strong>Your unsaved changes will be lost.</strong>{" "}
                  </Show>
                  <Show
                    when={confirmingSeeding() === "redraw"}
                    fallback="Switching keeps the last saved order."
                  >
                    Replaces the current order with a random draw. Pools and
                    Swiss groups are refilled.
                  </Show>
                </p>
                <button
                  type="button"
                  id="seeding-confirm"
                  aria-describedby="seeding-confirm-text"
                  ref={el => setTimeout(() => el.focus())}
                  disabled={seedingBusy()}
                  onClick={() =>
                    seedingChangeMutation.mutate({
                      kind: confirmingSeeding(),
                      id: selectedTournamentID()
                    })
                  }
                  class="mr-2 min-h-[44px] rounded-lg bg-red-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-red-800 focus:outline-none focus:ring-4 focus:ring-red-300 disabled:bg-gray-400 dark:bg-red-600 dark:hover:bg-red-700 dark:focus:ring-red-800"
                >
                  {confirmingSeeding() === "redraw"
                    ? seedingChangeMutation.isLoading
                      ? "Drawing…"
                      : "Redraw"
                    : seedingChangeMutation.isLoading
                      ? "Switching…"
                      : "Switch anyway"}
                </button>
                <button
                  type="button"
                  id="seeding-cancel"
                  disabled={seedingBusy()}
                  onClick={() => {
                    const kind = confirmingSeeding();
                    setConfirmingSeeding(null);
                    setSeedingError("");
                    focusSeedingControl(kind);
                  }}
                  class="min-h-[44px] rounded-lg border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-900 hover:bg-gray-100 focus:outline-none focus:ring-4 focus:ring-gray-200 dark:border-gray-600 dark:bg-gray-800 dark:text-white dark:hover:bg-gray-700 dark:focus:ring-gray-700"
                >
                  Cancel
                </button>
              </div>
            </Show>
            <Show when={seedingError()}>
              <div
                class="mb-4 rounded-lg bg-red-50 p-4 text-sm text-red-800 dark:bg-gray-800 dark:text-red-400"
                role="alert"
              >
                {seedingError()}
              </div>
            </Show>
            <Switch>
              <Match when={canEditSetup()}>
                <div id="seeding-order" class="w-full md:w-1/2">
                  <Show when={!isSeeded()}>
                    <h3
                      id="seeding-order-heading"
                      class="text-sm font-semibold text-gray-900"
                    >
                      Draw order
                    </h3>
                    <p class="mb-2 text-sm text-gray-600">
                      Only staff see this order. The public sees teams A–Z until
                      the first score is in.
                    </p>
                  </Show>
                  <ReorderTeams
                    teams={teams()}
                    updateTeamSeeding={setTeams}
                    teamsMap={teamsMap()}
                    disabled={seedingBusy()}
                    setIsStandingsEdited={setIsStandingsEdited}
                  />
                  <Show when={isStandingsEdited()}>
                    <div class="mb-4 flex flex-wrap items-center gap-3 rounded-lg bg-yellow-50 p-4 text-sm text-yellow-900">
                      <p
                        id="seeding-unsaved"
                        class="min-w-[14rem] flex-1"
                        aria-hidden="true"
                      >
                        Not saved yet. Use <strong>{seedingSaveLabel()}</strong>{" "}
                        to keep it.
                      </p>
                      <button
                        type="button"
                        id="seeding-discard"
                        disabled={seedingBusy()}
                        onClick={() => {
                          showSavedOrder();
                          setIsStandingsEdited(false);
                          announceSeeding("Changes discarded.");
                          // The button goes with the note; keep focus in the list's controls.
                          setTimeout(() =>
                            document.getElementById("seeding-sort")?.focus()
                          );
                        }}
                        class="min-h-[44px] rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm font-medium text-gray-900 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        Discard changes
                      </button>
                    </div>
                  </Show>
                </div>
              </Match>
              <Match when={selectedTournament()?.status !== "DFT"}>
                <Show when={!isSeeded()}>
                  <p class="mb-2 text-sm text-gray-600 dark:text-gray-400">
                    Only staff see this order. The public sees teams A–Z until
                    the first score is in.
                  </p>
                </Show>
                <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
                  <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
                    <tr>
                      <th scope="col" class="px-6 py-3">
                        {isSeeded() ? "Seeding" : "Draw order"}
                      </th>
                      <th scope="col" class="px-6 py-3">
                        Team Name
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    <For each={teams()}>
                      {(id, seed) => (
                        <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-800">
                          <th
                            scope="row"
                            class="whitespace-nowrap px-6 py-4 font-medium text-gray-900 dark:text-white"
                          >
                            {seed() + 1}
                          </th>
                          <td class="px-6 py-4">{teamsMap()[id]}</td>
                        </tr>
                      )}
                    </For>
                  </tbody>
                </table>
              </Match>
            </Switch>

            <Show when={canEditSetup()}>
              <button
                type="button"
                id="seeding-sort"
                onClick={() => {
                  const sorted = sortByName(teams(), teamsMap());
                  if (sorted.some((id, index) => id !== teams()[index])) {
                    setTeams(sorted);
                    setIsStandingsEdited(true);
                  }
                }}
                disabled={seedingBusy()}
                class="my-2 mb-2 mr-2 min-h-[44px] rounded-lg border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-900 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
              >
                Sort A–Z
              </button>
            </Show>
            <Show when={!isSeeded()}>
              <button
                type="button"
                id="seeding-redraw"
                onClick={() => {
                  setSeedingError("");
                  setConfirmingSeeding("redraw");
                }}
                disabled={seedingLocked() || seedingBusy()}
                aria-describedby={
                  seedingLocked() ? "seeding-locked" : undefined
                }
                class="my-2 mb-2 mr-2 min-h-[44px] rounded-lg border border-gray-300 bg-white px-5 py-2.5 text-sm font-medium text-gray-900 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
              >
                Redraw
              </button>
            </Show>
            <Show when={canEditSetup()}>
              <button
                type="button"
                id="seeding-save"
                onClick={() => {
                  const id = selectedTournamentID();
                  updateSeedingMutation.mutate(
                    { id, teamSeeding: teams() },
                    {
                      onSuccess: () => {
                        // The director may have picked another event meanwhile.
                        if (id !== selectedTournamentID()) return;
                        setIsStandingsEdited(false);
                        setSeedingError("");
                        announceSeeding(
                          isSeeded() ? "Seeding saved." : "Draw order saved."
                        );
                      },
                      // Disabled while it saved, which dropped keyboard focus.
                      onSettled: () =>
                        id === selectedTournamentID() &&
                        focusSeedingControl("save")
                    }
                  );
                }}
                disabled={!canEditSetup() || seedingBusy()}
                class="my-2 mb-2 mr-2 min-h-[44px] rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2 disabled:bg-gray-400"
              >
                <Show
                  when={updateSeedingMutation.isLoading}
                  fallback={seedingSaveLabel()}
                >
                  Saving…
                </Show>
              </button>
            </Show>

            <button
              type="button"
              onClick={() => rulesDialog.showModal()}
              class="mt-4 block min-h-[44px] rounded-lg border border-gray-300 bg-white px-5 py-2.5 text-center text-sm font-medium text-gray-900 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 sm:ml-4 sm:mt-2 sm:inline-block"
            >
              Edit Format & Rules
            </button>
            <Modal
              ref={el => (rulesDialog = el)}
              fullWidth
              flush
              wide
              staticBackdrop
              title={<span class="font-semibold">Rules Editor & Preview</span>}
            >
              <RulesMarkdownEditor tournament={selectedTournament()} />
            </Modal>
          </div>
          <h2 class="mb-5 text-xl font-bold text-blue-500">Initial Stage</h2>
          <div class="flex flex-col gap-4 lg:flex-row lg:items-start">
            <div class="min-w-0 flex-1">
              <h3 class="mb-3 text-lg font-semibold text-gray-700 dark:text-gray-300">
                Pools
              </h3>
              <Show
                when={!poolsQuery.data?.message}
                fallback={<p>Select Tournament to see/add Pools</p>}
              >
                <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                  <For each={poolsQuery.data}>
                    {pool => (
                      <div>
                        <h3>
                          Pool - {pool.name}
                          <Show when={pool.ranking === "PWR"}>
                            {" "}
                            (Power Ranking)
                          </Show>
                        </h3>{" "}
                        <div class="relative overflow-x-auto">
                          <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
                            <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
                              <tr>
                                <th scope="col" class="px-6 py-3">
                                  Seeding
                                </th>
                                <th scope="col" class="px-6 py-3">
                                  Team Name
                                </th>
                                <th scope="col" class="px-6 py-3">
                                  Team ID
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              <For each={Object.keys(pool.initial_seeding)}>
                                {seed => (
                                  <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-800">
                                    <th
                                      scope="row"
                                      class="whitespace-nowrap px-6 py-4 font-medium text-gray-900 dark:text-white"
                                    >
                                      {seed}
                                    </th>
                                    <td class="px-6 py-4">
                                      {teamsMap()[pool.initial_seeding[seed]]}
                                    </td>
                                    <td class="px-6 py-4">
                                      {pool.initial_seeding[seed]}
                                    </td>
                                  </tr>
                                )}
                              </For>
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </For>
                  <div class="rounded-lg border border-blue-600 p-5">
                    <h3>Add New Pool</h3>
                    <div>
                      <label
                        for="pool-name"
                        class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                      >
                        Pool Name
                      </label>
                      <input
                        type="text"
                        id="pool-name"
                        value={enteredPoolName()}
                        onChange={e => setEnteredPoolName(e.target.value)}
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div>
                      <label
                        for="seedings-pool"
                        class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                      >
                        Seedings List
                      </label>
                      <input
                        type="text"
                        id="seedings-pool"
                        value={enteredSeedingList()}
                        onChange={e => setEnteredSeedingList(e.target.value)}
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div class="mt-3">
                      <label
                        for="pool-ranking"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Ranked by
                      </label>
                      <select
                        id="pool-ranking"
                        value={enteredPoolRanking()}
                        onChange={e => setEnteredPoolRanking(e.target.value)}
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 sm:text-xs"
                      >
                        <option value="WIN">Wins</option>
                        <option value="PWR">Power Rating</option>
                      </select>
                      <Show when={enteredPoolRanking() === "PWR"}>
                        <p class="mt-1 text-xs text-gray-600">
                          <A href="/power-ranking" class="underline">
                            How does Power Ranking work?
                          </A>
                        </p>
                      </Show>
                    </div>
                    <div class="mt-3">
                      <label
                        for="pool-fixtures"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Fixtures (optional)
                      </label>
                      <textarea
                        id="pool-fixtures"
                        rows="5"
                        value={enteredPoolFixtures()}
                        onInput={e => setEnteredPoolFixtures(e.target.value)}
                        placeholder={"4 v 20\n10 v 13"}
                        aria-describedby="pool-fixtures-help"
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 font-mono text-gray-900 focus:border-blue-500 focus:ring-blue-500 sm:text-xs"
                      />
                      <p
                        id="pool-fixtures-help"
                        class={clsx(
                          "mt-1 text-xs",
                          poolFixtures().error
                            ? "text-red-700"
                            : "text-gray-600"
                        )}
                      >
                        {poolFixtures().error ??
                          (poolFixtures().fixtures.length
                            ? `${poolFixtures().fixtures.length} games by seed. Only these are played.`
                            : "One game per line, by seed. Leave empty for everyone to play everyone.")}
                      </p>
                      <div class="mt-2 flex items-end gap-2">
                        <div>
                          <label
                            for="pool-games-per-team"
                            class="mb-2 block whitespace-nowrap text-sm font-medium text-gray-900"
                          >
                            Games per team
                          </label>
                          <input
                            id="pool-games-per-team"
                            type="number"
                            inputmode="numeric"
                            min="2"
                            value={enteredGamesPerTeam()}
                            onInput={e =>
                              setEnteredGamesPerTeam(e.target.value)
                            }
                            class="w-20 rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 sm:text-xs"
                          />
                        </div>
                        <button
                          type="button"
                          onClick={suggestPoolFixtures}
                          class="whitespace-nowrap rounded-lg border border-gray-300 bg-white p-2 font-medium text-gray-900 hover:bg-gray-50 sm:text-xs"
                        >
                          Suggest fixtures
                        </button>
                      </div>
                      <Show when={suggestError()}>
                        <p role="alert" class="mt-1 text-xs text-red-700">
                          {suggestError()}
                        </p>
                      </Show>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        createPoolMutation.mutate({
                          tournament_id: selectedTournamentID(),
                          name: enteredPoolName(),
                          seq_num: poolsQuery.data.length + 1,
                          seeding_list: enteredSeedingList(),
                          ranking: enteredPoolRanking(),
                          fixtures: poolFixtures().fixtures
                        })
                      }
                      disabled={
                        !canEditSetup() ||
                        swissRoundsQuery.data?.length > 0 ||
                        !!poolFixtures().error
                      }
                      class="mb-2 mr-2 mt-5 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
                    >
                      Create Pool
                    </button>
                    <Show when={swissRoundsQuery.data?.length > 0}>
                      <p class="text-sm text-red-500">
                        Cannot create pools when Swiss groups exist
                      </p>
                    </Show>
                  </div>
                </div>
              </Show>
            </div>
            <div class="flex items-center justify-center lg:self-center lg:px-4">
              <span class="text-lg font-bold text-gray-400">OR</span>
            </div>
            <div class="min-w-0 flex-1">
              <h3 class="mb-3 text-lg font-semibold text-gray-700 dark:text-gray-300">
                Swiss
              </h3>
              <Show
                when={!swissRoundsQuery.data?.message}
                fallback={<p>Select Tournament to see/add Swiss groups</p>}
              >
                <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
                  <For each={swissRoundsQuery.data}>
                    {swissRound => (
                      <div>
                        <h3>Swiss - {swissRound.name}</h3>
                        <p class="text-sm text-gray-500">
                          Round {swissRound.current_round}/
                          {swissRound.num_rounds}
                        </p>
                        <div class="relative overflow-x-auto">
                          <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
                            <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
                              <tr>
                                <th scope="col" class="px-6 py-3">
                                  Seeding
                                </th>
                                <th scope="col" class="px-6 py-3">
                                  Team Name
                                </th>
                                <th scope="col" class="px-6 py-3">
                                  Team ID
                                </th>
                              </tr>
                            </thead>
                            <tbody>
                              <For
                                each={Object.keys(swissRound.initial_seeding)}
                              >
                                {seed => (
                                  <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-800">
                                    <th
                                      scope="row"
                                      class="whitespace-nowrap px-6 py-4 font-medium text-gray-900 dark:text-white"
                                    >
                                      {seed}
                                    </th>
                                    <td class="px-6 py-4">
                                      {
                                        teamsMap()[
                                          swissRound.initial_seeding[seed]
                                        ]
                                      }
                                    </td>
                                    <td class="px-6 py-4">
                                      {swissRound.initial_seeding[seed]}
                                    </td>
                                  </tr>
                                )}
                              </For>
                            </tbody>
                          </table>
                        </div>
                        <Show
                          when={
                            swissRound.byes &&
                            Object.keys(swissRound.byes).length > 0
                          }
                        >
                          <div class="mt-2 text-sm text-gray-500 dark:text-gray-400">
                            <For
                              each={Object.entries(swissRound.byes || {}).sort(
                                ([a], [b]) => a - b
                              )}
                            >
                              {([round, teamId]) => (
                                <p>
                                  Round {round} bye:{" "}
                                  {teamsMap()[teamId] || `Team ${teamId}`} (0-0,
                                  1 pt)
                                </p>
                              )}
                            </For>
                          </div>
                        </Show>
                        <Show
                          when={
                            selectedTournament()?.status === "LIV" &&
                            swissRound.current_round > 0
                          }
                        >
                          <button
                            class="mt-2 rounded bg-amber-500 px-3 py-1 text-sm font-medium text-white hover:bg-amber-600 disabled:opacity-50"
                            disabled={rerunSwissRoundMutation.isLoading}
                            onClick={() =>
                              rerunSwissRoundMutation.mutate({
                                swiss_round_id: swissRound.id
                              })
                            }
                          >
                            {rerunSwissRoundMutation.isLoading
                              ? "Rerunning..."
                              : "Rerun Current Round"}
                          </button>
                        </Show>
                      </div>
                    )}
                  </For>
                  <div class="rounded-lg border border-blue-600 p-5">
                    <h3>Add New Swiss Group</h3>
                    <div>
                      <label
                        for="swiss-name"
                        class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                      >
                        Group Name
                      </label>
                      <input
                        type="text"
                        id="swiss-name"
                        value={enteredSwissName()}
                        onChange={e => setEnteredSwissName(e.target.value)}
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div>
                      <label
                        for="swiss-num-rounds"
                        class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                      >
                        Number of Rounds
                      </label>
                      <input
                        type="number"
                        id="swiss-num-rounds"
                        min="1"
                        max="10"
                        value={enteredSwissNumRounds()}
                        onChange={e => setEnteredSwissNumRounds(e.target.value)}
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div>
                      <label
                        for="seedings-swiss"
                        class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                      >
                        Seedings List
                      </label>
                      <input
                        type="text"
                        id="seedings-swiss"
                        value={enteredSwissSeedings()}
                        onChange={e => setEnteredSwissSeedings(e.target.value)}
                        class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        createSwissRoundMutation.mutate({
                          tournament_id: selectedTournamentID(),
                          name: enteredSwissName(),
                          num_rounds: enteredSwissNumRounds(),
                          seeding: enteredSwissSeedings(),
                          sequence_number:
                            (swissRoundsQuery.data?.length || 0) + 1
                        })
                      }
                      disabled={
                        !canEditSetup() ||
                        (poolsQuery.data?.length > 0 &&
                          !poolsQuery.data?.message)
                      }
                      class="mb-2 mr-2 mt-5 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
                    >
                      Create Swiss Group
                    </button>
                    <Show
                      when={
                        poolsQuery.data?.length > 0 && !poolsQuery.data?.message
                      }
                    >
                      <p class="text-sm text-red-500">
                        Cannot create Swiss groups when Pools exist
                      </p>
                    </Show>
                  </div>
                </div>
              </Show>
            </div>
          </div>
          <div>
            <h3 class="my-5 text-xl font-bold text-blue-500">Cross Pool</h3>
            <Show
              when={crossPoolQuery.data?.message}
              fallback={<p>Cross Pool is Enabled for this Tournament</p>}
            >
              <p>{crossPoolQuery.data?.message}</p>
              <button
                type="button"
                onClick={() =>
                  createCrossPoolMutation.mutate({
                    tournament_id: selectedTournamentID()
                  })
                }
                disabled={!canEditSetup()}
                class="mb-2 mr-2 mt-5 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
              >
                Create Cross Pool
              </button>
            </Show>
          </div>
          <div>
            <h2 class="my-5 text-xl font-bold text-blue-500">Brackets</h2>
            <Show
              when={!bracketQuery.data?.message}
              fallback={<p>Select Tournament to see/add Bracket</p>}
            >
              <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <For each={bracketQuery.data}>
                  {bracket => (
                    <div>
                      <h3>Bracket - {bracket.name}</h3>{" "}
                      <div class="relative overflow-x-auto">
                        <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
                          <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
                            <tr>
                              <th scope="col" class="px-6 py-3">
                                Seeds in Bracket
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            <For each={Object.keys(bracket.initial_seeding)}>
                              {seed => (
                                <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-800">
                                  <th
                                    scope="row"
                                    class="whitespace-nowrap px-6 py-4 font-medium text-gray-900 dark:text-white"
                                  >
                                    {seed}
                                  </th>
                                </tr>
                              )}
                            </For>
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </For>
                <div class="rounded-lg border border-blue-600 p-5">
                  <h3>Add New Bracket</h3>
                  <div>
                    <label
                      for="bracket-name"
                      class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                    >
                      Bracket Name
                    </label>
                    <input
                      type="text"
                      id="bracket-name"
                      value={enteredBracketName()}
                      onChange={e => setEnteredBracketName(e.target.value)}
                      class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      createBracketMutation.mutate({
                        tournament_id: selectedTournamentID(),
                        name: enteredBracketName(),
                        seq_num: bracketQuery.data.length + 1
                      })
                    }
                    disabled={!canEditSetup()}
                    class="mb-2 mr-2 mt-5 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
                  >
                    Create Bracket
                  </button>
                </div>
              </div>
            </Show>
          </div>
          <div>
            <h2 class="my-5 text-xl font-bold text-blue-500">Position Pools</h2>
            <Show
              when={!postionPoolsQuery.data?.message}
              fallback={<p>Select Tournament to see/add Position Pools</p>}
            >
              <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <For each={postionPoolsQuery.data}>
                  {pool => (
                    <div>
                      <h3>Position Pool - {pool.name}</h3>{" "}
                      <div class="relative overflow-x-auto">
                        <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
                          <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
                            <tr>
                              <th scope="col" class="px-6 py-3">
                                Seeding
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            <For each={Object.keys(pool.initial_seeding)}>
                              {seed => (
                                <tr class="border-b bg-white dark:border-gray-700 dark:bg-gray-800">
                                  <th
                                    scope="row"
                                    class="whitespace-nowrap px-6 py-4 font-medium text-gray-900 dark:text-white"
                                  >
                                    {seed}
                                  </th>
                                </tr>
                              )}
                            </For>
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </For>
                <div class="rounded-lg border border-blue-600 p-5">
                  <h3>Add New Positon Pool</h3>
                  <div>
                    <label
                      for="position-pool-name"
                      class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                    >
                      Pool Name
                    </label>
                    <input
                      type="text"
                      id="position-pool-name"
                      value={enteredPositionPoolName()}
                      onChange={e => setEnteredPositionPoolName(e.target.value)}
                      class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                    />
                  </div>
                  <div>
                    <label
                      for="seedings-position-pool"
                      class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                    >
                      Seedings List
                    </label>
                    <input
                      type="text"
                      id="seedings-position-pool"
                      value={enteredPositionPoolSeedingList()}
                      onChange={e =>
                        setEnteredPositionPoolSeedingList(e.target.value)
                      }
                      class="block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                    />
                  </div>
                  <button
                    type="button"
                    onClick={() =>
                      createPositionPoolMutation.mutate({
                        tournament_id: selectedTournamentID(),
                        name: enteredPositionPoolName(),
                        seq_num: postionPoolsQuery.data.length + 1,
                        seeding_list: enteredPositionPoolSeedingList()
                      })
                    }
                    disabled={!canEditSetup()}
                    class="mb-2 mr-2 mt-5 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
                  >
                    Create Position Pool
                  </button>
                </div>
              </div>
            </Show>
          </div>

          <div>
            <h3 class="my-5 text-xl font-bold text-blue-500">Fields</h3>
            <Suspense>
              <Switch>
                <Match when={fieldsQuery.isError}>
                  <p>{fieldsQuery.error.message}</p>
                </Match>
                <Match when={fieldsQuery.isSuccess}>
                  <CreatedFields
                    fields={fieldsQuery.data}
                    tournamentId={selectedTournamentID()}
                    updateFieldMutation={updateFieldMutation}
                    deleteFieldMutation={deleteFieldMutation}
                    editingDisabled={
                      !canEditSetup() ||
                      updateFieldMutation.isLoading ||
                      deleteFieldMutation.isLoading
                    }
                  />
                </Match>
              </Switch>
            </Suspense>
            <div class="mb-2">Add a Field</div>
            <CreateFieldForm
              tournamentId={selectedTournamentID()}
              createFieldMutation={createFieldMutation}
              disabled={!canEditSetup() || createFieldMutation.isLoading}
              alreadyPresentFields={fieldsQuery.data}
            />
          </div>

          <div>
            <h3 class="my-5 text-xl font-bold text-blue-500">Matches</h3>
            <Show
              when={!matchesQuery.data?.message}
              fallback={<p>Select Tournament to see/add Matches</p>}
            >
              <Show when={selectedTournamentID()} keyed>
                {tournamentId => (
                  <div class="w-1/2" data-tournament={tournamentId}>
                    <div>
                      <label
                        for="match-stage"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Select Match Stage
                      </label>
                      <select
                        id="match-stage"
                        onChange={e =>
                          setMatchFields({
                            stage: e.target.value,
                            stage_id: undefined
                          })
                        }
                        class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500"
                      >
                        <option selected>Choose a stage</option>
                        <option value="pool">Pool</option>
                        <option value="swiss_round">Swiss Round</option>
                        <option value="cross_pool">Cross Pool</option>
                        <option value="bracket">Bracket</option>
                        <option value="position_pool">Position Pool</option>
                      </select>
                    </div>
                    <Show when={matchFields["stage"]}>
                      <div>
                        <label
                          for="match-stage-id"
                          class="mb-2 block text-sm font-medium text-gray-900"
                        >
                          Select Pool/Bracket/Cross-Pool
                        </label>
                        <select
                          id="match-stage-id"
                          onChange={e =>
                            setMatchFields("stage_id", e.target.value)
                          }
                          class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500"
                        >
                          <option selected>Choose a option</option>
                          <Switch>
                            <Match when={matchFields["stage"] === "pool"}>
                              <For each={poolsQuery.data}>
                                {p => (
                                  <option value={p.id}>Pool - {p.name}</option>
                                )}
                              </For>
                            </Match>
                            <Match when={matchFields["stage"] === "bracket"}>
                              <For each={bracketQuery.data}>
                                {b => (
                                  <option value={b.id}>
                                    Bracket - {b.name}
                                  </option>
                                )}
                              </For>
                            </Match>
                            <Match when={matchFields["stage"] === "cross_pool"}>
                              <option value={crossPoolQuery.data.id}>
                                Cross Pool
                              </option>
                            </Match>
                            <Match
                              when={matchFields["stage"] === "position_pool"}
                            >
                              <For each={postionPoolsQuery.data}>
                                {p => (
                                  <option value={p.id}>
                                    Position Pool - {p.name}
                                  </option>
                                )}
                              </For>
                            </Match>
                            <Match
                              when={matchFields["stage"] === "swiss_round"}
                            >
                              <For each={swissRoundsQuery.data}>
                                {s => (
                                  <option value={s.id}>Swiss - {s.name}</option>
                                )}
                              </For>
                            </Match>
                          </Switch>
                        </select>
                      </div>
                    </Show>
                    <div>
                      <label
                        for="match-seq-num"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Sequence Number
                      </label>
                      <input
                        type="number"
                        id="match-seq-num"
                        onChange={e =>
                          setMatchFields("seq_num", e.target.value)
                        }
                        class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div>
                      <label
                        for="match-time"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Date & Time
                      </label>
                      <input
                        type="datetime-local"
                        id="match-time"
                        onChange={e => setMatchFields("time", e.target.value)}
                        min={selectedTournament()?.event?.start_date + "T00:00"}
                        max={selectedTournament()?.event?.end_date + "T23:59"}
                        class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div>
                      <label
                        for="match-field"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Select Field
                      </label>
                      <select
                        id="match-field"
                        onChange={e =>
                          setMatchFields("field_id", e.target.value)
                        }
                        class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500"
                      >
                        <option selected>Choose a field</option>
                        <For each={fieldsQuery.data}>
                          {field => (
                            <option value={field.id}>{field.name}</option>
                          )}
                        </For>
                      </select>
                    </div>
                    <div>
                      <label
                        for="match-seed-1"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Team 1 - Seed Number
                      </label>
                      <input
                        type="number"
                        id="match-seed-1"
                        onChange={e => setMatchFields("seed_1", e.target.value)}
                        class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <div>
                      <label
                        for="match-seed-2"
                        class="mb-2 block text-sm font-medium text-gray-900"
                      >
                        Team 2 - Seed Number
                      </label>
                      <input
                        type="number"
                        id="match-seed-2"
                        onChange={e => setMatchFields("seed_2", e.target.value)}
                        class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 sm:text-xs"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setAddMatchStatus("");
                        createMatchMutation.mutate({
                          tournament_id: selectedTournamentID(),
                          body: matchFields
                        });
                      }}
                      disabled={!canEditSetup()}
                      class="mb-2 mr-2 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 disabled:bg-gray-400"
                    >
                      Add Match
                    </button>
                    <p class="mb-5 text-sm">{addMatchStatus()}</p>
                  </div>
                )}
              </Show>
            </Show>
            <div class="relative overflow-x-auto">
              <table class="w-full text-left text-sm text-gray-500 dark:text-gray-400">
                <thead class="bg-gray-50 text-xs uppercase text-gray-700 dark:bg-gray-700 dark:text-gray-400">
                  <tr>
                    <th scope="col" class="px-6 py-3">
                      Seeds
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Team 1
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Team 2
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Stage
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Date & Time
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Field
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Actions
                    </th>
                    <th scope="col" class="px-6 py-3">
                      Video Link
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <For each={matchesQuery.data}>
                    {match => (
                      <tr
                        id={match.id}
                        class={clsx(
                          flash() == match.id
                            ? "bg-gray-100 text-black dark:bg-slate-700 dark:text-white"
                            : "bg-white dark:bg-gray-800",
                          "border-b dark:border-gray-700"
                        )}
                      >
                        <th
                          scope="row"
                          class="whitespace-nowrap px-6 py-4 font-medium text-gray-900 dark:text-white"
                        >
                          {match.swiss_round
                            ? (() => {
                                const parts = match.name?.match(
                                  /Swiss ([A-Z]+) R(\d+) M(\d+)/
                                );
                                const label = parts
                                  ? `SW ${parts[1]} - ${parts[2]} M${parts[3]}: `
                                  : "";
                                return `${label}${match.placeholder_seed_1} vs ${match.placeholder_seed_2}`;
                              })()
                            : match.placeholder_seed_1 +
                              " vs " +
                              match.placeholder_seed_2}
                        </th>
                        <td class="px-6 py-4 text-center">
                          {match.team_1 ? match.team_1.name : "-"}
                          <Show when={match.status === "SCH"}>
                            <label
                              for="match-score-1"
                              class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                            >
                              Score
                            </label>
                            <input
                              type="number"
                              id="match-score-1"
                              onChange={e =>
                                setMatchStoreFields(match.id, {
                                  ...matchScoreFields[match.id],
                                  team_1_score: parseInt(e.target.value)
                                })
                              }
                              class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                            />
                          </Show>
                        </td>
                        <td class="px-6 py-4 text-center">
                          {match.team_2 ? match.team_2.name : "-"}
                          <Show when={match.status === "SCH"}>
                            <label
                              for="match-score-2"
                              class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                            >
                              Score
                            </label>
                            <input
                              type="number"
                              id="match-score-2"
                              onChange={e =>
                                setMatchStoreFields(match.id, {
                                  ...matchScoreFields[match.id],
                                  team_2_score: parseInt(e.target.value)
                                })
                              }
                              class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2 text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500 sm:text-xs"
                            />
                          </Show>
                        </td>
                        <td class="px-6 py-4">
                          <MatchHeader match={match} />
                          <Show when={match.cross_pool || match.bracket}>
                            <span class="whitespace-nowrap">
                              Seq Num - {match.sequence_number}
                            </span>
                          </Show>
                        </td>
                        <td class="w-fit px-6 py-4">
                          {new Date(Date.parse(match.time)).toLocaleDateString(
                            "en-US",
                            {
                              year: "numeric",
                              month: "short",
                              day: "numeric",
                              hour: "numeric",
                              minute: "numeric",
                              timeZone: "UTC"
                            }
                          )}
                          <hr class="my-1 h-px border-0 bg-gray-200 dark:bg-gray-700" />
                          {match.duration_mins + " mins"}
                          <Show when={match.status !== "COM"}>
                            <div class="mt-2">
                              <select
                                onChange={e => {
                                  setUpdateMatchFields(match.id, {});
                                  setUpdateMatchFields(
                                    match.id,
                                    "date",
                                    e.target.value
                                  );
                                }}
                                class="mb-2 block rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500"
                              >
                                <option value="" selected>
                                  Choose new date
                                </option>
                                <For each={datesList()}>
                                  {date => (
                                    <option value={date}>
                                      {shortDate(date)}
                                    </option>
                                  )}
                                </For>
                              </select>
                              <select
                                onChange={e => {
                                  setUpdateMatchFields(match.id, {});
                                  setUpdateMatchFields(
                                    match.id,
                                    "time",
                                    e.target.value
                                  );
                                }}
                                class="mb-2 block rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500"
                              >
                                <option selected>Choose new time</option>
                                <For each={timesList()}>
                                  {time => <option value={time}>{time}</option>}
                                </For>
                              </select>
                              <select
                                onChange={e => {
                                  setUpdateMatchFields(match.id, {});
                                  setUpdateMatchFields(
                                    match.id,
                                    "duration",
                                    e.target.value
                                  );
                                }}
                                class="block rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500"
                              >
                                <option selected>Choose new duration</option>
                                <For each={durationList}>
                                  {duration => (
                                    <option value={duration}>
                                      {duration} mins
                                    </option>
                                  )}
                                </For>
                              </select>
                            </div>
                          </Show>
                        </td>
                        <td class="px-6 py-4">
                          {match.field?.name}
                          <Show when={match.status !== "COM"}>
                            <select
                              onChange={e => {
                                setUpdateMatchFields(match.id, {});
                                setUpdateMatchFields(
                                  match.id,
                                  "field_id",
                                  e.target.value
                                );
                              }}
                              class="mb-3 block w-full rounded-lg border border-gray-300 bg-gray-50 p-2.5 text-sm text-gray-900 focus:border-blue-500 focus:ring-blue-500 dark:border-gray-600 dark:bg-gray-700 dark:text-white dark:placeholder-gray-400 dark:focus:border-blue-500 dark:focus:ring-blue-500"
                            >
                              <option selected>Update Field</option>
                              <For each={fieldsQuery.data}>
                                {field => (
                                  <option value={field.id}>{field.name}</option>
                                )}
                              </For>
                            </select>
                          </Show>
                        </td>
                        <td class="px-6 py-4">
                          <Switch>
                            <Match when={match.status === "YTF"}>
                              <button
                                type="button"
                                onClick={() => {
                                  let body = {};

                                  if (
                                    updateMatchFields[match.id]["date"] &&
                                    updateMatchFields[match.id]["time"]
                                  ) {
                                    body["time"] =
                                      updateMatchFields[match.id]["date"] +
                                      "T" +
                                      convertTime12to24(
                                        updateMatchFields[match.id]["time"]
                                      );
                                  }

                                  if (updateMatchFields[match.id]["field_id"]) {
                                    body["field_id"] =
                                      updateMatchFields[match.id]["field_id"];
                                  }

                                  if (updateMatchFields[match.id]["duration"]) {
                                    body["duration_mins"] =
                                      updateMatchFields[match.id]["duration"];
                                  }

                                  if (Object.keys(body).length > 0) {
                                    updateMatchMutation.mutate({
                                      match_id: match.id,
                                      body: body
                                    });
                                  }
                                }}
                                class="mb-2 mb-5 mr-2 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
                              >
                                Update Details
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  deleteMatchMutation.mutate({
                                    match_id: match.id
                                  })
                                }
                                class="mb-2 mb-5 mr-2 rounded-lg bg-red-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-red-800 dark:bg-red-600 dark:hover:bg-red-700 disabled:dark:bg-gray-400"
                              >
                                Delete Match
                              </button>
                            </Match>
                            <Match when={match.status === "SCH"}>
                              <button
                                type="button"
                                onClick={() => {
                                  if (
                                    matchScoreFields[match.id][
                                      "team_1_score"
                                    ] >= 0 &&
                                    matchScoreFields[match.id][
                                      "team_2_score"
                                    ] >= 0
                                  )
                                    addMatchScoreMutation.mutate({
                                      match_id: match.id,
                                      body: matchScoreFields[match.id]
                                    });
                                }}
                                class="mb-2 mb-5 mr-2 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-700 disabled:dark:bg-gray-400"
                              >
                                Add Score
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  let body = {};

                                  if (
                                    updateMatchFields[match.id]["date"] &&
                                    updateMatchFields[match.id]["time"]
                                  ) {
                                    body["time"] =
                                      updateMatchFields[match.id]["date"] +
                                      "T" +
                                      convertTime12to24(
                                        updateMatchFields[match.id]["time"]
                                      );
                                  }

                                  if (updateMatchFields[match.id]["field_id"]) {
                                    body["field_id"] =
                                      updateMatchFields[match.id]["field_id"];
                                  }

                                  if (updateMatchFields[match.id]["duration"]) {
                                    body["duration_mins"] =
                                      updateMatchFields[match.id]["duration"];
                                  }

                                  if (Object.keys(body).length > 0) {
                                    updateMatchMutation.mutate({
                                      match_id: match.id,
                                      body: body
                                    });
                                  }
                                }}
                                class="mb-2 mb-5 mr-2 rounded-lg bg-green-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-green-800 dark:bg-green-600 dark:hover:bg-green-700 disabled:dark:bg-gray-400"
                              >
                                Update Date & Field
                              </button>
                            </Match>
                            <Match when={match.status === "COM"}>
                              {match.score_team_1 + " - " + match.score_team_2}
                              <Show
                                when={
                                  match.spirit_score_team_1 &&
                                  match.spirit_score_team_2
                                }
                              >
                                <p class="text-blue-600 dark:text-blue-500">
                                  Spirit scores added
                                </p>
                              </Show>

                              <SpiritModal
                                match={match}
                                tournament={selectedTournament()}
                              />
                              <Show when={canCorrect(match)}>
                                <form
                                  class="mt-3 flex flex-wrap items-end gap-2"
                                  data-testid="correct-score"
                                  onSubmit={e => {
                                    e.preventDefault();
                                    const fix = {
                                      team_1_score: match.score_team_1,
                                      team_2_score: match.score_team_2,
                                      ...corrections[match.id]
                                    };
                                    if (
                                      !(fix.team_1_score >= 0) ||
                                      !(fix.team_2_score >= 0)
                                    )
                                      return;
                                    if (
                                      window.confirm(
                                        `Change ${match.team_1.name} v ${match.team_2.name} to ${fix.team_1_score}–${fix.team_2_score}? This recalculates the Power Ranking and re-seeds the placement brackets' first games.`
                                      )
                                    )
                                      correctScoreMutation.mutate({
                                        match_id: match.id,
                                        body: fix
                                      });
                                    else setCorrections(match.id, undefined);
                                  }}
                                >
                                  <For each={["team_1", "team_2"]}>
                                    {side => (
                                      <label class="text-xs text-gray-700">
                                        {match[side].name}
                                        <input
                                          type="number"
                                          min="0"
                                          required
                                          inputmode="numeric"
                                          value={
                                            corrections[match.id]?.[
                                              `${side}_score`
                                            ] ?? match[`score_${side}`]
                                          }
                                          onInput={e =>
                                            setCorrections(match.id, {
                                              ...corrections[match.id],
                                              [`${side}_score`]: parseInt(
                                                e.target.value
                                              )
                                            })
                                          }
                                          class="mt-1 block w-16 rounded-lg border border-gray-300 bg-white p-2 text-sm text-gray-900"
                                        />
                                      </label>
                                    )}
                                  </For>
                                  <button
                                    type="submit"
                                    disabled={correctScoreMutation.isLoading}
                                    class="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-900 hover:bg-gray-50 disabled:opacity-50"
                                  >
                                    Correct Score
                                  </button>
                                </form>
                              </Show>
                            </Match>
                          </Switch>
                        </td>
                        <td class="px-6 py-4">
                          <MatchVideos
                            match={match}
                            tournamentId={selectedTournamentID()}
                            slug={selectedTournament().event.slug}
                          />
                        </td>
                      </tr>
                    )}
                  </For>
                </tbody>
              </table>
            </div>
            <UnmatchedVideos
              tournamentId={selectedTournamentID()}
              slug={selectedTournament().event.slug}
              matches={matchesQuery.data}
              matchName={videoMatchName}
            />
          </div>

          <div class="my-5">
            <h2 class="mb-4 text-xl font-bold text-blue-500">Schedule CSV</h2>
            <div class="mb-4">
              <button
                type="button"
                disabled={
                  !matchesQuery.data?.length || !fieldsQuery.data?.length
                }
                onClick={() =>
                  downloadScheduleCsv(
                    matchesQuery.data,
                    fieldsQuery.data,
                    selectedTournament()?.event?.title
                  )
                }
                class="rounded-lg bg-green-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-green-800 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 dark:bg-green-600 dark:hover:bg-green-700"
              >
                Download Schedule
              </button>
              <p class="mt-2 text-sm text-gray-500 dark:text-gray-400">
                Downloads a CSV with all scheduled matches placed in their
                time/field slots and unscheduled matches in a "Not Placed
                Matches" column.
              </p>
            </div>
            <div class="flex flex-col gap-4">
              <div class="rounded-lg border border-gray-200 bg-white p-6 dark:border-gray-700 dark:bg-gray-800">
                <h3 class="mb-4 text-lg font-semibold text-gray-900 dark:text-white">
                  CSV format instructions
                </h3>

                <div class="mb-4">
                  <h4 class="mb-2 font-medium text-gray-900 dark:text-white">
                    Option 1: Hub CSV
                  </h4>
                  <p class="mb-1 text-sm text-gray-600">
                    Columns, in this order:
                  </p>
                  <ul class="list-outside list-disc space-y-1 pl-5 text-sm text-gray-600">
                    <li>Date (Format: DD/MM/YYYY)</li>
                    <li>Start Time (Format: HH:MM:SS, 24-hour)</li>
                    <li>End Time (Format: HH:MM:SS, 24-hour)</li>
                    <li>
                      Field 1, Field 2, etc. (Must match field names in
                      tournament settings)
                    </li>
                  </ul>
                  <p class="mb-1 mt-3 text-sm text-gray-600">Example:</p>
                  <div class="overflow-x-auto rounded bg-gray-100 p-3 font-mono text-sm">
                    <pre>
                      Date,Start Time,End Time,Field 1,Field 2{"\n"}
                      24/03/2025,06:30:00,07:45:00,A1 vs A2,SW A - 1 M1{"\n"}
                      24/03/2025,08:00:00,09:15:00,CP 1 vs 2,1 vs 2
                    </pre>
                  </div>
                </div>

                <div class="mb-4">
                  <h4 class="mb-2 font-medium text-gray-900">
                    Option 2: Your schedule sheet, downloaded as CSV
                  </h4>
                  <ul class="max-w-prose list-outside list-disc space-y-1 pl-5 text-sm text-gray-600">
                    <li>
                      Start each day with a row like "Day 1 - 8th Jan" over the
                      start times.
                    </li>
                    <li>
                      Leave the cell over the end times empty, then put each
                      field's name over its games.
                    </li>
                    <li>
                      Each row below is one time slot: start, end, then the game
                      in each field.
                    </li>
                    <li>
                      Notes to the right of the fields, after an empty column,
                      are left alone.
                    </li>
                    <li>
                      In Google Sheets, choose File &gt; Download &gt; CSV.
                    </li>
                  </ul>
                  <p class="mb-1 mt-3 text-sm text-gray-600">Example:</p>
                  <div class="overflow-x-auto rounded bg-gray-100 p-3 font-mono text-sm">
                    <pre>
                      ,Day 1 - 8th Jan,,Field 1,Field 2{"\n"}
                      ,7:00 am,7:45 am,A1 v A2,CP 1 v 2{"\n"}
                      ,7:55 am,8:40 am,1 v 8,
                    </pre>
                  </div>
                </div>

                <div class="mb-4">
                  <h4 class="mb-2 font-medium text-gray-900 dark:text-white">
                    Match names (both options)
                  </h4>
                  <ul class="list-outside list-disc space-y-1 pl-5 text-sm text-gray-600">
                    <li>
                      Pool Matches: "A1 vs A2" (same letter for same pool)
                    </li>
                    <li>
                      Cross Pool Matches: "CP 1 vs 2" (CP followed by seed
                      numbers)
                    </li>
                    <li>
                      Swiss Round Matches: "SW A - 1 M1" (SW + group letter +
                      round number + match number)
                    </li>
                    <li>Bracket Matches: "1 vs 2" (just seed numbers)</li>
                  </ul>
                </div>

                <div class="mb-4">
                  <h4 class="mb-2 font-medium text-gray-900 dark:text-white">
                    Important notes
                  </h4>
                  <ul class="list-outside list-disc space-y-1 pl-5 text-sm text-gray-600">
                    <li>
                      All fields named in the file must exist in tournament
                      settings
                    </li>
                    <li>"v" works as well as "vs"</li>
                    <li>
                      If a pair like "27 v 30" is both a bracket game and a
                      cross-pool game, write the cross-pool one as "CP 27 v 30"
                    </li>
                    <li>All matches must exist in the tournament already</li>
                    <li>
                      If any cell can't be placed, nothing is saved and every
                      problem is listed
                    </li>
                  </ul>
                </div>
              </div>

              <div class="rounded-lg border border-gray-200 bg-white p-6 dark:border-gray-700 dark:bg-gray-800">
                <label
                  class="mb-2 block text-sm font-medium text-gray-900 dark:text-white"
                  for="schedule-file"
                >
                  Upload Schedule CSV
                </label>
                <input
                  type="file"
                  id="schedule-file"
                  accept=".csv"
                  onChange={async e => {
                    const file = e.target.files[0];
                    const tooBig = await checkUpload(file);
                    setScheduleFile(tooBig ? null : file);
                    setUploadError(tooBig);
                  }}
                  class="block w-full cursor-pointer rounded-lg border border-gray-300 bg-gray-50 text-sm text-gray-900 focus:outline-none dark:border-gray-600 dark:bg-gray-700 dark:text-gray-400 dark:placeholder-gray-400"
                />
                <Show when={uploadError()}>
                  <p class="mt-2 whitespace-pre-line text-sm text-red-600">
                    {uploadError()}
                  </p>
                </Show>

                <button
                  type="button"
                  disabled={!scheduleFile() || uploadScheduleMutation.isLoading}
                  onClick={() => {
                    uploadScheduleMutation.mutate({
                      tournament_id: selectedTournamentID(),
                      file: scheduleFile()
                    });
                  }}
                  class="mt-4 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 dark:bg-blue-600 dark:hover:bg-blue-700"
                >
                  {uploadScheduleMutation.isLoading ? (
                    <span>Uploading...</span>
                  ) : (
                    <span>Upload Schedule</span>
                  )}
                </button>
              </div>
            </div>
          </div>

          <div>
            <For each={Object.keys(matchDayTimeFieldMap).sort()}>
              {day => (
                <div>
                  <h6 class="my-5 text-center">Schedule - {day}</h6>
                  <div class="relative overflow-x-auto">
                    <Suspense fallback={<ScheduleSkeleton />}>
                      <Switch>
                        <Match when={fieldsQuery.isError}>
                          <p>{fieldsQuery.error.message}</p>
                        </Match>
                        <Match when={fieldsQuery.isSuccess}>
                          <ScheduleTable
                            dayFieldMap={dayFieldMap}
                            day={day}
                            matchDayTimeFieldMap={matchDayTimeFieldMap}
                            setFlash={setFlash}
                            fieldsMap={mapFieldIdToField(fieldsQuery.data)}
                          />
                        </Match>
                      </Switch>
                    </Suspense>
                  </div>
                </div>
              )}
            </For>
          </div>
          <Show when={selectedTournament()?.status !== "COM"}>
            {/* Keyed, so another tournament starts without the last report. */}
            <Show when={selectedTournamentID()} keyed>
              {id => <DryRun tournamentId={id} />}
            </Show>
          </Show>
          <Switch>
            <Match when={canEditSetup()}>
              <button
                type="button"
                onClick={() =>
                  startTournamentMutation.mutate({
                    tournament_id: selectedTournamentID()
                  })
                }
                class="my-5 mb-2 mr-2 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-700"
              >
                Start Tournament
              </button>
            </Match>
            <Match when={selectedTournament()?.status === "LIV"}>
              <button
                type="button"
                onClick={() =>
                  generateTournamentFixturesMutation.mutate({
                    tournament_id: selectedTournamentID()
                  })
                }
                class="my-5 mb-2 mr-2 rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-800 dark:bg-blue-600 dark:hover:bg-blue-700"
              >
                Populate Fixtures
              </button>
            </Match>
            <Match when={selectedTournament()?.status === "COM"}>
              Completed!!!
            </Match>
          </Switch>
        </Show>
      </div>
      <Show when={actionError()}>
        <Error
          pinned
          error={actionError()}
          onDismiss={() => setActionError(null)}
        />
      </Show>
    </Show>
  );
};

export default TournamentManager;
