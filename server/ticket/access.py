"""Who may handle a ticket (staff, and the committees its category routes to),
and what of its AI reply each viewer may see."""

from typing import Any

from django.db.models import Q, QuerySet

from server.committee.models import Role
from server.committee.routing import committees_for, committees_of, members_for
from server.core.models import User
from server.ticket.models import Ticket, TicketAIReply


def routed_to(user: User) -> Q:
    """Tickets whose category routes to one of the committees `user` holds a role in."""
    return Q(category__in=committees_of(user).values("routes__category"))


def can_handle(user: User, ticket: Ticket) -> bool:
    """Staff, and members of the committees the ticket's category routes to."""
    return (
        user.is_staff
        or committees_for(ticket.category_id)
        .filter(pk__in=committees_of(user).values("pk"))
        .exists()
    )


def handled_categories(user: User) -> set[str]:
    """The categories routed to `user`'s committees, to check many tickets at once."""
    return set(committees_of(user).values_list("routes__category__key", flat=True)) - {None}


def solved_by_asker(ticket: Ticket, reply: TicketAIReply) -> bool:
    """The asker's "solved" button resolved the ticket, and its status hasn't moved since."""
    return (
        reply.choice == TicketAIReply.Choice.SOLVED
        and ticket.status == Ticket.Status.RESOLVED
        and reply.solved_at is not None
        and ticket.resolved_at == reply.solved_at
    )


def visible_ai_reply(user: User, ticket: Ticket, handles: bool) -> dict[str, Any] | None:
    """What `user`, who can see `ticket`, may see of its AI reply. `handles` is
    can_handle(user, ticket). Everything that shows a reply goes through here."""
    reply: TicketAIReply | None = getattr(ticket, "ai_reply", None)
    if reply is None or (reply.mode != TicketAIReply.Mode.LIVE and not handles):
        return None
    private = handles or ticket.created_by_id == user.id
    if not private and not reply.public_text:
        return None
    choice = reply.choice
    if choice == TicketAIReply.Choice.SOLVED and not solved_by_asker(ticket, reply):
        choice = ""
    run_keys = ("lookups", "seconds", "tokens", "repaired", "model")
    return {
        "public_text": reply.public_text,
        "private_text": reply.private_text if private else None,
        # A source only the private part cites says what that part is about.
        "sources": [
            s for s in reply.sources if private or (s.get("public") and s["kind"] == "general")
        ],
        "mode": reply.mode,
        "choice": choice if private else "",
        "rating": (reply.rating or None) if handles else None,
        "run": {k: v for k, v in reply.run.items() if k in run_keys} if handles else None,
        "created_at": reply.created_at,
    }


def handlers(ticket: Ticket) -> QuerySet[User]:
    """Everyone who can open a private ticket, besides its creator."""
    return User.objects.filter(
        Q(is_staff=True) | Q(pk__in=members_for(ticket.category_id).values("pk"))
    )


def can_be_assigned(user: User) -> bool:
    return user.is_staff or Role.objects.current().filter(user=user).exists()
