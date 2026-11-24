import datetime

from ninja import Schema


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
