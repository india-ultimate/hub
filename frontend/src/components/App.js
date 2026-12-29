import { Route, Routes, useLocation } from "@solidjs/router";
import { QueryClient, QueryClientProvider } from "@tanstack/solid-query";
import clsx from "clsx";
import { lazy } from "solid-js";

import { useStore } from "../store";
import Footer from "./Footer";
import Header from "./Header";
import HelpButton from "./HelpButton";
import ScrollUpButton from "./ScrollUpButton";
import UserRoute from "./UserRoute";

const About = lazy(() => import("./About"));
const Announcements = lazy(() => import("./announcement/Announcements"));
const AnnouncementDetail = lazy(
  () => import("./announcement/AnnouncementDetail")
);
const AnnouncementEditor = lazy(
  () => import("./announcement/AnnouncementEditor")
);
const Committees = lazy(() => import("./committee/Committees"));
const CommitteeDetail = lazy(() => import("./committee/CommitteeDetail"));
const ManageCommittees = lazy(() => import("./committee/Manage"));
const NationalTeams = lazy(() => import("./national-teams/NationalTeams"));
const NationalSquad = lazy(() => import("./national-teams/Squad"));
const ManageNationalTeams = lazy(() => import("./national-teams/Manage"));
const SquadEditor = lazy(() => import("./national-teams/SquadEditor"));
const PlayerProfile = lazy(() => import("./player-profile/PlayerProfile"));
const EmailSettings = lazy(() => import("./reminders/EmailSettings"));
const Unsubscribe = lazy(() => import("./reminders/Unsubscribe"));
const Dashboard = lazy(() => import("./Dashboard"));
const PartnerReport = lazy(() => import("./partners/PartnerReport"));
const PaymentAccount = lazy(() => import("./payments/PaymentAccount"));
const PayOrder = lazy(() => import("./pay/PayOrder"));
const UploadPage = lazy(() => import("./upload/UploadPage"));
const ReceiptPage = lazy(() => import("./receipts/ReceiptPage"));
const LetterPage = lazy(() => import("./letters/LetterPage"));
const Home = lazy(() => import("./Home"));
const Login = lazy(() => import("./Login"));
const MergeAccounts = lazy(() => import("./MergeAccounts"));
const GuardianLink = lazy(() => import("./guardians/GuardianLink"));
const MergeList = lazy(() => import("./MergeList"));
const MergeRequest = lazy(() => import("./MergeRequest"));
const Registration = lazy(() => import("./Registration"));
const Help = lazy(() => import("./Help"));
const Legal = lazy(() => import("./Legal"));
const Policies = lazy(() => import("./policies/Policies"));
const Policy = lazy(() => import("./policies/Policy"));
const TermsAndConditions = lazy(() => import("./TermsAndConditions"));
const PrivacyPolicy = lazy(() => import("./PrivacyPolicy"));
const ContactUs = lazy(() => import("./ContactUs"));
const PaymentSetup = lazy(() => import("./payments/setup/PaymentSetup"));
const RazorpayGuide = lazy(() => import("./payments/RazorpayGuide"));
const Subscription = lazy(() => import("./subscription"));
const Vaccination = lazy(() => import("./Vaccination"));
const Accreditation = lazy(() => import("./accreditation/Accreditation"));
const CommentaryInfo = lazy(() => import("./CommentaryInfo"));
const Waiver = lazy(() => import("./Waiver"));
const CodeOfConduct = lazy(() => import("./CodeOfConduct"));
const UltimateCentralLogin = lazy(() => import("./UltimateCentralLogin"));
const RegisteredPlayerList = lazy(() => import("./RegisteredPlayerList"));
const ValidateTransactions = lazy(() => import("./ValidateTransactions"));
const Teams = lazy(() => import("./Teams"));
const ViewTeam = lazy(() => import("./teams/View"));
const EditTeam = lazy(() => import("./teams/Edit"));
const CreateTeam = lazy(() => import("./teams/Create"));
const MergeTeams = lazy(() => import("./team-merge/MergeTeams"));
const TournamentManager = lazy(() => import("./TournamentManager"));
const Tournaments = lazy(() => import("./Tournaments"));
const CalendarPage = lazy(() => import("./calendar/CalendarPage"));
const Tournament = lazy(() => import("./Tournament"));
const TeamRegistration = lazy(() => import("./TeamRegistration"));
const Roster = lazy(() => import("./roster/View"));
const TournamentRules = lazy(() => import("./TournamentRules"));
const TournamentVideos = lazy(() => import("./TournamentVideos"));
const Watch = lazy(() => import("./Watch"));
const TournamentSchedule = lazy(() => import("./TournamentSchedule"));
const TournamentStandings = lazy(() => import("./TournamentStandings"));
const TournamentLeaderboard = lazy(() => import("./tournament/Leaderboard"));
const TeamRegistrationHome = lazy(
  () => import("./registration/TeamRegistrationHome")
);
const TournamentTeam = lazy(() => import("./TournamentTeam"));
const EventEligibility = lazy(() => import("./eligibility/EventEligibility"));
const Error404 = lazy(() => import("./Error404"));
const CheckSubscriptions = lazy(() => import("./CheckSubscriptions"));
const CollegeID = lazy(() => import("./CollegeID"));
const AllSeries = lazy(() => import("./series/index"));
const Series = lazy(() => import("./series/Series"));
const SeriesRoster = lazy(() => import("./series/SeriesRoster"));
// const EditStats = lazy(() => import("./match/stats/EditStats"));
const EditStatsMin = lazy(() => import("./match/stats/EditMinStats"));
const ViewStats = lazy(() => import("./match/stats/ViewStats"));
const EmailInvitationHandler = lazy(
  () => import("./series/InvitationViaEmail")
);
// Ticket Pages
const Tickets = lazy(() => import("./ticket/Tickets"));
const CreateTicket = lazy(() => import("./ticket/CreateTicket"));
const ManageCategories = lazy(() => import("./ticket/ManageCategories"));
const TicketStats = lazy(() => import("./ticket/TicketStats"));
const TicketDetail = lazy(() => import("./ticket/TicketDetail"));

const filters = {
  id: /^\d+$/ // only allow numbers
};
// Election Pages
const ElectionManager = lazy(() => import("./election/ElectionManager"));
const ElectionsPage = lazy(() => import("./election/ElectionsPage"));
const ElectionPage = lazy(() => import("./election/ElectionPage"));

// Wrapped Pages
const Wrapped = lazy(() => import("./wrapped/Wrapped"));

// Forms Pages
const FormsList = lazy(() => import("./forms/FormsList"));
const FormView = lazy(() => import("./forms/FormView"));
const FormBuilder = lazy(() => import("./forms/FormBuilder"));
const FormResponses = lazy(() => import("./forms/FormResponses"));

const PowerRanking = lazy(() => import("./power-ranking/PowerRanking"));

// Simulation Pages
const PowerRankingSimulator = lazy(
  () => import("./simulations/PowerRankingSimulator")
);
const TournamentSimulator = lazy(
  () => import("./simulations/TournamentSimulator")
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60000, // 1 minute default stale time
      refetchOnWindowFocus: false,
      retry: false
    }
  }
});

if (process.env.NODE_ENV !== "production") window.__queryClient = queryClient;

export default function App() {
  const [store] = useStore();
  const location = useLocation();
  return (
    <QueryClientProvider client={queryClient}>
      <div class={store.theme === "dark" ? "dark" : ""}>
        <div class="flex min-h-screen flex-col bg-white dark:bg-gray-900">
          <Header />
          {/* <AnnouncementBanner
            text="New One-Tap Login Launched!"
            cta={{ text: "more", href: "/help" }}
          /> */}
          <section class="grow">
            <div
              class={clsx(
                "mx-auto max-w-screen-xl px-4 py-4 lg:px-6",
                // Home sets its own padding, to sit closer to the header.
                location.pathname === "/" ? "lg:py-0" : "lg:py-16"
              )}
            >
              <div class="text-gray-500 dark:text-gray-400 sm:text-lg">
                <Routes>
                  {/* Simple pages */}
                  <Route path="/" component={Home} />
                  <Route path="/about" component={About} />
                  <Route path="/announcements" component={Announcements} />
                  <UserRoute
                    path="/announcements/new"
                    component={AnnouncementEditor}
                    poster={true}
                  />
                  <UserRoute
                    path="/announcement/:slug/edit"
                    component={AnnouncementEditor}
                    poster={true}
                  />
                  <Route
                    path="/announcement/:slug"
                    component={AnnouncementDetail}
                  />
                  <Route path="/committees" component={Committees} />
                  {/* Static, so /committees/manage isn't read as a slug */}
                  <UserRoute
                    path="/committees/manage"
                    component={ManageCommittees}
                    admin={true}
                  />
                  <Route path="/committees/:slug" component={CommitteeDetail} />
                  <Route path="/national-teams" component={NationalTeams} />
                  {/* Static, so /national-teams/manage isn't read as a slug */}
                  <UserRoute
                    path="/national-teams/manage"
                    component={ManageNationalTeams}
                    nationalTeams={true}
                  />
                  <UserRoute
                    path="/national-teams/manage/:slug"
                    component={SquadEditor}
                    nationalTeams={true}
                  />
                  <Route
                    path="/national-teams/:slug"
                    component={NationalSquad}
                  />
                  <UserRoute path="/dashboard" component={Dashboard} />
                  <UserRoute
                    path="/settings/emails"
                    component={EmailSettings}
                  />
                  <Route
                    path="/reminders/unsubscribe"
                    component={Unsubscribe}
                  />
                  <UserRoute path="/pay/:orderId" component={PayOrder} />
                  <UserRoute path="/upload/:token" component={UploadPage} />
                  <UserRoute path="/receipts/:id" component={ReceiptPage} />
                  <UserRoute path="/letters/:id" component={LetterPage} />
                  <Route path="/verify/:token" component={LetterPage} />
                  <UserRoute
                    path="/payments/setup/:token"
                    component={PaymentSetup}
                  />
                  <UserRoute
                    path="/payments/:slug/setup"
                    component={PaymentSetup}
                  />
                  <UserRoute
                    path="/payments/:slug"
                    component={PaymentAccount}
                  />
                  <UserRoute path="/partners" component={PartnerReport} />
                  {/* Login related routes */}
                  <Route path="/login" component={Login} />
                  <UserRoute path="/merge-accounts" component={MergeList} />
                  <UserRoute
                    path="/merge-accounts/new"
                    component={MergeRequest}
                  />
                  <Route
                    path="/merge-accounts/:token"
                    component={MergeAccounts}
                  />
                  <Route path="/guardian/:token" component={GuardianLink} />
                  {/* Series routes */}
                  <Route path="/series" component={AllSeries} />
                  <Route path="/series/:slug" component={Series} />
                  <Route
                    path="/series/:series_slug/team/:team_slug"
                    component={SeriesRoster}
                  />
                  {/* Tournament Public Routes */}
                  <Route path={"/tournaments"} component={Tournaments} />
                  <Route path={"/calendar"} component={CalendarPage} />
                  <Route path="/watch" component={Watch} />
                  <Route path={"/tournament/:slug"} component={Tournament} />
                  <Route
                    path={"/tournament/:slug/register/"}
                    component={TeamRegistration}
                  />
                  <Route
                    path={"/tournament/:slug/schedule"}
                    component={TournamentSchedule}
                  />
                  <Route
                    path={"/tournament/:slug/standings"}
                    component={TournamentStandings}
                  />
                  <Route
                    path={"/tournament/:slug/leaderboard"}
                    component={TournamentLeaderboard}
                  />
                  <Route
                    path={"/tournament/:slug/rules"}
                    component={TournamentRules}
                  />
                  <Route
                    path={"/tournament/:slug/videos"}
                    component={TournamentVideos}
                  />
                  <UserRoute
                    path="/tournament/:slug/eligibility"
                    component={EventEligibility}
                  />
                  <UserRoute
                    path="/tournament/:slug/team/:team_slug/registration"
                    component={TeamRegistrationHome}
                  />
                  <Route
                    path={"/tournament/:tournament_slug/team/:team_slug"}
                    component={TournamentTeam}
                  />
                  <Route
                    path="/tournament/:tournamentSlug/match/:matchId/live"
                    component={ViewStats}
                  />
                  <Route
                    path="/invitation/accept"
                    component={EmailInvitationHandler}
                  />
                  <Route
                    path="/invitation/decline"
                    component={EmailInvitationHandler}
                  />
                  {/* Team Public Routes */}
                  <Route path={"/teams"} component={Teams} />
                  <Route path={"/team/:slug"} component={ViewTeam} />
                  <Route path={"/player/:slug"} component={PlayerProfile} />
                  {/* Team Private Routes */}
                  <UserRoute path="/teams/new" component={CreateTeam} />
                  <UserRoute path="/team/:slug/edit" component={EditTeam} />
                  <UserRoute path="/team/:slug/merge" component={MergeTeams} />
                  {/* Roster Public Route */}
                  <Route
                    path={"/tournament/:tournament_slug/team/:team_slug/roster"}
                    component={Roster}
                  />
                  {/* Registration routes */}
                  <UserRoute path="/registration/me" component={Registration} />
                  <UserRoute
                    path="/edit/registration/:playerId"
                    component={Registration}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/registration/others"
                    element={<Registration others={true} />}
                  />
                  <UserRoute
                    path="/registration/ward"
                    element={<Registration ward={true} />}
                  />
                  <Route path="/help" component={Help} />
                  <Route path="/guides/razorpay" component={RazorpayGuide} />
                  <Route path="/legal" component={Legal} />
                  <Route path="/policy" component={Policies} />
                  <Route path="/policy/:slug" component={Policy} />
                  <Route
                    path="/terms-and-conditions"
                    component={TermsAndConditions}
                  />
                  <Route path="/privacy-policy" component={PrivacyPolicy} />
                  <Route
                    path="/partners/shared/:token"
                    component={() => <PartnerReport shared />}
                  />
                  <Route path="/contact-us" component={ContactUs} />
                  {/* Subscription, vaccination, waiver, etc. */}
                  <UserRoute
                    path="/subscription/group"
                    component={Subscription}
                  />
                  <UserRoute
                    path="/subscription/:playerId"
                    component={Subscription}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/vaccination/:playerId"
                    component={Vaccination}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/accreditation/:playerId"
                    component={Accreditation}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/college-id/:playerId"
                    component={CollegeID}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/waiver/:playerId"
                    component={Waiver}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/code-of-conduct/:playerId"
                    component={CodeOfConduct}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/uc-login/:playerId"
                    component={UltimateCentralLogin}
                    matchFilters={filters}
                  />
                  <UserRoute
                    path="/commentary-info/:playerId"
                    component={CommentaryInfo}
                    matchFilters={filters}
                  />
                  {/* Admin routes */}
                  <UserRoute
                    path="/players"
                    component={RegisteredPlayerList}
                    admin={true}
                  />
                  <UserRoute
                    path="/validate-transactions"
                    component={ValidateTransactions}
                    admin={true}
                  />
                  <UserRoute
                    path="/check-subscriptions"
                    component={CheckSubscriptions}
                    admin={true}
                  />
                  <UserRoute
                    path="/tournament-manager"
                    component={TournamentManager}
                    staffOrDirector={true}
                  />
                  {/* <UserRoute
                    path="/tournament/:tournamentSlug/match/:matchId/edit-stats"
                    component={EditStats}
                  /> */}
                  <UserRoute
                    path="/tournament/:tournamentSlug/match/:matchId/edit-stats-min"
                    component={EditStatsMin}
                  />
                  {/* Ticket public routes */}
                  <Route path="/tickets" component={Tickets} />
                  {/* Ticket private routes */}
                  <UserRoute path="/tickets/new" component={CreateTicket} />
                  {/* Static, so /tickets/manage and /tickets/stats aren't read as an id */}
                  <UserRoute
                    path="/tickets/manage"
                    component={ManageCategories}
                    admin={true}
                  />
                  <UserRoute
                    path="/tickets/stats"
                    component={TicketStats}
                    admin={true}
                  />
                  <UserRoute
                    path="/tickets/:id"
                    component={TicketDetail}
                    matchFilters={filters}
                  />
                  {/* Election public routes */}
                  <Route path="/elections" component={ElectionsPage} />
                  <Route path="/election/:id" component={ElectionPage} />
                  {/* Election private routes */}
                  <UserRoute
                    path="/election-manager"
                    component={ElectionManager}
                    admin={true}
                  />
                  {/* Wrapped */}
                  <UserRoute path="/wrapped" component={Wrapped} />
                  {/* Forms */}
                  <UserRoute path="/forms" component={FormsList} />
                  <UserRoute
                    path="/forms/new"
                    component={FormBuilder}
                    creator={true}
                  />
                  <UserRoute path="/forms/:slug" component={FormView} />
                  <UserRoute
                    path="/forms/:slug/edit"
                    component={FormBuilder}
                    creator={true}
                  />
                  <UserRoute
                    path="/forms/:slug/responses"
                    component={FormResponses}
                    creator={true}
                  />
                  <Route path="/power-ranking" component={PowerRanking} />
                  {/* Simulations */}
                  <Route
                    path="/simulations/power-ranking"
                    component={PowerRankingSimulator}
                  />
                  <Route
                    path="/simulations/tournament"
                    component={TournamentSimulator}
                  />
                  <Route path="*" component={Error404} />
                </Routes>
              </div>
            </div>
          </section>
          <ScrollUpButton />
          <HelpButton />
          <Footer />
        </div>
      </div>
    </QueryClientProvider>
  );
}
