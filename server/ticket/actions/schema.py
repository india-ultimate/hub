from datetime import datetime
from typing import Any

from ninja import Schema


class ActionFieldSchema(Schema):
    key: str
    kind: str
    label: str
    required: bool
    choices: list[tuple[str, str]]
    many: bool


class ActionOptionSchema(Schema):
    key: str
    label: str
    default: bool


class ActionKindSchema(Schema):
    kind: str
    label: str
    verb: str
    description: str
    irreversible: bool
    agent_may_prepare: bool
    fields: list[ActionFieldSchema]
    options: list[ActionOptionSchema]


class LookupItemSchema(Schema):
    # An order's id is Razorpay's string
    id: int | str
    label: str


class ActionChangeSchema(Schema):
    label: str
    before: str
    after: str
    staff_only: bool


class ActionCheckSchema(Schema):
    level: str
    text: str
    staff_only: bool


class CardOptionSchema(Schema):
    key: str
    label: str
    value: bool
    disabled_reason: str


class TicketActionSchema(Schema):
    id: int
    kind: str
    label: str
    verb: str
    irreversible: bool
    status: str
    source: str
    title: str
    changes: list[ActionChangeSchema]
    # None for the ticket's creator: these are for its handlers only
    money: list[str] | None
    emails: list[str] | None
    checks: list[ActionCheckSchema]
    options: list[CardOptionSchema] | None
    params: dict[str, Any] | None
    labels: dict[str, str | list[str | None]] | None
    result: list[Any] | None
    last_error: str
    prepared_by_name: str | None
    run_by_name: str | None
    run_at: datetime | None
    dismissed_at: datetime | None
    can_run: bool
    cannot_run_reason: str
    created_at: datetime


class TicketQuestionSchema(Schema):
    id: int
    intro: str
    fields: list[dict[str, Any]]
    status: str
    answers: dict[str, Any]
    answered_at: datetime | None
    created_at: datetime


class ActionPrepareSchema(Schema):
    kind: str
    params: dict[str, Any] = {}


class ActionEditSchema(Schema):
    params: dict[str, Any]


class ActionOptionsSchema(Schema):
    options: dict[str, bool]


class ActionRunSchema(Schema):
    options: dict[str, bool] = {}


class QuestionAnswerSchema(Schema):
    answers: dict[str, Any]
