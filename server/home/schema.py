import datetime

from ninja import Schema


class TileSchema(Schema):
    value: int
    label: str


class FactSchema(Schema):
    family: str
    value: str
    label: str
    detail: str
    link: str | None = None


class StatsSchema(Schema):
    first_year: int | None
    wrapped_year: int | None
    mcp_enabled: bool
    tiles: list[TileSchema]
    facts: list[FactSchema]


class TeamRefSchema(Schema):
    name: str
    slug: str | None


class ChampionSchema(Schema):
    title: str
    slug: str | None
    city: str
    end_date: datetime.date
    team_count: int
    first: TeamRefSchema
    second: TeamRefSchema | None
    third: TeamRefSchema | None
    spirit: TeamRefSchema | None
    final: list[int] | None


class LeaderSchema(Schema):
    name: str
    slug: str | None
    team_name: str | None
    team_slug: str | None
    value: int


class SpiritLeaderSchema(Schema):
    name: str
    slug: str | None
    games: int
    value: float


class LeadersSchema(Schema):
    year: int
    years: dict[str, int]
    goals: list[LeaderSchema]
    assists: list[LeaderSchema]
    blocks: list[LeaderSchema]
    spirit: list[SpiritLeaderSchema]


class ContributorSchema(Schema):
    login: str
    name: str | None
    avatar_url: str
    html_url: str


class FavouriteTargetSchema(Schema):
    name: str
    slug: str | None
    assists: int


class BestTournamentSchema(Schema):
    title: str
    slug: str | None
    goals: int


class SeasonSchema(Schema):
    year: int
    goals: int
    assists: int
    blocks: int
    mvp: int
    msp: int
    favourite_target: FavouriteTargetSchema | None
    best_tournament: BestTournamentSchema | None
    streak: int


class FallbackSchema(Schema):
    code: str
    label: str
    count: int


class CityCountSchema(Schema):
    key: str
    label: str
    count: int


class BusiestTeamSchema(Schema):
    name: str
    slug: str | None
    city: str | None
    games: int


class TeamFacetsSchema(Schema):
    total: int
    types: dict[str, int]
    fallback: FallbackSchema | None
    cities: list[CityCountSchema]
    year: int
    most_games: list[BusiestTeamSchema]
