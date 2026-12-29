"""Preparing, showing and running a card: one path for every kind of action."""

import datetime
import logging
from collections.abc import Callable, Iterable
from dataclasses import asdict
from typing import Any

from django.conf import settings
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Permission
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from server.core.models import User
from server.task.helpers import queue_emails
from server.ticket.access import can_handle
from server.ticket.actions.base import (
    ACTIONS,
    Action,
    ActionInvalid,
    Change,
    Check,
    Preview,
    clean_params,
)
from server.ticket.actions.lookup import label
from server.ticket.emails import email_message
from server.ticket.models import Ticket, TicketAction, TicketAIReply, TicketMessage

logger = logging.getLogger(__name__)

Status = TicketAction.Status
# A run still "running" after this crashed midway, so its card may be claimed again
STALE_AFTER = datetime.timedelta(minutes=15)
REFUSALS: dict[str, str] = {
    Status.DONE: "This card has already run.",
    Status.DISMISSED: "This card was dismissed.",
}
BUSY = "Someone is running this card right now."
# Only a refund fails after the data changed, so a run's error is always about money
PART_FAILED = " Part of the refund didn't go through; the team will follow up."


class ActionRefused(Exception):  # noqa: N818 — a refusal, named in the plan
    """A card that can't run now, with the reason to show staff."""


def _action(kind: str) -> Action:
    action = ACTIONS.get(kind)
    if action is None:
        raise ActionInvalid("That kind of action doesn't exist.")
    return action


def _blocks(preview: Preview) -> list[str]:
    return [check.text for check in preview.checks if check.level == "block"]


def _tried_themselves(ticket: Ticket, section: str) -> bool:
    """Whether the asker wrote back after the agent's live reply gave them the steps
    (cited `section`): they say those didn't work, so the agent may prepare the card. Not
    once they pressed "solved" on it: what they write then isn't that the steps failed."""
    reply = TicketAIReply.objects.filter(ticket=ticket, mode=TicketAIReply.Mode.LIVE).first()
    if reply is None or reply.choice == TicketAIReply.Choice.SOLVED:
        return False
    if not any(source.get("id") == section for source in reply.sources):
        return False
    after = {"sender_id": ticket.created_by_id, "created_at__gt": reply.created_at}
    return ticket.messages.filter(**after).exists()


def self_serve_refusal(
    ticket: Ticket, action: Action, how: str | None, dont: str = "prepare a card"
) -> str | None:
    """What the agent is told instead of preparing (or asking for) this card while the
    asker can make the change themselves (`how`, from self_serve) and hasn't tried."""
    if not how or _tried_themselves(ticket, action.guide_section):
        return None
    return (
        f"The asker can do this themselves: {how} Don't {dont}: reply with these steps, "
        f"citing the guide's section #{action.guide_section}."
    )


def prepare(
    ticket: Ticket,
    kind: str,
    params: dict[str, Any],
    *,
    source: str,
    by: User | None,
    asker: User | None,
) -> TicketAction:
    """Save a card. `asker`, given for the agent's cards, must have standing to ask
    for it; the agent's card is refused while the preview blocks, staff's is kept
    so they can fix it with an edit."""
    action = _action(kind)
    if source == TicketAction.Source.AI and not action.agent_may_prepare:
        raise ActionInvalid("Only staff can prepare this.")
    clean = clean_params(action, params)
    objs = action.resolve(clean)
    if source == TicketAction.Source.AI and asker is None:
        raise ValueError("The agent's card needs the asker, to check their standing")
    # The asker does what they can themselves first; staff may still run it for them
    if (
        source == TicketAction.Source.AI
        and asker
        and (reason := self_serve_refusal(ticket, action, action.self_serve(asker, objs)))
    ):
        raise ActionInvalid(reason)
    if source == TicketAction.Source.AI and (reason := action.agent_refusal(objs, ticket)):
        raise ActionInvalid(reason)
    if asker is not None and (reason := action.may_request(asker, objs)):
        raise ActionInvalid(reason)
    options = {option.key: option.default for option in action.options}
    preview = action.preview(objs, options, ticket)
    options.update({key: False for key in preview.disabled_options if key in options})
    blocks = _blocks(preview)
    if blocks and source == TicketAction.Source.AI:
        raise ActionInvalid(" ".join(blocks))
    return TicketAction.objects.create(
        ticket=ticket, kind=kind, params=clean, options=options, source=source, prepared_by=by
    )


def edit(row: TicketAction, params: dict[str, Any], staff: User) -> TicketAction:
    """New params for a card that hasn't run."""
    action = _action(row.kind)
    clean = clean_params(action, params)
    action.resolve(clean)
    edited = TicketAction.objects.filter(pk=row.pk, status=Status.PENDING).update(
        params=clean, prepared_by=staff, updated_at=timezone.now()
    )
    if not edited:
        raise ActionInvalid("Only a card that hasn't run can be edited.")
    row.refresh_from_db()
    return row


def set_options(row: TicketAction, options: dict[str, bool]) -> TicketAction:
    """Options staff ticked on a card that hasn't run, so its preview follows them."""
    action = _action(row.kind)
    if set(options) - {option.key for option in action.options}:
        raise ActionInvalid("That option doesn't exist.")
    with transaction.atomic():
        # Locked and read afresh, so two quick ticks can't drop each other's option
        locked = TicketAction.objects.select_for_update().filter(pk=row.pk).first()
        if locked is None or locked.status != Status.PENDING:
            raise ActionInvalid("Only a card that hasn't run can be changed.")
        locked.options = {**locked.options, **options}
        locked.save(update_fields=["options", "updated_at"])
    row.refresh_from_db()
    return row


def _cannot_run(action: Action, user: User, options: dict[str, bool]) -> str:
    """Why `user` can't run `action` with `options`, or ""."""
    if not user.is_staff:
        return "Only staff can run this."
    needed = [*action.permissions]
    for key, on in options.items():
        if on:
            needed += action.option_permissions.get(key, ())
    for perm in needed:
        if not user.has_perm(perm):
            app, codename = perm.split(".")
            # Its name as Django admin lists it, so staff can ask for it in plain words
            name = (
                Permission.objects.filter(content_type__app_label=app, codename=codename)
                .values_list("name", flat=True)
                .first()
            )
            return f'Ask an admin for the "{name or perm}" permission to run this.'
    return ""


def _creator_sees(row: TicketAction) -> bool:
    """Whether the ticket's creator sees `row` at all: not once dismissed, and an
    AI card only while both the agent and its actions are live."""
    if row.status == Status.DISMISSED:
        return False
    live = settings.TICKET_ACTIONS_MODE == "live" and settings.TICKET_AGENT_MODE == "live"
    return row.source != TicketAction.Source.AI or live


class _Gone(Action):
    """Stands in for a kind no longer registered, so its card shows, read-only."""

    kind = ""
    label = "This kind of action no longer exists."
    verb = ""
    description = ""
    fields = ()
    permissions = ()

    def resolve(self, params: dict[str, Any]) -> Any:
        raise ActionInvalid(self.label)


GONE = _Gone()


def _preview(action: Action, row: TicketAction) -> Preview:
    """The preview as the data stands; a row gone since is a block, not a crash."""
    try:
        objs = action.resolve(row.params)
        preview = action.preview(objs, row.options, row.ticket)
        pending = row.status == Status.PENDING
        if pending and (how := action.self_serve(row.ticket.created_by, objs)):
            # Staff may reply with the steps, or run it anyway if the page fails them
            text = f"They can do this themselves: {how}"
            preview.checks.append(Check("warn", text, staff_only=True))
        return preview
    except ActionInvalid as e:
        problem = str(e)
    except Exception:  # one broken card must not take the ticket page down with it
        logger.exception("Couldn't preview ticket action %s", row.id)
        problem = "Hub couldn't check this card."
    return Preview(
        title=action.label,
        changes=[],
        money=[],
        emails=[],
        checks=[Check("block", problem)],
        public_summary="",
        generic_summary="",
    )


def _card(row: TicketAction, viewer: User, handles: bool) -> dict[str, Any] | None:
    if not handles and not (row.ticket.created_by_id == viewer.id and _creator_sees(row)):
        return None
    action = ACTIONS.get(row.kind)
    if action is None:
        if not handles:
            return None
        action = GONE
    preview = _preview(action, row)
    pending = row.status == Status.PENDING
    reason = (
        (_cannot_run(action, viewer, row.options) or next(iter(_blocks(preview)), ""))
        if pending
        else ""
    )

    def shown(items: list[Change] | list[Check]) -> list[dict[str, Any]]:
        return [asdict(item) for item in items if handles or not item.staff_only]

    options = [
        {
            "key": option.key,
            "label": option.label,
            "value": option.key not in preview.disabled_options
            and row.options.get(option.key, option.default),
            "disabled_reason": preview.disabled_options.get(option.key, ""),
        }
        for option in action.options
    ]
    return {
        "id": row.id,
        "kind": row.kind,
        "label": action.label,
        "verb": action.verb,
        "irreversible": action.irreversible,
        "status": row.status,
        "source": row.source,
        # Once run, a preview of today's data no longer says what the card did
        "title": action.label if row.status == Status.DONE else preview.title,
        "changes": shown(preview.changes),
        # Another person's money and contact details are for handlers only
        "money": preview.money if handles else None,
        "emails": preview.emails if handles else None,
        # Whether it can run is only a question while it waits, and only for handlers
        "checks": shown(preview.checks) if pending and handles else [],
        "options": options if handles else None,
        # For the edit form: what the card names, and the picked rows in words
        "params": row.params if handles else None,
        "labels": _labels(action, row.params) if handles else None,
        "result": row.result if handles else None,
        "last_error": row.last_error if handles else "",
        # Staff names are for handlers: the creator sees "Done", not who ran it
        "prepared_by_name": (
            (row.prepared_by.get_full_name() or None) if handles and row.prepared_by else None
        ),
        "run_by_name": (row.run_by.get_full_name() or None) if handles and row.run_by else None,
        "run_at": row.run_at,
        # Nothing changes a dismissed card, so its last change is its dismissal
        "dismissed_at": row.updated_at if handles and row.status == Status.DISMISSED else None,
        "can_run": handles and pending and not reason,
        "cannot_run_reason": reason,
        "created_at": row.created_at,
    }


def _labels(action: Action, params: dict[str, Any]) -> dict[str, str | list[str | None]]:
    """Each picked row's label; a many field's in the order of its ids, None for one gone."""
    labels: dict[str, str | list[str | None]] = {}
    for spec in action.fields:
        if spec.key not in params:
            continue
        if spec.many:
            labels[spec.key] = [label(spec.kind, one) for one in params[spec.key]]
        elif (shown := label(spec.kind, params[spec.key])) is not None:
            labels[spec.key] = shown
    return labels


def card(row: TicketAction, viewer: User) -> dict[str, Any] | None:
    """What `viewer` may see of `row`: everything for the ticket's handlers, a
    read-only view without staff-only rows, money or emails for its creator, and
    nothing for anyone else. Everything that shows a card goes through here."""
    return _card(row, viewer, can_handle(viewer, row.ticket))


def visible_actions(ticket: Ticket, viewer: User) -> list[dict[str, Any]]:
    handles = can_handle(viewer, ticket)
    if not handles and ticket.created_by_id != viewer.id:
        return []
    rows = ticket.actions.select_related("prepared_by", "run_by")
    return [shown for row in rows if (shown := _card(row, viewer, handles))]


def _refuse(row_id: int) -> ActionRefused:
    status = TicketAction.objects.values_list("status", flat=True).get(pk=row_id)
    return ActionRefused(REFUSALS.get(status, BUSY))


def _claim(row_id: int) -> None:
    """Mark the card running, or refuse if someone else has. One conditional
    update, so of two clicks at once exactly one gets the card."""
    now = timezone.now()
    claimable = Q(status=Status.PENDING) | Q(
        status=Status.RUNNING, updated_at__lt=now - STALE_AFTER
    )
    with transaction.atomic():
        claimed = TicketAction.objects.filter(claimable, pk=row_id).update(
            status=Status.RUNNING, updated_at=now
        )
    if not claimed:
        raise _refuse(row_id)


def _release(row_id: int, **fields: Any) -> None:
    TicketAction.objects.filter(pk=row_id, status=Status.RUNNING).update(
        status=Status.PENDING, updated_at=timezone.now(), **fields
    )


def run_action(row_id: int, staff: User, options: dict[str, bool]) -> TicketAction:
    """Run a card once, re-checking everything at the click. Raises ActionRefused,
    leaving the card to run again, unless it ran."""
    row = TicketAction.objects.select_related("ticket").get(pk=row_id)
    ticket = row.ticket
    try:
        action = _action(row.kind)
    except ActionInvalid as e:
        raise ActionRefused(str(e)) from e
    chosen = {
        option.key: bool(options.get(option.key, row.options.get(option.key, option.default)))
        for option in action.options
    }
    # Staff and the action's own permissions first, so no one refused holds the card
    if reason := _cannot_run(action, staff, {}):
        raise ActionRefused(reason)
    _claim(row_id)
    row.refresh_from_db(fields=["params"])  # as staff last edited it

    # Not in a transaction: a run may move money, which no rollback can take back
    try:
        objs = action.resolve(row.params)
        preview = action.preview(objs, chosen, ticket)
        # An option disabled since it was set is off, unless staff asked for it now
        dropped = {k for k in preview.disabled_options if chosen.get(k) and k not in options}
        if dropped:
            chosen.update(dict.fromkeys(dropped, False))
            preview = action.preview(objs, chosen, ticket)
        if reason := _cannot_run(action, staff, chosen):
            raise ActionRefused(reason)
        disabled = [
            preview.disabled_options[k]
            for k, on in chosen.items()
            if on and k in preview.disabled_options
        ]
        if refusals := _blocks(preview) + disabled:
            raise ActionRefused(" ".join(refusals))
        result = action.run(objs, chosen, staff, ticket)
    except (ActionInvalid, ActionRefused) as e:
        _release(row_id)
        raise ActionRefused(str(e)) from e
    except Exception as e:
        logger.exception("Ticket action %s failed", row_id)
        error = str(e) or type(e).__name__
        _release(row_id, last_error=error)
        raise ActionRefused(error) from e

    now = timezone.now()
    # Saved first and alone, so nothing below can leave a card that ran able to run again
    done = TicketAction.objects.filter(pk=row_id, status=Status.RUNNING).update(
        status=Status.DONE,
        options=chosen,
        result=result.lines,
        last_error=result.error,
        run_by=staff,
        run_at=now,
        updated_at=now,
    )
    if not done:
        logger.error("Ticket action %s ran, but it was no longer marked running", row_id)
    message = f"Done: {preview.public_summary if ticket.is_private else preview.generic_summary}"
    if result.error:
        message += PART_FAILED

    def log_history() -> None:
        for obj in result.changed:
            LogEntry.objects.log_actions(
                staff.pk,
                [obj],
                CHANGE,
                change_message=f"Ticket #{ticket.id}: {preview.title}",
                single_object=True,
            )

    _record(row_id, "the admin history", log_history)
    _record(
        row_id,
        "the ticket message",
        lambda: TicketMessage.objects.create(ticket=ticket, sender=staff, message=message),
    )
    _record(row_id, "the followers' email", lambda: email_message(ticket, staff, message))
    row.refresh_from_db()
    return row


def _record(row_id: int, what: str, step: Callable[[], object]) -> None:
    """One step of recording a run that happened. A failure is logged, never raised:
    staff must see that it ran, or they may redo it (and refund twice) by hand."""
    try:
        with transaction.atomic():
            step()
    except Exception:
        logger.exception("Ticket action %s ran, but %s failed", row_id, what)


def dismiss_action(row_id: int, staff: User) -> TicketAction:
    dismissed = TicketAction.objects.filter(pk=row_id, status=Status.PENDING).update(
        status=Status.DISMISSED, dismissed_by=staff, updated_at=timezone.now()
    )
    if not dismissed:
        raise _refuse(row_id)
    return TicketAction.objects.get(pk=row_id)


def tell(users: Iterable[User], subject: str, body: str) -> None:
    """Email each of `users` on their own, for someone whose data a card changed."""
    queue_emails(
        [
            EmailMultiAlternatives(
                subject=subject, body=body, from_email=settings.EMAIL_HOST_USER, to=[user.email]
            )
            for user in users
            if user.email
        ]
    )
