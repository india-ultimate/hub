import { chipTone } from "./ui";

export const electionPhase = (election, now = new Date()) => {
  if (now < new Date(election.start_date)) return "Upcoming";
  return now <= new Date(election.end_date) ? "Active" : "Completed";
};

export const phaseTone = {
  Upcoming: chipTone.upcoming,
  Active: "bg-field-green-50 text-field-green-700",
  Completed: chipTone.done
};
