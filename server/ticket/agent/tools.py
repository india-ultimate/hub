"""The read-only lookups the ticket agent can make, all bound to the ticket's creator.

A "general" lookup is one any signed-in member would get, so it may feed the public
part of the reply. Everything else is "personal" and about the creator alone.
"""

import json
import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from django.conf import settings
from django.db.models import Q
from django.http import HttpRequest
from django.test.client import RequestFactory
from django.utils import timezone

import server.mcp.tools  # noqa: F401
from server.core.models import Player, User
from server.forms.models import Form
from server.mcp.auth import TokenInfo
from server.mcp.private import scrub
from server.mcp.registry import TOOLS, Tool, ToolContext, validate
from server.receipts.models import Receipt
from server.receipts.money import rupees
from server.registration.models import RosterEntry
from server.series.models import Series, SeriesRosterInvitation
from server.servicerequests.models import ServiceRequest, ServiceRequestType
from server.ticket.actions.base import ACTIONS, QUESTION_KINDS
from server.ticket.actions.roster import payment_line
from server.ticket.assist import MAX_REPLY_LENGTH, _people, similar_resolved
from server.ticket.models import Ticket
from server.tournament.models import Event, Match, Registration, Tournament
from server.transaction.models import RazorpayTransaction
from server.utils import KOLKATA

logger = logging.getLogger(__name__)

Kind = Literal["general", "personal"]
Result = tuple[str, Kind, str, Any]  # label, kind, url, data

GENERAL = ("search", "get_tournament", "get_match")
HUB_TOOLS = (
    "whoami",
    "get_readiness",
    "list_my_payments",
    "get_documents",
    "get_membership_options",
    "get_my_stats",
    "list_series_invitations",
    "list_forms",
    "get_form",
    "get_team_registration",
    "list_team_events",
    *GENERAL,
)
# Lookups only an agent that may prepare cards gets: they name other people
ACTION_HUB_TOOLS = ("get_series_roster",)
PERSONAL = {
    "whoami": ("Your account", "/dashboard"),
    "get_readiness": ("Your readiness", "/dashboard"),
    "list_my_payments": ("Your payments", "/dashboard"),
    "get_documents": ("Your documents", "/dashboard"),
    "get_membership_options": ("Membership options", "/dashboard"),
    "get_my_stats": ("Your playing stats", "/dashboard"),
    "list_series_invitations": ("Your series invitations", "/dashboard"),
    "list_forms": ("Hub forms", "/forms"),
    "get_form": ("Hub form", "/forms"),
    "get_team_registration": ("Your team's registration", "/dashboard"),
    "list_team_events": ("Your teams' events", "/dashboard"),
    "get_series_roster": ("Your team's series roster", "/series"),
}
# The arguments that pick a person: the model never gets them, the creator is filled in.
PERSON = ("player_id", "player_ids")
# Team registration without what names or counts the team's players.
TEAM_KEYS = (
    "team_id",
    "team_slug",
    "event_slug",
    "all_set",
    "viewer",
    "steps",
    "current_step",
    "event",
    "team_fee",
)
# A step's detail and callout count the players who still have something to do.
STEP_KEYS = ("key", "title", "state")
SEARCH_KINDS = ["team", "tournament", "series"]
# The leaderboard view names players.
VIEWS = ["overview", "schedule", "standings", "spirit"]
# Hub's own descriptions of these offer what is left out here.
DESCRIPTIONS = {
    "search": "Find teams, tournaments and series by name.",
    "get_tournament": (
        "A tournament by event_slug. view=overview (default): dates, status, location, teams. "
        "schedule: every match with match_id, time, field, teams and score; narrow with "
        "team_slug and day (YYYY-MM-DD). standings: pool and bracket tables and the seeding. "
        "spirit: spirit ranking."
    ),
    "get_series_roster": (
        "One of the asker's teams' series roster, by series and team slug: series_id and "
        "team_id for prepare_action, each member's player_id, and pending or expired "
        "invitations. Only for a team the asker administers."
    ),
}

MAX_TEXT = 12000
OLD_TICKET = timedelta(days=365)
CUT = "\n[cut: too long to show in full]"
MAX_LINES = 200
MAX_HITS = 30
MAX_LINE = 200
CODE = {"server": (".py",), "frontend/src": (".js", ".jsx", ".md")}
BLOCKED = ("tests", "migrations", "management", "settings", "secret", ".env")
INSTANT = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?")
# Match times are stored as if UTC, but their digits are already India time (see ist_now).
WALL_CLOCK = "time"


@dataclass
class Lookup:
    id: str
    label: str
    kind: Kind
    url: str
    text: str
    ok: bool
    # Whose names may appear in text, for the caller to mask.
    people: list[User] = field(default_factory=list)
    # The part of text that may support a fact, when not all of it may.
    support: str | None = None


class RefusedError(Exception):
    pass


def _object(required: list[str] | None = None, **properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


TEXT = {"type": "string"}
PARTS = {
    "type": "array",
    "items": _object(text=TEXT, sources={"type": "array", "items": TEXT}),
}
EXTRA: dict[str, tuple[str, dict[str, Any]]] = {
    "search_tickets": (
        (
            "Resolved help tickets like the query, with the team's replies: public ones and "
            "the asker's own private ones."
        ),
        _object(query={"type": "string", "minLength": 3, "maxLength": 200}),
    ),
    "search_code": (
        f"Lines of Hub's code containing the query, ignoring case. At most {MAX_HITS} hits.",
        _object(query={"type": "string", "minLength": 3, "maxLength": 100}),
    ),
    "read_code": (
        f"Lines start to end of a file found by search_code, at most {MAX_LINES}.",
        _object(
            path={"type": "string", "maxLength": 300},
            start={"type": "integer", "minimum": 1},
            end={"type": "integer", "minimum": 1},
        ),
    ),
    "submit_answer": (
        (
            "Post the reply. public is shown to everyone who can see the ticket, private only "
            "to the asker and staff. Each is a list of sentences, each with its text and its "
            "sources: guide section or lookup ids."
        ),
        _object(public=PARTS, private=PARTS),
    ),
    "abstain": ("Post no reply.", _object(reason=TEXT)),
}
MAX_AI_CARDS = 3
MAX_QUESTION_FIELDS = 5
QUESTION_FIELD = _object(
    ["key", "label", "help", "kind"],
    key={"type": "string", "minLength": 1, "maxLength": 40},
    label={"type": "string", "minLength": 1, "maxLength": 100},
    help={"type": "string", "maxLength": 200},
    kind={"type": "string", "enum": sorted(QUESTION_KINDS)},
    options={"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 100}},
)
# A property named like _object's own argument
QUESTION_FIELD["properties"]["required"] = {"type": "boolean"}


def action_shapes() -> dict[str, tuple[str, dict[str, Any]]]:
    """The tools that prepare a card or ask the asker, for kinds the agent may prepare."""
    kinds = {kind: action for kind, action in ACTIONS.items() if action.agent_may_prepare}
    listed = "\n".join(
        f"- {kind}: {action.description} params: "
        + ", ".join(
            f"{spec.key} ({spec.kind}{' ids, a list' if spec.many else ''}"
            f"{'' if spec.required else ', optional'})"
            for spec in action.fields
        )
        for kind, action in kinds.items()
    )
    return {
        "team_roster": (
            (
                "The players on one of the asker's teams for an event, by event and team slug, with "
                "their registration_id and player_id for prepare_action. Only for a team the asker "
                "administers."
            ),
            _object(
                event={"type": "string", "maxLength": 200},
                team={"type": "string", "maxLength": 200},
            ),
        ),
        "sponsorship_requests": (
            (
                "The asker's own sponsorship requests, with the request_id for prepare_action "
                "and each one's status."
            ),
            _object(),
        ),
        "prepare_action": (
            (
                "Prepare a card that staff check and run with one click. params take ids from "
                "lookups (an event, team, player or registration id is a number), or for a player "
                "an email the asker gave; a list field takes a JSON array of ids. Never names. Hub "
                f"writes everything the card says. At most {MAX_AI_CARDS} per ticket. "
                f"Kinds:\n{listed}"
            ),
            _object(kind={"type": "string", "enum": list(kinds)}, params={"type": "object"}),
        ),
        "ask_asker": (
            (
                "Ask the asker for details a card needs that no lookup can give, in a short form on "
                f"their ticket, then stop. At most {MAX_QUESTION_FIELDS} fields. kind is the card "
                "they're for and params what you'd give prepare_action so far, without the asked-for "
                "values."
            ),
            _object(
                kind={"type": "string", "enum": list(kinds)},
                params={"type": "object"},
                intro={"type": "string", "minLength": 1, "maxLength": 500},
                fields={"type": "array", "items": QUESTION_FIELD},
            ),
        ),
    }


def _schema(tool: Tool) -> dict[str, Any]:
    properties = {
        name: value
        for name, value in tool.input_schema.get("properties", {}).items()
        if name not in PERSON
    }
    if tool.name == "search":
        properties["kind"] = {"type": "string", "enum": SEARCH_KINDS}
    if tool.name == "get_tournament":
        properties["view"] = {"type": "string", "enum": VIEWS}
    return {**tool.input_schema, "properties": properties, "additionalProperties": False}


def _cap(text: str) -> str:
    if len(text) <= MAX_TEXT:
        return text
    head = text[: MAX_TEXT - len(CUT)]
    # End on a whole line or word, unless that would throw much away.
    end = max(head.rfind("\n"), head.rfind(" "))
    return head[: end if end > len(head) - MAX_LINE else len(head)] + CUT


def _outer() -> HttpRequest:
    """The request the tools copy their host from, as production would see it."""
    url = urlsplit(settings.PUBLIC_URL)
    return RequestFactory().get(
        "/", secure=url.scheme == "https", HTTP_HOST=url.netloc, SERVER_NAME=url.hostname
    )


def _india_times(data: Any, key: str = "") -> Any:
    """data with every date and time written as India would read it, without an offset."""
    if isinstance(data, dict):
        return {name: _india_times(value, name) for name, value in data.items()}
    if isinstance(data, list):
        return [_india_times(value, key) for value in data]
    if not (isinstance(data, str) and INSTANT.fullmatch(data)):
        return data
    at = datetime.fromisoformat(data)
    if key != WALL_CLOCK and at.tzinfo:
        at = at.astimezone(KOLKATA)
    # With only a space, the sanitizer takes the date and hour for a phone number.
    return f"{at:%Y-%m-%d at %H:%M}"


def _formatted_amounts(data: Any) -> Any:
    """data with money only as text: a large number of paise reads as a phone number."""
    if isinstance(data, list):
        return [_formatted_amounts(value) for value in data]
    if not isinstance(data, dict):
        return data
    out = {}
    for name, value in data.items():
        plain = name.removesuffix("_paise")
        if plain == name:
            out[name] = _formatted_amounts(value)
        elif plain not in data:
            out[plain] = None if value is None else rupees(value)
    return out


def _steps_only(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "steps": [{key: step[key] for key in STEP_KEYS} for step in row["steps"]]}


def _allowed(relative: str) -> bool:
    return not any(word in relative.lower() for word in BLOCKED) and any(
        relative.startswith(f"{top}/") and relative.endswith(suffixes)
        for top, suffixes in CODE.items()
    )


def _code_file(path: Path) -> str | None:
    """The path from the repo root, when what it resolves to may be read."""
    root = Path(settings.BASE_DIR).resolve()
    try:
        resolved = path.resolve()
        relative = resolved.relative_to(root).as_posix()
    except (ValueError, OSError):
        return None
    return relative if _allowed(relative) and resolved.is_file() else None


def _code_files() -> Iterator[tuple[str, list[str]]]:
    root = Path(settings.BASE_DIR).resolve()
    for top in CODE:
        for folder, folders, files in os.walk(root / top):
            folders.sort()
            folders[:] = [f for f in folders if f != "node_modules"]
            for name in sorted(files):
                path = Path(folder) / name
                if relative := _code_file(path):
                    yield relative, (root / relative).read_text(errors="replace").splitlines()


def _search_code(query: str) -> str:
    wanted = query.casefold()
    hits: list[str] = []
    for relative, lines in _code_files():
        for number, line in enumerate(lines, 1):
            if wanted in line.casefold():
                hits.append(f"{relative}:{number}: {line.strip()[:MAX_LINE]}")
                if len(hits) == MAX_HITS:
                    return "\n".join(hits)
    if not hits:
        raise RefusedError("No matches.")
    return "\n".join(hits)


def _read_code(path: str, start: int, end: int) -> str:
    root = Path(settings.BASE_DIR).resolve()
    relative = _code_file(root / path)
    if relative is None:
        raise RefusedError("That file can't be read.")
    lines = (root / relative).read_text(errors="replace").splitlines()
    end = min(end, start + MAX_LINES - 1)
    wanted = lines[start - 1 : end]
    if not wanted:
        raise RefusedError("No lines there.")
    return "\n".join(f"{relative}:{number}: {line}" for number, line in enumerate(wanted, start))


class Toolbox:
    def __init__(
        self,
        creator: User,
        ticket: Ticket,
        before: datetime | None = None,
        *,
        actions: bool = False,
    ) -> None:
        self.creator = creator
        self.ticket = ticket
        self.actions = actions
        # A replay sees old tickets only as they stood then.
        self.before = before
        self._calls = 0
        # Set by a lookup whose text may not all support a fact
        self._support: list[str] = []
        self._hub = {
            name: TOOLS[name]
            for name in (*HUB_TOOLS, *(ACTION_HUB_TOOLS if actions else ()))
            if name in TOOLS and not TOOLS[name].writes and TOOLS[name].visible_to(creator)
        }
        self._shapes = {
            **{
                name: (DESCRIPTIONS.get(name, tool.description), _schema(tool))
                for name, tool in self._hub.items()
            },
            **EXTRA,
            **(action_shapes() if actions else {}),
        }

    def definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {"name": name, "description": description, "parameters": schema},
            }
            for name, (description, schema) in self._shapes.items()
        ]

    def call(self, name: str, arguments: dict[str, Any]) -> Lookup:
        self._calls += 1
        lookup_id = f"t{self._calls}"
        people: list[User] = []
        self._support.clear()
        try:
            label, kind, url, data = self._run(name, arguments, people)
            text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            ok = True
        except RefusedError as error:
            label, kind, url, text, ok = "Error", "general", "", str(scrub(str(error))), False
        except Exception as error:
            # No traceback: its message can quote the ticket or the model's arguments.
            logger.error("Ticket agent lookup %s failed: %s", name, type(error).__name__)
            label, kind, url, text, ok = "Error", "general", "", "The lookup failed.", False
        if not ok:
            people = []
        support = _cap(self._support[0]) if ok and self._support else None
        return Lookup(lookup_id, str(scrub(label)), kind, url, _cap(text), ok, people, support)

    def _run(self, name: str, arguments: dict[str, Any], people: list[User]) -> Result:
        if name not in self._shapes:
            raise RefusedError(f"There is no tool called {name}.")
        if problem := validate(arguments, self._shapes[name][1]):
            raise RefusedError(problem)
        if name in self._hub:
            return self._hub_call(self._hub[name], dict(arguments), people)
        if name == "search_tickets":
            return self._search_tickets(arguments["query"], people)
        if name == "search_code":
            return "Hub code", "general", "", _search_code(arguments["query"])
        if name == "read_code":
            return "Hub code", "general", "", _read_code(**arguments)
        if name == "team_roster":
            return self._team_roster(arguments["event"], arguments["team"], people)
        if name == "sponsorship_requests":
            return self._sponsorship_requests(people)
        raise RefusedError(f"{name} is not a lookup.")

    def _hub_call(self, tool: Tool, args: dict[str, Any], people: list[User]) -> Result:
        name = tool.name
        label, url = PERSONAL.get(name, ("Hub search", ""))
        kind: Kind = "general" if name in GENERAL else "personal"
        accepted = tool.input_schema.get("properties", {})
        if any(key in accepted for key in PERSON):
            # Left out, these tools also answer for the creator's wards.
            own = Player.objects.filter(user=self.creator).values_list("id", flat=True).first()
            if own is None:
                return label, kind, url, "There is no player profile."
            if "player_id" in accepted:
                args["player_id"] = own
            else:
                args["player_ids"] = [own]
        if (
            name in ("get_team_registration", "get_series_roster")
            and not self.creator.admin_teams.filter(slug=args["team_slug"]).exists()
        ):
            raise RefusedError("The asker is not an admin of that team.")
        if name == "get_team_registration":
            url = f"/tournament/{args['event_slug']}/team/{args['team_slug']}/registration"
        if (
            name == "get_form"
            and not Form.objects.filter(slug=args["form_slug"], is_active=True).exists()
        ):
            raise RefusedError("No such form is open on Hub.")
        # Drafts are kept off every public page, so no lookup shows one to the public part.
        drafts = Tournament.objects.filter(status=Tournament.Status.DRAFT)
        if name == "get_tournament" and drafts.filter(event__slug=args["event_slug"]).exists():
            raise RefusedError(f"No tournament with slug {args['event_slug']}")
        if name == "get_match" and drafts.filter(match__id=args["match_id"]).exists():
            raise RefusedError(f"No match with match_id {args['match_id']}")

        context = ToolContext(
            user=self.creator,
            token=TokenInfo(self.creator, frozenset({"hub:read"}), "ticket-agent"),
            modern=False,
            client_capabilities={},
            input_responses=None,
            request_state=None,
            tool_name=name,
            outer=_outer(),
        )
        result = tool.handler(context, args)
        if result.is_error or result.input_required is not None:
            raise RefusedError(str((result.data or {}).get("message", "The lookup failed.")))
        data = self._own(name, result.data)
        if name == "list_my_payments" and self.actions and "orders" in data:
            data = {**data, "orders": self._who_paid_for(data["orders"], people)}
        if name == "get_series_roster":
            data = self._series_ids(args, data, people)
        if name == "get_team_registration" and self.actions:
            # A team not yet registered is on no roster that would show the event's id
            data = {**data, "event_id": Event.objects.get(slug=args["event_slug"]).id}
        if name == "list_series_invitations":
            shown = SeriesRosterInvitation.objects.filter(
                pk__in=[i["invitation_id"] for i in data["invitations"]]
            ).select_related("from_user")
            people += [invitation.from_user for invitation in shown]

        if name == "get_tournament":
            slug = args["event_slug"]
            title = Tournament.objects.select_related("event").get(event__slug=slug).event.title
            label, url = title, f"/tournament/{slug}"
        elif name == "get_match":
            event = Match.objects.select_related("tournament__event").get(pk=args["match_id"])
            label = f"{event.tournament.event.title} match"
            url = f"/tournament/{event.tournament.event.slug}"
        elif name == "get_form":
            label, url = str(data["title"]), f"/forms/{args['form_slug']}"
        return label, kind, url, _formatted_amounts(_india_times(scrub(data)))

    def _own(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        """The result without what it says about people other than the creator."""
        if name == "search":
            return {key: value for key, value in data.items() if key != "players"}
        if name == "whoami":
            return {key: value for key, value in data.items() if key != "wards"}
        if name == "get_my_stats" and data["wrapped"]:
            wrapped = {k: v for k, v in data["wrapped"].items() if "teammate" not in k}
            return {**data, "wrapped": wrapped}
        if name == "list_series_invitations":
            own = [i for i in data["invitations"] if i["player"]["is_you"]]
            return {**data, "invitations": own}
        if name == "get_team_registration":
            return _steps_only({key: data[key] for key in TEAM_KEYS if key in data})
        if name == "list_team_events":
            return {**data, "events": [_steps_only(row) for row in data["events"]]}
        if name == "get_documents" and "players" in data:
            return {**data, "players": [self._signers(player) for player in data["players"]]}
        if name == "list_my_payments" and "receipts" in data:
            # A receipt for an order with a minor on it is about that minor
            about_minors = {
                receipt.pk
                for receipt in Receipt.objects.filter(
                    pk__in=[r["receipt_id"] for r in data["receipts"]]
                ).prefetch_related("transaction__players")
                if any(player.is_minor for player in receipt.transaction.players.all())
            }
            data = {
                **data,
                "receipts": [r for r in data["receipts"] if r["receipt_id"] not in about_minors],
            }
        if name == "list_my_payments" and "orders" in data:
            # Hub also lists the orders others paid for the creator's wards, and orders
            # the creator paid for anyone. Minors are kept out of AI entirely.
            mine = {
                order.order_id
                for order in RazorpayTransaction.objects.filter(
                    Q(user=self.creator) | Q(players__user=self.creator)
                )
                .distinct()
                .prefetch_related("players")
                if not any(player.is_minor for player in order.players.all())
            }
            orders = [
                {**{k: v for k, v in o.items() if k != "players"}, "people": len(o["players"])}
                for o in data["orders"]
                if o["order_id"] in mine
            ]
            return {**data, "orders": orders}
        return data

    def _who_paid_for(
        self, orders: list[dict[str, Any]], people: list[User]
    ) -> list[dict[str, Any]]:
        """Who is on each order the creator paid, by player id, so a card can refund
        one person's share. Names are masked like the roster's; minors' orders are
        already gone."""
        paid = {
            order.order_id: order
            for order in RazorpayTransaction.objects.filter(
                user=self.creator, order_id__in=[o["order_id"] for o in orders]
            ).prefetch_related("players__user")
        }
        shown = []
        for row in orders:
            order = paid.get(row["order_id"])
            if order is None:
                shown.append(row)
                continue
            players = list(order.players.all())
            people += [player.user for player in players]
            named = [{"player_id": p.id, "name": p.user.get_full_name()} for p in players]
            shown.append({**row, "people": named})
        return shown

    def _series_ids(
        self, args: dict[str, Any], data: dict[str, Any], people: list[User]
    ) -> dict[str, Any]:
        """A series roster with the ids a series card needs, and no minor on it. Names
        are masked like the roster's."""
        rows = [*data["members"], *data["pending_invitations"]]
        adults = {
            player.id: player
            for player in Player.objects.filter(
                id__in=[row["player_id"] for row in rows]
            ).select_related("user")
            if not player.is_minor
        }
        people += [player.user for player in adults.values()]
        return {
            **data,
            "series_id": Series.objects.get(slug=args["series_slug"]).id,
            "team_id": self.creator.admin_teams.get(slug=args["team_slug"]).id,
            **{
                key: [row for row in data[key] if row["player_id"] in adults]
                for key in ("members", "pending_invitations")
            },
        }

    def _sponsorship_requests(self, people: list[User]) -> Result:
        """The creator's own requests, without any that is about a minor."""
        found = (
            ServiceRequest.objects.filter(
                user=self.creator, type=ServiceRequestType.REQUEST_SPONSORED_SUBSCRIPTION
            )
            .select_related("season")
            .prefetch_related("service_players__user")
            .order_by("-created_at", "-id")
        )
        rows = []
        for item in found:
            players = list(item.service_players.all())
            if any(player.is_minor for player in players):
                continue
            people += [player.user for player in players]
            rows.append(
                {
                    "request_id": item.id,
                    "status": item.get_status_display(),
                    "season": item.season.name if item.season else None,
                    "players": [player.user.get_full_name() for player in players],
                }
            )
        return "Your sponsorship requests", "personal", "/dashboard", {"requests": rows}

    def _signers(self, player: dict[str, Any]) -> dict[str, Any]:
        """A guardian's or anyone else's name is not the creator's to repeat."""
        mine = self.creator.get_full_name()
        out = dict(player)
        for part, key in (("waiver", "signed_by"), ("coc", "agreed_by")):
            if name := player[part][key]:
                out[part] = {**player[part], key: "you" if name == mine else "someone else"}
        return out

    def _team_roster(self, event_slug: str, team_slug: str, people: list[User]) -> Result:
        team = self.creator.admin_teams.filter(slug=team_slug).first()
        if team is None:
            raise RefusedError("The asker is not an admin of that team.")
        event = Event.objects.filter(slug=event_slug).first()
        if event is None:
            raise RefusedError(f"No event with slug {event_slug}")
        here = {"event": event, "team": team}
        rows = [
            (reg.id, reg.player, payment_line(reg) is not None, reg.role)
            for reg in Registration.objects.filter(**here).select_related("event", "player__user")
        ] + [
            (None, entry.player, False, entry.role)
            for entry in RosterEntry.objects.filter(**here).select_related("player__user")
        ]
        players = []
        for registration_id, player, paid, role in rows:
            # No minor's data reaches a model
            if player.is_minor:
                continue
            people.append(player.user)
            players.append(
                {
                    "registration_id": registration_id,
                    "player_id": player.id,
                    "name": player.user.get_full_name(),
                    "paid": paid,
                    "role": role,
                }
            )
        url = f"/tournament/{event_slug}/team/{team_slug}/registration"
        data = {"event_id": event.id, "team_id": team.id, "team": team.name, "players": players}
        return "Your team's roster", "personal", url, data

    def _search_tickets(self, query: str, people: list[User]) -> Result:
        found = similar_resolved(
            query,
            "",
            exclude_id=self.ticket.id,
            include_private_of=self.creator,
            resolved_since=(self.before or timezone.now()) - OLD_TICKET,
            before=self.before,
        )
        if not found:
            raise RefusedError("No resolved tickets match.")
        people += _people(found)

        def clip(text: str) -> str:
            # Hidden first: a cut could leave half an address that no longer looks like one.
            return str(scrub(text))[:MAX_REPLY_LENGTH]

        data: list[dict[str, Any]] = [
            {
                "ticket_id": ticket.id,
                "title": clip(ticket.title),
                "question": clip(ticket.description),
                "replies": [
                    {
                        "date": f"{message.created_at.astimezone(KOLKATA):%d %B %Y}",
                        "text": clip(message.message),
                    }
                    for message in ticket.handler_messages  # type: ignore[attr-defined]
                ],
            }
            for ticket in found
        ]
        # Only replies support facts: a title or question is what someone asked, and the
        # day a reply was posted is not a date it states.
        self._support.append("\n".join(r["text"] for row in data for r in row["replies"]))
        # One private ticket among them and none of the lookup may be quoted in public.
        kind: Kind = "personal" if any(t.is_private for t in found) else "general"
        label = ", ".join(f"#{ticket.id}" for ticket in found)
        url = f"/tickets/{found[0].id}" if len(found) == 1 else "/tickets"
        label = f"{'Ticket' if len(found) == 1 else 'Tickets'} {label}"
        return label, kind, url, data
