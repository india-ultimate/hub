from django.db import models
from django.utils.text import slugify

from server.core.models import User


class TicketCategory(models.Model):
    """What a ticket is about. Staff manage these; they are retired, never deleted."""

    NAME_MAX_LENGTH = 100

    # Set once and never changed: it is what tickets and routes store
    key = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=NAME_MAX_LENGTH, unique=True)
    order = models.PositiveSmallIntegerField(default=0)
    is_retired = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self) -> str:
        return self.name

    @classmethod
    def new_key(cls, name: str) -> str:
        """The slug of `name`, with -2, -3 and so on added if taken."""
        base = slugify(name)[:90] or "category"
        key, n = base, 1
        while cls.objects.filter(key=key).exists():
            n += 1
            key = f"{base}-{n}"
        return key


class Ticket(models.Model):
    # Explicitly define id for type checking
    id = models.AutoField(primary_key=True)

    class Status(models.TextChoices):
        OPEN = "OPN", "Open"
        IN_PROGRESS = "PRG", "In Progress"
        RESOLVED = "RES", "Resolved"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MED", "Medium"
        HIGH = "HIG", "High"
        URGENT = "URG", "Urgent"

    title = models.CharField(max_length=200)
    description = models.TextField()
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="created_tickets")
    assignees = models.ManyToManyField(User, blank=True, related_name="assigned_tickets")
    status = models.CharField(max_length=3, choices=Status.choices, default=Status.OPEN)
    priority = models.CharField(max_length=3, choices=Priority.choices, default=Priority.MEDIUM)
    category = models.ForeignKey(
        "TicketCategory",
        to_field="key",
        db_column="category",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="tickets",
    )
    # Seen only by its creator and staff, for things not meant for everyone.
    is_private = models.BooleanField(default=False)
    # People saying this matters to them too, so staff can see what to fix first.
    upvoters = models.ManyToManyField(User, blank=True, related_name="upvoted_tickets")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Its title or description's last change; updated_at moves with the status too.
    edited_at = models.DateTimeField(null=True, blank=True)
    # When it was last marked Resolved; null while open, and for tickets
    # resolved before this was recorded.
    resolved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.id} - {self.title}"


class TicketMessage(models.Model):
    # Explicitly define id for type checking
    id = models.AutoField(primary_key=True)

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    attachment = models.URLField(max_length=512, null=True, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    # Kept, its text and attachment cleared, so the conversation still reads.
    is_deleted = models.BooleanField(default=False, db_default=False)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"Message on ticket {self.ticket.id} by {self.sender.username}"


class TicketTriage(models.Model):
    """What the model made of a ticket, for its handlers only."""

    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="triage")
    summary = models.CharField(max_length=140)
    # A suggested category key, not a foreign key: the category may be retired later
    category = models.CharField(max_length=100, null=True)
    suggestion = models.ForeignKey("server.AISuggestion", null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TicketAIReply(models.Model):
    """The AI agent's first reply. Not a TicketMessage, so nothing counts it as an answer."""

    class Mode(models.TextChoices):
        SHADOW = "shadow"
        LIVE = "live"

    class Rating(models.TextChoices):
        RIGHT = "right"
        WRONG = "wrong"
        SHOULD_NOT = "should_not"

    class Choice(models.TextChoices):
        SOLVED = "solved"
        NEED_HELP = "need_help"

    ticket = models.OneToOneField(Ticket, on_delete=models.CASCADE, related_name="ai_reply")
    public_text = models.TextField(blank=True)
    private_text = models.TextField(blank=True)
    # {"id", "label", "kind": "general" | "personal", "url", "public"} for each source cited
    sources = models.JSONField(default=list, blank=True)
    mode = models.CharField(max_length=6, choices=Mode.choices)
    rating = models.CharField(max_length=10, choices=Rating.choices, blank=True)
    # Visible related_name: account merging only finds relations that have one
    rated_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="rated_ai_replies"
    )
    choice = models.CharField(max_length=10, choices=Choice.choices, blank=True)
    # The ticket's resolved_at as the asker's button set it; cleared once staff act on it
    solved_at = models.DateTimeField(null=True, blank=True)
    run = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TicketAction(models.Model):
    """A one-click card for staff: what to change, shown in full before it runs."""

    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        DONE = "done"
        FAILED = "failed"
        DISMISSED = "dismissed"

    class Source(models.TextChoices):
        AI = "ai"
        STAFF = "staff"

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="actions")
    kind = models.CharField(max_length=40)
    params = models.JSONField(default=dict, blank=True)
    options = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    source = models.CharField(max_length=5, choices=Source.choices, default=Source.STAFF)
    # Visible related_names: account merging only finds relations that have one
    prepared_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prepared_ticket_actions",
    )
    run_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="run_ticket_actions"
    )
    run_at = models.DateTimeField(null=True, blank=True)
    # One {"label", "ok", ...} line per step the run took
    result = models.JSONField(default=list, blank=True)
    last_error = models.TextField(blank=True)
    dismissed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="dismissed_ticket_actions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.kind} on ticket {self.ticket_id}"


class TicketQuestion(models.Model):
    """What the agent still needs from the asker before it can prepare a card."""

    class Status(models.TextChoices):
        PENDING = "pending"
        ANSWERED = "answered"
        WITHDRAWN = "withdrawn"

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="questions")
    intro = models.TextField(blank=True)
    fields = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.PENDING)
    answers = models.JSONField(default=dict, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
