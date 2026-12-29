from datetime import datetime
from typing import Any, Literal

from django.conf import settings
from ninja import Schema
from pydantic import Field, field_validator

from server.committee.routing import committees_for
from server.core.models import User
from server.schema import profile_pic_url, viewer_is_staff
from server.task.models import Task
from server.ticket.access import can_handle, handled_categories, visible_ai_reply
from server.ticket.actions.runner import visible_actions
from server.ticket.actions.schema import TicketActionSchema, TicketQuestionSchema
from server.ticket.models import (
    Ticket,
    TicketAIReply,
    TicketCategory,
    TicketMessage,
    TicketQuestion,
    TicketTriage,
)


def _blank_is_none(value: object) -> object:
    # The create form sends "" for "no category"
    return value or None


class TicketCreateSchema(Schema):
    title: str
    description: str
    priority: str = "MED"
    category: str | None = None
    is_private: bool = False
    ai_suggestion_id: int | None = None

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, value: object) -> object:
        return _blank_is_none(value)


class ComposeRequestSchema(Schema):
    title: str
    description: str
    is_private: bool = False


class ComposeResponseSchema(Schema):
    available: bool
    suggestion_id: int | None
    category: str | None


class TicketUpdateSchema(Schema):
    title: str | None = None
    description: str | None = None
    status: str | None = None
    priority: str | None = None
    category: str | None = None
    is_private: bool | None = None

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, value: object) -> object:
        return _blank_is_none(value)


class UserSchema(Schema):
    id: int
    first_name: str
    last_name: str
    # An email: staff mail people from the ticket page, no one else sees it.
    username: str | None = None

    @staticmethod
    def resolve_username(user: User, context: dict[str, Any]) -> str | None:
        return user.username if viewer_is_staff(context) else None


class AssigneeSchema(UserSchema):
    profile_pic_url: str | None = None

    @staticmethod
    def resolve_profile_pic_url(user: User) -> str | None:
        return profile_pic_url(user)


class TicketMessageCreateSchema(Schema):
    message: str


class TicketMessageEditSchema(Schema):
    message: str


class TicketMessageSchema(Schema):
    id: int
    message: str
    sender: UserSchema
    created_at: datetime
    edited_at: datetime | None = None
    is_deleted: bool
    attachment: str | None = None  # URL to the attachment (Cloudinary)
    # Only its sender edits a reply; staff can delete anyone's
    can_edit: bool
    can_delete: bool

    @staticmethod
    def resolve_can_edit(message: TicketMessage, context: dict[str, Any]) -> bool:
        return not message.is_deleted and message.sender_id == context["request"].user.id

    @staticmethod
    def resolve_can_delete(message: TicketMessage, context: dict[str, Any]) -> bool:
        user = context["request"].user
        return not message.is_deleted and (message.sender_id == user.id or user.is_staff)


class TriageSchema(Schema):
    summary: str
    category: str | None
    category_name: str | None
    suggestion_id: int | None

    @staticmethod
    def resolve_category_name(triage: TicketTriage, context: dict[str, Any]) -> str | None:
        request = context["request"]
        if not hasattr(request, "category_names"):
            request.category_names = dict(TicketCategory.objects.values_list("key", "name"))
        return request.category_names.get(triage.category)


def _triage_for_handlers(ticket: Ticket, context: dict[str, Any]) -> TicketTriage | None:
    triage = getattr(ticket, "triage", None)
    return triage if triage and can_handle(context["request"].user, ticket) else None


class AIReplySourceSchema(Schema):
    label: str
    kind: str
    url: str


class AIReplySchema(Schema):
    public_text: str
    private_text: str | None
    sources: list[AIReplySourceSchema]
    mode: str
    choice: str
    rating: str | None
    run: dict[str, Any] | None
    created_at: datetime


class AIReplyChoiceSchema(Schema):
    choice: Literal["solved", "need_help", "undo"]


class AIReplyRatingSchema(Schema):
    rating: Literal["right", "wrong", "should_not"]


class TicketCategoryFields(Schema):
    # The key tickets store, and the name people see
    category: str | None = Field(None, alias="category_id")
    category_name: str | None = None

    @staticmethod
    def resolve_category_name(ticket: Ticket) -> str | None:
        return ticket.category.name if ticket.category else None


class TicketDetailSchema(TicketCategoryFields):
    id: int
    title: str
    description: str
    status: str
    priority: str
    is_private: bool
    upvote_count: int
    has_upvoted: bool
    created_at: datetime
    updated_at: datetime
    edited_at: datetime | None = None
    created_by: UserSchema
    assignees: list[AssigneeSchema]
    messages: list[TicketMessageSchema]
    can_handle: bool
    # The title and description: only their author and staff
    can_edit: bool
    # Slugs, so the assignee picker can list these committees first
    routed_committees: list[str]
    triage: TriageSchema | None
    ai_reply: AIReplySchema | None
    actions: list[TicketActionSchema]
    # What the agent asked the asker, and their answers: for them and the handlers
    questions: list[TicketQuestionSchema]
    # Why Ask AI would refuse: only staff, who alone may ask
    ai_busy: Literal["", "working", "asking"]
    # The agent's first reply is on its way: the asker's page waits for it
    ai_reply_pending: bool

    @staticmethod
    def resolve_triage(ticket: Ticket, context: dict[str, Any]) -> TicketTriage | None:
        return _triage_for_handlers(ticket, context)

    @staticmethod
    def resolve_ai_busy(ticket: Ticket, context: dict[str, Any]) -> str:
        if not viewer_is_staff(context):
            return ""
        from server.ticket.agent.run import run_waiting

        if ticket.questions.filter(status=TicketQuestion.Status.PENDING).exists():
            return "asking"
        return "working" if run_waiting(ticket) else ""

    @staticmethod
    def resolve_ai_reply_pending(ticket: Ticket, context: dict[str, Any]) -> bool:
        from server.ticket.agent.run import run_waiting

        user = context["request"].user
        return (
            settings.TICKET_AGENT_MODE == TicketAIReply.Mode.LIVE
            and (ticket.created_by_id == user.id or can_handle(user, ticket))
            and getattr(ticket, "ai_reply", None) is None
            and run_waiting(ticket, Task.TaskType.TICKET_AGENT_REPLY)
        )

    @staticmethod
    def resolve_actions(ticket: Ticket, context: dict[str, Any]) -> list[dict[str, Any]]:
        return visible_actions(ticket, context["request"].user)

    @staticmethod
    def resolve_questions(ticket: Ticket, context: dict[str, Any]) -> list[TicketQuestion]:
        user = context["request"].user
        if ticket.created_by_id != user.id and not can_handle(user, ticket):
            return []
        return list(ticket.questions.order_by("created_at", "id"))

    @staticmethod
    def resolve_ai_reply(ticket: Ticket, context: dict[str, Any]) -> dict[str, Any] | None:
        user = context["request"].user
        return visible_ai_reply(user, ticket, can_handle(user, ticket))

    @staticmethod
    def resolve_can_handle(ticket: Ticket, context: dict[str, Any]) -> bool:
        return can_handle(context["request"].user, ticket)

    @staticmethod
    def resolve_can_edit(ticket: Ticket, context: dict[str, Any]) -> bool:
        user = context["request"].user
        return bool(user.is_staff or ticket.created_by_id == user.id)

    @staticmethod
    def resolve_routed_committees(ticket: Ticket) -> list[str]:
        return list(committees_for(ticket.category_id).values_list("slug", flat=True))


class TicketListItemSchema(TicketCategoryFields):
    id: int
    title: str
    status: str
    priority: str
    is_private: bool
    upvote_count: int
    has_upvoted: bool
    created_at: datetime
    created_by: UserSchema
    assignees: list[AssigneeSchema]
    message_count: int
    # How well it matched a search; None when there were no words to search for
    score: int | None = None
    triage: TriageSchema | None
    # For handlers only
    ai_reply_state: Literal["trial", "replied", "needs_help"] | None

    @staticmethod
    def resolve_ai_reply_state(ticket: Ticket, context: dict[str, Any]) -> str | None:
        request = context["request"]
        # One query for the page, not can_handle's one per ticket
        if not hasattr(request, "handled_categories"):
            request.handled_categories = handled_categories(request.user)
        handles = request.user.is_staff or ticket.category_id in request.handled_categories
        reply = visible_ai_reply(request.user, ticket, handles) if handles else None
        if reply is None:
            return None
        if reply["mode"] == "shadow":
            return "trial"
        return "needs_help" if reply["choice"] == "need_help" else "replied"

    @staticmethod
    def resolve_triage(ticket: Ticket, context: dict[str, Any]) -> TicketTriage | None:
        return _triage_for_handlers(ticket, context)


class TicketCategorySchema(Schema):
    key: str
    name: str
    order: int
    is_retired: bool


class TicketCategoryCreateSchema(Schema):
    name: str


class TicketCategoryUpdateSchema(Schema):
    name: str | None = None
    order: int | None = None
    is_retired: bool | None = None


class TicketRouteSchema(Schema):
    category: str
    committees: list[str]


class TicketRouteUpdateSchema(Schema):
    committees: list[str]


class TimeSpreadSchema(Schema):
    median: float
    p90: float


class CategoryCountSchema(Schema):
    key: str | None
    name: str
    count: int


class WeekSchema(Schema):
    week_start: str
    opened: int
    resolved: int


class TicketStatsSchema(Schema):
    by_status: dict[str, int]
    by_category: list[CategoryCountSchema]
    weekly: list[WeekSchema]
    resolved_count: int
    hours_to_resolve: TimeSpreadSchema | None
    first_reply_count: int
    hours_to_first_reply: TimeSpreadSchema | None
    open_over_three_business_days: int
