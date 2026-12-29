"""What an action is: its inputs, its preview of the change, and the change itself.

Every word a card shows comes from an action's code reading the database; the
agent only ever supplies a kind and the params.
"""

import datetime
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, ClassVar, Literal

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models

from server.core.models import User
from server.ticket.models import Ticket

TEXT_MAX_LENGTH = 2000


class FieldKind(StrEnum):
    EVENT = "event"
    TEAM = "team"
    PLAYER = "player"
    REGISTRATION = "registration"
    ORDER = "order"
    SERVICE_REQUEST = "service_request"
    SERIES = "series"
    TEXT = "text"
    EMAIL = "email"
    DATE = "date"
    CHOICE = "choice"
    BOOL = "bool"


# Kinds whose value is a row's integer id. An order's id is Razorpay's, a string.
ID_KINDS = {
    FieldKind.EVENT,
    FieldKind.TEAM,
    FieldKind.PLAYER,
    FieldKind.REGISTRATION,
    FieldKind.SERVICE_REQUEST,
    FieldKind.SERIES,
}

# What a question may ask the asker to type: never an id, which only staff look up
QUESTION_KINDS = {FieldKind.TEXT, FieldKind.EMAIL, FieldKind.DATE, FieldKind.CHOICE}


def recipient(user: User, role: str) -> str:
    """One line of a card's email list: the person by name, then why they hear."""
    return f"{user.get_full_name() or 'Unnamed account'} ({role})"


@dataclass(frozen=True)
class Field:
    key: str
    kind: FieldKind
    label: str
    required: bool = True
    choices: tuple[tuple[str, str], ...] = ()
    # A list of ids of `kind`, such as several players to take off one roster
    many: bool = False


# The most ids a many field takes
MANY_MAX = 30


@dataclass(frozen=True)
class Option:
    """A choice staff make on the card, such as whether to refund."""

    key: str
    label: str
    default: bool


@dataclass
class Change:
    label: str
    before: str
    after: str
    staff_only: bool = False


@dataclass
class Check:
    level: Literal["ok", "warn", "block"]
    text: str
    staff_only: bool = False


@dataclass
class Preview:
    title: str
    changes: list[Change]
    money: list[str]
    # Who gets an email, by role, never the address
    emails: list[str]
    checks: list[Check]
    # For the ticket message: names but no money or contact details on a private
    # ticket, no names at all on a public one
    public_summary: str
    generic_summary: str
    # Options that can't be turned on now, and why
    disabled_options: dict[str, str] = field(default_factory=dict)


@dataclass
class RunResult:
    lines: list[str]
    changed: list[models.Model]
    # Set when part of the run failed after the data changed, such as a refund
    error: str = ""


class ActionInvalid(Exception):  # noqa: N818 — a refusal, named in the plan
    """Params that don't make a card: a missing field, a wrong id, no standing."""


class Action:
    kind: ClassVar[str]
    label: ClassVar[str]
    verb: ClassVar[str]
    description: ClassVar[str]
    fields: ClassVar[tuple[Field, ...]]
    options: ClassVar[tuple[Option, ...]] = ()
    # Django permissions staff need on top of is_staff, and more for an option when on
    permissions: ClassVar[tuple[str, ...]]
    option_permissions: ClassVar[dict[str, tuple[str, ...]]] = {}
    irreversible: ClassVar[bool] = False
    agent_may_prepare: ClassVar[bool] = True
    # The guide section with the steps self_serve gives, for the agent to cite
    guide_section: ClassVar[str] = ""

    def resolve(self, params: dict[str, Any]) -> Any:
        """The rows `params` name. Raises ActionInvalid when one is missing."""
        raise NotImplementedError

    def may_request(self, asker: User, objs: Any) -> str | None:
        """Why `asker` can't ask for this, if they can't. Checked on agent cards only."""
        return "Only staff can prepare this."

    def self_serve(self, asker: User, objs: Any) -> str | None:
        """The steps for `asker` to make this exact change on Hub themselves, when
        Hub's own page for it would take it from them now."""
        return None

    def self_serve_before_asking(self, asker: User, params: dict[str, Any]) -> str | None:
        """self_serve's steps when `params` lack what the agent asks for, such as who
        comes in: only the checks that don't need it. May raise when params fall short."""
        return None

    def agent_refusal(self, objs: Any, ticket: Ticket) -> str | None:
        """Why the agent can't prepare this on `ticket`, if it can't. Agent cards only."""
        return None

    def preview(self, objs: Any, options: dict[str, bool], ticket: Ticket) -> Preview:
        """What a run would do now. Reads the database, never the network."""
        raise NotImplementedError

    def run(self, objs: Any, options: dict[str, bool], staff: User, ticket: Ticket) -> RunResult:
        raise NotImplementedError


ACTIONS: dict[str, Action] = {}


def register(cls: type[Action]) -> type[Action]:
    ACTIONS[cls.kind] = cls()
    return cls


def clean_value(spec: Field, value: Any) -> Any:
    """`value` in its canonical form for `spec`. Raises ValueError when it doesn't fit."""
    if spec.many:
        if not isinstance(value, list) or not 0 < len(value) <= MANY_MAX:
            raise ValueError
        # Sorted without repeats, so the same ids always store the same params
        return sorted({clean_value(replace(spec, many=False), one) for one in value})
    if spec.kind in ID_KINDS:
        # bool is an int, and True must not become row 1
        if isinstance(value, bool) or not isinstance(value, int | str) or int(value) <= 0:
            raise ValueError
        return int(value)
    if spec.kind == FieldKind.BOOL:
        if isinstance(value, bool):
            return value
        if value in ("true", "false"):
            return value == "true"
        raise ValueError
    if not isinstance(value, str | int):
        raise ValueError
    text = str(value).strip()
    if spec.kind == FieldKind.DATE:
        return datetime.date.fromisoformat(text).isoformat()
    if spec.kind == FieldKind.EMAIL:
        try:
            validate_email(text)
        except ValidationError as e:
            raise ValueError from e
        return text.lower()
    if spec.kind == FieldKind.CHOICE and text not in dict(spec.choices):
        raise ValueError
    if len(text) > TEXT_MAX_LENGTH:
        raise ValueError
    return text


def clean_values(specs: tuple[Field, ...], raw: dict[str, Any]) -> dict[str, Any]:
    """`raw` checked against `specs`, unknown keys dropped. Raises ActionInvalid."""
    clean: dict[str, Any] = {}
    for spec in specs:
        value = raw.get(spec.key)
        if isinstance(value, str) and not value.strip():
            value = None
        if value is None:
            if spec.required:
                raise ActionInvalid(f"{spec.label} is needed.")
            continue
        try:
            clean[spec.key] = clean_value(spec, value)
        except (TypeError, ValueError) as e:
            raise ActionInvalid(f"{spec.label} isn't valid.") from e
    return clean


def clean_params(action: Action, raw: dict[str, Any]) -> dict[str, Any]:
    return clean_values(action.fields, raw)


def question_fields(specs: list[dict[str, Any]]) -> tuple[Field, ...]:
    """A question's stored fields ({key, label, help, kind, options?, required?}) as
    specs to check answers against. Raises ActionInvalid for anything else."""
    try:
        fields = tuple(
            Field(
                spec["key"],
                FieldKind(spec["kind"]),
                spec["label"],
                spec.get("required", True),
                tuple((option, option) for option in spec.get("options", [])),
            )
            for spec in specs
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ActionInvalid("This question can't be answered.") from e
    if any(spec.kind not in QUESTION_KINDS for spec in fields):
        raise ActionInvalid("This question can't be answered.")
    return fields
