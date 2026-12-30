import { powerRatings } from "../../powerRating.js";

// The Swiss games of the 2026-27 Open and Women's Nationals, as the Hub
// recorded them: [team 1, team 2, score 1, score 2]. Open Nationals' 65 are
// the games behind the format doc's Power Ranking illustration.
export const OPEN_NATIONALS_GAMES = [
  ["Jumbish Burn", "Flywild", 11, 12],
  ["Puyal", "Phoenix", 8, 11],
  ["Blitzkrieg", "Airbenders One", 6, 10],
  ["Learning to Fly", "Air Traffic Control", 11, 12],
  ["Vipers", "Airborne", 8, 12],
  ["Storm Chasers", "DiscRespect", 13, 8],
  ["Callahans Opens", "Stray Dogs in Sweaters", 6, 12],
  ["Discflix & Chill", "Puyal", 8, 12],
  ["Flight Club", "KiduCatchis", 13, 3],
  ["Gully Gang", "Sloppy Discs", 6, 13],
  ["Hills challengers", "No Stack Ultimate", 9, 11],
  ["Vipers", "KoCatchis", 13, 3],
  ["Ghosts Ultimate Club", "Razor Blades", 13, 6],
  ["West Coast Rascals", "Goosebumps", 5, 13],
  ["KiduCatchis", "Kudla Kai", 6, 9],
  ["Flight Club", "Hills challengers", 13, 8],
  ["Jumbish Burn", "Vipers", 13, 5],
  ["KoCatchis", "Sloppy Discs", 7, 12],
  ["Flywild", "Stray Dogs in Sweaters", 12, 7],
  ["Sloppy Discs", "West Coast Rascals", 13, 3],
  ["Kudla Kai", "DiscRespect", 9, 10],
  ["Hills challengers", "Discflix & Chill", 9, 5],
  ["Learning to Fly", "Goosebumps", 13, 5],
  ["KiduCatchis", "Razor Blades", 8, 9],
  ["Ghosts Ultimate Club", "KoCatchis", 8, 7],
  ["Vipers", "Callahans Opens", 8, 7],
  ["Storm Chasers", "No Stack Ultimate", 12, 11],
  ["Stray Dogs in Sweaters", "Phoenix", 6, 8],
  ["Puyal", "No Stack Ultimate", 11, 7],
  ["Callahans Opens", "Jumbish Burn", 4, 13],
  ["Razor Blades", "Discflix & Chill", 4, 13],
  ["No Stack Ultimate", "Ghosts Ultimate Club", 9, 6],
  ["Kudla Kai", "KoCatchis", 5, 13],
  ["KiduCatchis", "Gully Gang", 8, 7],
  ["Sloppy Discs", "Hills challengers", 8, 9],
  ["Learning to Fly", "Blitzkrieg", 9, 10],
  ["Airbenders One", "Air Traffic Control", 12, 8],
  ["Flywild", "Phoenix", 13, 5],
  ["Storm Chasers", "Airborne", 5, 13],
  ["Stray Dogs in Sweaters", "DiscRespect", 11, 4],
  ["Air Traffic Control", "Phoenix", 9, 8],
  ["Discflix & Chill", "Learning to Fly", 6, 13],
  ["Goosebumps", "Ghosts Ultimate Club", 11, 10],
  ["West Coast Rascals", "Gully Gang", 12, 8],
  ["Storm Chasers", "Blitzkrieg", 9, 10],
  ["DiscRespect", "Callahans Opens", 4, 9],
  ["Goosebumps", "Flight Club", 8, 10],
  ["Airborne", "Airbenders One", 10, 9],
  ["Airbenders One", "Jumbish Burn", 9, 12],
  ["Razor Blades", "Learning to Fly", 5, 13],
  ["Puyal", "Flight Club", 8, 10],
  ["Hills challengers", "Airbenders One", 7, 12],
  ["Air Traffic Control", "Blitzkrieg", 9, 10],
  ["Vipers", "Kudla Kai", 13, 2],
  ["Phoenix", "Goosebumps", 9, 8],
  ["Flywild", "Airborne", 12, 10],
  ["Air Traffic Control", "No Stack Ultimate", 13, 6],
  ["Storm Chasers", "KoCatchis", 13, 2],
  ["Jumbish Burn", "West Coast Rascals", 13, 0],
  ["Ghosts Ultimate Club", "Blitzkrieg", 3, 10],
  ["Flywild", "Gully Gang", 13, 0],
  ["Airborne", "Discflix & Chill", 13, 3],
  ["Callahans Opens", "Flight Club", 9, 8],
  ["KiduCatchis", "DiscRespect", 2, 13],
  ["Sloppy Discs", "Puyal", 8, 9]
];

export const WOMENS_NATIONALS_GAMES = [
  ["Vipers", "Stray Dogs in Sweaters", 7, 6],
  ["Phoenix", "Learning to Fly", 6, 11],
  ["Airbenders One", "Air Traffic Control", 9, 6],
  ["Goosebumps", "Jumbish Women's", 5, 10],
  ["Crash", "ATOM", 10, 4],
  ["Crash", "Learning to Fly", 9, 8],
  ["Jumbish Women's", "Airbenders One", 4, 12],
  ["Vipers", "Stall7 NXG", 11, 3],
  ["Stray Dogs in Sweaters", "Air Traffic Control", 4, 8],
  ["Phoenix", "Goosebumps", 2, 8],
  ["Airbenders One", "Crash", 13, 1],
  ["Vipers", "Jumbish Women's", 13, 4],
  ["Learning to Fly", "Air Traffic Control", 7, 10],
  ["Goosebumps", "ATOM", 6, 7],
  ["Stall7 NXG", "Stray Dogs in Sweaters", 5, 9],
  ["Airbenders One", "Vipers", 11, 8],
  ["Crash", "Air Traffic Control", 7, 10],
  ["ATOM", "Jumbish Women's", 8, 9],
  ["Stray Dogs in Sweaters", "Learning to Fly", 7, 5],
  ["Stall7 NXG", "Phoenix", 4, 7],
  ["Airbenders One", "Stray Dogs in Sweaters", 9, 6],
  ["Air Traffic Control", "Vipers", 11, 8],
  ["Crash", "Jumbish Women's", 11, 13],
  ["ATOM", "Phoenix", 9, 8],
  ["Goosebumps", "Stall7 NXG", 11, 6]
];

// Each team's final Swiss rank, as the Hub's Swiss standings had it.
const OPEN_SWISS = {
  Flywild: 1,
  Airborne: 2,
  "Jumbish Burn": 3,
  Blitzkrieg: 4,
  "Flight Club": 5,
  "Airbenders One": 6,
  Phoenix: 7,
  "Air Traffic Control": 8,
  "Storm Chasers": 9,
  Puyal: 10,
  Vipers: 11,
  "Learning to Fly": 12,
  "Sloppy Discs": 13,
  "Stray Dogs in Sweaters": 14,
  "Callahans Opens": 15,
  Goosebumps: 16,
  "No Stack Ultimate": 17,
  "Hills challengers": 18,
  "Ghosts Ultimate Club": 19,
  DiscRespect: 20,
  "West Coast Rascals": 21,
  "Kudla Kai": 22,
  "Razor Blades": 23,
  "Discflix & Chill": 24,
  KoCatchis: 25,
  KiduCatchis: 26,
  "Gully Gang": 27
};

const WOMENS_SWISS = {
  "Airbenders One": 1,
  "Air Traffic Control": 2,
  Vipers: 3,
  "Jumbish Women's": 4,
  ATOM: 5,
  Goosebumps: 6,
  Crash: 7,
  "Stray Dogs in Sweaters": 8,
  "Learning to Fly": 9,
  Phoenix: 10,
  "Stall7 NXG": 11
};

export const NATIONALS = [
  {
    id: "open",
    label: "Open",
    name: "Open Nationals",
    games: OPEN_NATIONALS_GAMES,
    swiss: OPEN_SWISS
  },
  {
    id: "womens",
    label: "Women's",
    name: "Women's Nationals",
    games: WOMENS_NATIONALS_GAMES,
    swiss: WOMENS_SWISS
  }
];

// Every team, strongest first: [rank, team, W–L, avg score differential, avg
// opponent rating, Power Rating, Swiss rank].
export const standings = ({ games, swiss }) => {
  const teams = [...new Set(games.flatMap(([a, b]) => [a, b]))];
  const rated = powerRatings(games, teams);
  return teams
    .sort((a, b) => rated[b].rating - rated[a].rating)
    .map((team, i) => {
      const r = rated[team];
      return [
        i + 1,
        team,
        `${r.wins}–${r.losses}`,
        r.avgDiff,
        r.oppRating,
        r.rating,
        swiss[team]
      ];
    });
};

// The rows the format doc published, to two decimals, which the games must
// reproduce.
export const OPEN_NATIONALS = [
  [1, "Jumbish Burn", "4–1", 6.4, 2.42, 8.82, 3],
  [2, "Flywild", "5–0", 5.8, 2.95, 8.75, 1],
  [3, "Airborne", "4–1", 4.2, 3.53, 7.73, 2],
  [4, "Airbenders One", "3–2", 1.8, 4.79, 6.59, 6],
  [5, "Air Traffic Control", "3–2", 0.8, 3.17, 3.97, 8],
  [6, "Blitzkrieg", "4–1", 1.2, 2.62, 3.82, 4],
  [7, "Stray Dogs in Sweaters", "2–2", 1.5, 2.21, 3.71, 14],
  [8, "Learning to Fly", "3–2", 4.2, -0.9, 3.3, 12],
  [12, "Flight Club", "4–1", 3.6, -1.91, 1.69, 5]
];
