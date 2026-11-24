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
