# https://docs.djangoproject.com/en/5.0/topics/db/models/#organizing-models-in-a-package

from server.accreditation.models import (  # noqa: F401
    Accreditation,
)
from server.ai.models import AISuggestion  # noqa: F401
from server.announcements.models import (  # noqa: F401
    Announcement,
)
from server.calendars.models import CalendarFeed  # noqa: F401
from server.committee.models import (  # noqa: F401
    Committee,
    Role,
    TicketRoute,
)
from server.core.models import (  # noqa: F401
    CollegeId,
    CommentaryInfo,
    Guardianship,
    OTPAttempt,
    Player,
    Team,
    UCPerson,
    User,
    Vaccination,
)
from server.duplicates.players.models import (  # noqa: F401
    AccountMerge,
    ClusterEvent,
    ClusterMember,
    DuplicateCluster,
    EmailAlias,
)
from server.duplicates.teams.models import (  # noqa: F401
    TeamDuplicateNotice,
    TeamMerge,
    TeamNotDuplicate,
    TeamSlugRedirect,
)
from server.election.models import (  # noqa: F401
    Candidate,
    Election,
    ElectionResult,
    EligibleVoter,
    RankedVote,
    RankedVoteChoice,
    VoterVerification,
)
from server.forms.models import (  # noqa: F401
    Form,
    FormResponse,
)
from server.mcp.models import McpNonce  # noqa: F401
from server.national_teams.models import (  # noqa: F401
    InternationalEvent,
    Squad,
    SquadMember,
)
from server.partners.models import (  # noqa: F401
    Partner,
    PartnerClickDay,
    TournamentPartner,
    TournamentVisitDay,
)
from server.payment_account.models import (  # noqa: F401
    PaymentAccount,
    PaymentAccountCheck,
    PaymentAccountInvite,
)
from server.receipts.models import (  # noqa: F401
    Receipt,
    ReceiptSequence,
)
from server.registration.models import (  # noqa: F401
    RosterEntry,
    RosterMove,
    RosterSwap,
    RosterWindowException,
)
from server.reminders.models import (  # noqa: F401
    PausedTournament,
    ReminderOptOut,
    ReminderSent,
)
from server.season.models import (  # noqa: F401
    Season,
)
from server.series.models import (  # noqa: F401
    Series,
    SeriesRegistration,
    SeriesRosterInvitation,
)
from server.servicerequests.models import (  # noqa: F401
    ServiceRequest,
)
from server.subscription.models import (  # noqa: F401
    Subscription,
)
from server.task.models import (  # noqa: F401
    Task,
)
from server.ticket.models import (  # noqa: F401
    Ticket,
    TicketAction,
    TicketAIReply,
    TicketCategory,
    TicketMessage,
    TicketQuestion,
)
from server.tournament.models import (  # noqa: F401
    Bracket,
    CrossPool,
    Event,
    EventRosterInvitation,
    Match,
    MatchEvent,
    MatchScore,
    MatchStats,
    Pool,
    PositionPool,
    Registration,
    SpiritScore,
    Tournament,
    TournamentField,
    UCRegistration,
)
from server.tournament_agent.models import (  # noqa: F401
    AgentProposal,
    AgentQuestion,
    TournamentAgentMessage,
    TournamentAgentSession,
)
from server.transaction.models import (  # noqa: F401
    ManualTransaction,
    PhonePeTransaction,
    RazorpayTransaction,
)
from server.videos.models import (  # noqa: F401
    Video,
    VideoLink,
    VideoRejection,
    YouTubeChannel,
)
from server.wrapped.models import (  # noqa: F401
    PlayerWrapped,
)
