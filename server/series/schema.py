from collections import Counter
from datetime import date

from ninja import ModelSchema, Schema

from server.schema import (
    PlayerMinSchema,
    PlayerTinySchema,
    RegistrationCount,
    TeamMinSchema,
    UserNameSchema,
)
from server.utils import today

from .models import Series, SeriesRegistration, SeriesRosterInvitation


class SeriesSchema(ModelSchema):
    teams: list[TeamMinSchema]

    type: str

    @staticmethod
    def resolve_type(series: Series) -> str:
        return str(Series.Type._value2member_map_[series.type]._label_)  # type: ignore[attr-defined]

    category: str

    @staticmethod
    def resolve_category(series: Series) -> str:
        return str(Series.Category._value2member_map_[series.category]._label_)  # type: ignore[attr-defined]

    reg_count: list[RegistrationCount]

    @staticmethod
    def resolve_reg_count(series: Series) -> list[RegistrationCount]:
        # Counted from the rows, so a caller can prefetch them for many series at once.
        counts = Counter(r.team_id for r in series.seriesregistration_set.all())
        return [
            RegistrationCount(team_id=team.id, count=counts[team.id]) for team in series.teams.all()
        ]

    class Meta:
        model = Series
        fields = "__all__"


class SeriesMinSchema(ModelSchema):
    type: str
    category: str

    @staticmethod
    def resolve_type(series: Series) -> str:
        return str(Series.Type._value2member_map_[series.type]._label_)  # type: ignore[attr-defined]

    @staticmethod
    def resolve_category(series: Series) -> str:
        return str(Series.Category._value2member_map_[series.category]._label_)  # type: ignore[attr-defined]

    class Meta:
        model = Series
        fields = ["name", "slug", "start_date", "end_date"]


class TournamentSeriesSchema(ModelSchema):
    """A series as a tournament sends it: without its teams and their counts."""

    type: str
    category: str

    @staticmethod
    def resolve_type(series: Series) -> str:
        return SeriesMinSchema.resolve_type(series)

    @staticmethod
    def resolve_category(series: Series) -> str:
        return SeriesMinSchema.resolve_category(series)

    class Meta:
        model = Series
        exclude = ["teams"]


class SeriesCreateSchema(Schema):
    start_date: date
    end_date: date
    name: str
    type: str
    category: str
    series_roster_max_players: int
    event_min_players_male: int
    event_min_players_female: int
    event_max_players_male: int
    event_max_players_female: int
    player_transfer_window_start_date: date | None = None
    player_transfer_window_end_date: date | None = None
    season_id: int | None = None


class SeriesRosterInvitationCreateSchema(Schema):
    to_player_id: int
    expires_on: date | None = None
    role: str | None = None


class SeriesRosterInvitationSchema(ModelSchema):
    from_user: UserNameSchema
    to_player: PlayerTinySchema
    team: TeamMinSchema

    @staticmethod
    def resolve_status(invitation: SeriesRosterInvitation) -> str:
        # Nothing flips a lapsed invitation to Expired, so say so here.
        if (
            invitation.status == SeriesRosterInvitation.Status.PENDING
            and invitation.expires_on < today()
        ):
            return SeriesRosterInvitation.Status.EXPIRED
        return invitation.status

    class Meta:
        model = SeriesRosterInvitation
        exclude = ["series"]


class SeriesInvitationDetailsSchema(SeriesRosterInvitationSchema):
    """What the email link shows before anyone answers: the invitation and its series."""

    series_name: str

    @staticmethod
    def resolve_series_name(invitation: SeriesRosterInvitation) -> str:
        return invitation.series.name


class AddOrRemoveTeamSeriesRegistrationSchema(Schema):
    team_slug: str


class SeriesRegistrationSchema(ModelSchema):
    team: TeamMinSchema
    player: PlayerTinySchema

    class Meta:
        model = SeriesRegistration
        fields = "__all__"


class SeriesTeamRosterSchema(ModelSchema):
    player: PlayerMinSchema

    class Meta:
        model = SeriesRegistration
        # role lets the roster page list non-playing staff apart from players.
        fields = ["id", "player", "role"]


class SeriesRegistrationAddSchema(Schema):
    player_id: int


class SeriesRegistrationRoleSchema(Schema):
    role: str
