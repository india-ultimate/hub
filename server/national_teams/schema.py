import datetime
from typing import Literal, Self

from ninja import Field, Schema
from pydantic import model_validator


class EventSchema(Schema):
    slug: str
    name: str
    start_date: datetime.date
    end_date: datetime.date | None
    location: str
    surface: str
    wfdf_url: str | None


class SquadSchema(Schema):
    slug: str
    name: str
    division: str
    age: str
    surface: str
    placing: int | None
    member_count: int
    event: EventSchema


class PublicPlayerSchema(Schema):
    slug: str
    full_name: str


class PublicMemberSchema(Schema):
    name: str
    role: str
    jersey: int | None
    games: int | None
    goals: int | None
    assists: int | None
    player: PublicPlayerSchema | None


class SquadDetailSchema(SquadSchema):
    members: list[PublicMemberSchema]


class PlayerPickSchema(Schema):
    id: int
    slug: str | None
    full_name: str
    city: str
    state: str
    birth_year: int


class ManageMemberSchema(Schema):
    id: int
    name: str
    role: str
    jersey: int | None
    status: str
    set_by_editor: bool
    player: PlayerPickSchema | None
    candidates: list[PlayerPickSchema]


class ManageSquadSchema(SquadSchema):
    members: list[ManageMemberSchema]


class ManageSquadSummarySchema(Schema):
    slug: str
    name: str
    placing: int | None
    member_count: int
    needs_work: int


class ManageEventSchema(EventSchema):
    squads: list[ManageSquadSummarySchema]


class EventInSchema(Schema):
    name: str = Field(max_length=100)
    start_date: datetime.date
    end_date: datetime.date | None = None
    location: str = Field("", max_length=200)
    surface: Literal["Grass", "Beach", "Indoor"]
    wfdf_url: str | None = None

    @model_validator(mode="after")
    def dates_in_order(self) -> Self:
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("End date is before the start date")
        return self


class SquadInSchema(Schema):
    division: Literal["Mixed", "Open", "Women's"]
    age: Literal["Open", "U17", "U20", "U24", "Masters", "Grand Masters", "Great Grand Masters"]
    placing: int | None = Field(None, ge=1, le=999)


Role = Literal[
    "Player", "Captain", "Spirit Captain", "Coach", "Assistant Coach", "Manager", "Physio"
]


class MemberInSchema(Schema):
    player_id: int | None = None
    status: Literal["none", "name_only", "auto"] | None = None
    role: Role | None = None
    jersey: int | None = Field(None, ge=1, le=99)
    name: str | None = Field(None, max_length=150)


class MemberCreateSchema(Schema):
    name: str = Field(max_length=150)
    role: Role = "Player"
    jersey: int | None = Field(None, ge=1, le=99)
    player_id: int | None = None


class PasteInSchema(Schema):
    text: str = Field(max_length=20000)


class InvalidLineSchema(Schema):
    line: str
    reason: str


class PasteResultSchema(Schema):
    added: list[ManageMemberSchema]
    already_in_squad: list[str]
    invalid: list[InvalidLineSchema]


class ImportInSchema(Schema):
    url: str


class ImportReportSchema(Schema):
    event_slug: str | None
    created: list[str]
    updated: list[str]
    counts: dict[str, int]
    skipped: list[str]
    missing: list[str]
    error: str | None
