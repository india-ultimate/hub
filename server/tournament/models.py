import datetime
from collections.abc import Iterable
from typing import Any, cast

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver
from django.utils.translation import gettext_lazy as _
from django_prometheus.models import ExportModelOperationsMixin

from server.core.models import Player, Team, UCPerson, User
from server.series.models import Role, Series, SeriesRegistration
from server.swiss.pairing import draw_order
from server.utils import default_invitation_expiry_date, slugify_max


class Event(ExportModelOperationsMixin("event"), models.Model):  # type: ignore[misc]
    class Type(models.TextChoices):
        MIXED = "MXD", _("Mixed")
        OPENS = "OPN", _("Opens")
        WOMENS = "WMN", _("Womens")

    # Tags for comparing stats across events. Null is "not tagged yet", so no
    # choice has a default that could mislabel an old event. Two exceptions: a
    # null skill_division also means "not split by skill", and is_adaptive is
    # false unless set.
    class Age(models.TextChoices):
        OPEN = "Open", _("Open")
        MASTERS = "Masters", _("Masters")
        U24 = "U24", _("U24")
        U18 = "U18", _("U18")

    class Surface(models.TextChoices):
        GRASS = "Grass", _("Grass")
        BEACH = "Beach", _("Beach")

    class Level(models.TextChoices):
        CLUB = "Club", _("Club")
        STATE = "State", _("State")
        COLLEGE = "College", _("College")
        REC = "Rec", _("Rec")

    class Stage(models.TextChoices):
        SECTIONALS = "Sectionals", _("Sectionals")
        REGIONALS = "Regionals", _("Regionals")
        NATIONALS = "Nationals", _("Nationals")
        STANDALONE = "Standalone", _("Standalone")

    class Format(models.TextChoices):
        SEVENS = "7v7", _("7v7")
        FIVES = "5v5", _("5v5")

    class SkillDivision(models.TextChoices):
        ELITE = "Elite", _("Elite")
        CHALLENGER = "Challenger", _("Challenger")

    title = models.CharField(max_length=255)
    start_date = models.DateField()
    end_date = models.DateField()
    team_registration_start_date = models.DateField()
    team_registration_end_date = models.DateField()
    player_registration_start_date = models.DateField()
    player_registration_end_date = models.DateField()
    team_partial_registration_end_date = models.DateField(blank=True, null=True)
    team_late_penalty_end_date = models.DateField(blank=True, null=True)
    player_late_penalty_end_date = models.DateField(blank=True, null=True)
    ultimate_central_id = models.PositiveIntegerField(unique=True, null=True, blank=True)
    ultimate_central_slug = models.SlugField(max_length=200, default="unknown")
    location = models.CharField(max_length=255, default="unknown")
    type = models.CharField(max_length=3, choices=Type.choices, default=Type.MIXED)
    slug = models.SlugField(null=True, blank=True, db_index=True)
    max_num_teams = models.PositiveSmallIntegerField(blank=True, null=True)
    max_roster_players = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        help_text="Most playing players on one team's roster. Empty means no limit of its own.",
    )
    max_roster_male = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        help_text="Most male-matching playing players on one team's roster. "
        "Empty means no limit of its own.",
    )
    max_roster_female = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        help_text="Most female-matching playing players on one team's roster. "
        "Empty means no limit of its own.",
    )
    series = models.ForeignKey(Series, on_delete=models.SET_NULL, blank=True, null=True)
    team_fee = models.PositiveIntegerField(default=0, help_text="Team registration fee in paise.")
    player_fee = models.PositiveIntegerField(
        default=0, help_text="Player registration fee in paise."
    )
    non_player_fee = models.PositiveIntegerField(
        blank=True,
        null=True,
        help_text="Fee for coaches, assistant coaches and managers in paise. "
        "Blank charges them the player fee.",
    )
    partial_team_fee = models.PositiveIntegerField(
        default=0, help_text="Partial team registration fee in paise."
    )
    team_late_penalty = models.PositiveIntegerField(
        default=0,
        help_text="Per-day late registration penalty for teams, in paise.",
    )
    player_late_penalty = models.PositiveIntegerField(
        default=0,
        help_text="Per-day late registration penalty for players, in paise.",
    )
    # Where this tournament's registration fees are paid. None is India
    # Ultimate's own account.
    payment_account = models.ForeignKey(
        "server.PaymentAccount",
        on_delete=models.PROTECT,
        related_name="events",
        blank=True,
        null=True,
    )
    is_subscription_needed = models.BooleanField(default=False)
    # Unused. Drop it a release after the tags ship: migrations run before the
    # old machines stop, and their queries still select it.
    tier = models.IntegerField(default=4)

    is_iu_sanctioned = models.BooleanField(
        "Sanctioned by India Ultimate",
        null=True,
        blank=True,
        help_text="A series event or one that needs IU membership.",
    )
    age = models.CharField(max_length=7, choices=Age.choices, null=True, blank=True)
    surface = models.CharField(max_length=5, choices=Surface.choices, null=True, blank=True)
    level = models.CharField(max_length=7, choices=Level.choices, null=True, blank=True)
    stage = models.CharField(max_length=10, choices=Stage.choices, null=True, blank=True)
    format = models.CharField(max_length=3, choices=Format.choices, null=True, blank=True)
    skill_division = models.CharField(
        max_length=10,
        choices=SkillDivision.choices,
        null=True,
        blank=True,
        help_text="Empty when the event isn't split by skill.",
    )
    is_adaptive = models.BooleanField(
        default=False,
        # Old machines still insert events without it while a deploy rolls out.
        db_default=False,
        help_text="Wheelchair or other adaptive play.",
    )

    TAG_FIELDS = (
        "is_iu_sanctioned",
        "age",
        "surface",
        "level",
        "stage",
        "format",
        "skill_division",
        "is_adaptive",
    )

    DATE_FIELDS = (
        "start_date",
        "end_date",
        "team_registration_start_date",
        "team_registration_end_date",
        "team_partial_registration_end_date",
        "team_late_penalty_end_date",
        "player_registration_start_date",
        "player_registration_end_date",
        "player_late_penalty_end_date",
    )

    SANCTION_RULE = (
        "An event in a series or needing IU membership must be sanctioned by India Ultimate."
    )

    def __str__(self) -> str:
        return self.title

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.slug:
            slug = self.get_slug()
            self.slug = slug
            self.ultimate_central_slug = slug
        return super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        if (self.is_subscription_needed or self.series_id) and self.is_iu_sanctioned is not True:
            raise ValidationError({"is_iu_sanctioned": self.SANCTION_RULE})

    def last_rostering_day(self) -> datetime.date:
        """Players can still be rostered through the late window."""
        return max(
            filter(None, [self.player_registration_end_date, self.player_late_penalty_end_date])
        )

    def last_team_registration_day(self) -> datetime.date:
        """Teams can still sign up through the late window."""
        return max(filter(None, [self.team_registration_end_date, self.team_late_penalty_end_date]))

    def roster_limit(self, match_up: str | None = None) -> int | None:
        """The most playing players a team may roster, or of one matching ("M"
        or "F") when given: the stricter of this event's limit and its series'.
        None means no limit."""
        own = {
            None: (self.max_roster_players, "total"),
            "M": (self.max_roster_male, "male"),
            "F": (self.max_roster_female, "female"),
        }
        if match_up not in own:
            return None  # a profile without its matching yet
        limit, kind = own[match_up]
        limits = [limit]
        if self.series is not None:
            limits.append(getattr(self.series, f"event_max_players_{kind}"))
        return min((n for n in limits if n is not None), default=None)

    def roster_fee(self, playing: bool) -> int:
        if playing or self.non_player_fee is None:
            return self.player_fee
        return self.non_player_fee

    def get_slug(self) -> str:
        slug = slugify_max(self.title, 45)
        unique_slug = slug

        number = 1
        while Event.objects.filter(slug=unique_slug).exists():
            unique_slug = f"{unique_slug}-{number}"
            number += 1

        return unique_slug


class Tournament(ExportModelOperationsMixin("tournament"), models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):
        DRAFT = "DFT", _("Draft")
        SCHEDULING = "SCH", _("Scheduling")
        LIVE = "LIV", _("Live")
        COMPLETED = "COM", _("Completed")

    event = models.OneToOneField(Event, on_delete=models.CASCADE, unique=True)
    teams = models.ManyToManyField(Team, related_name="tournaments", blank=True)
    partial_teams = models.ManyToManyField(Team, related_name="partial_reg_tournaments", blank=True)
    status = models.CharField(max_length=3, choices=Status.choices, default=Status.DRAFT)
    logo_light = models.FileField(upload_to="tournament_logos/", blank=True, max_length=256)
    logo_dark = models.FileField(upload_to="tournament_logos/", blank=True, max_length=256)
    rules = models.TextField(blank=True, null=True)

    initial_seeding = models.JSONField(default=dict, blank=True)
    current_seeding = models.JSONField(default=dict, blank=True)
    spirit_ranking = models.JSONField(default=list, blank=True)

    use_uc_registrations = models.BooleanField(default=False)
    seeded = models.BooleanField(default=True)

    volunteers = models.ManyToManyField(User, related_name="tournament_volunteer", blank=True)
    directors = models.ManyToManyField(User, related_name="directed_tournaments", blank=True)


@receiver(m2m_changed, sender=Tournament.teams.through)
def update_seeding_on_teams_change(
    sender: Any, instance: Tournament | Team, action: str, **kwargs: Any
) -> None:
    if action not in ("post_add", "post_remove"):
        return
    # From the Team side the instance is a Team and pk_set holds tournament ids.
    # shortcut: clear() from either side sends no pk_set and is not reseeded, reseed on
    # pre_clear/post_clear if anything starts calling it.
    tournaments: Iterable[Tournament] = (
        Tournament.objects.filter(pk__in=kwargs["pk_set"] or [])
        if kwargs["reverse"]
        else [cast(Tournament, instance)]
    )
    for tournament in tournaments:
        _reseed_tournament(tournament)


def _reseed_tournament(instance: Tournament) -> None:
    current = {team.id for team in instance.teams.all()}
    # Keep the director's order: removed teams drop out and later seeds move up,
    # new teams join at the end.
    # From the database: the instance the signal got may predate the last reorder.
    seeding = (
        Tournament.objects.filter(pk=instance.pk).values_list("initial_seeding", flat=True).first()
        or {}
    )
    kept = [
        int(seeding[seed]) for seed in sorted(seeding, key=int) if int(seeding[seed]) in current
    ]
    team_ids = kept + sorted(current - set(kept))
    if not instance.seeded and instance.status not in (
        Tournament.Status.LIVE,
        Tournament.Status.COMPLETED,
    ):
        from server.tournament.utils import update_tournament_seeding

        # Only a tournament with no order yet gets a fresh draw.
        order = team_ids if kept else draw_order(team_ids)
        drawn = dict(enumerate(order, start=1))
        applied, _ = update_tournament_seeding(instance, drawn, drawn=True)
        if applied:
            return
        team_ids = list(drawn.values())

    seeding = dict(enumerate(team_ids, start=1))

    instance.initial_seeding = seeding
    instance.current_seeding = seeding
    instance.save()


class EventRosterInvitation(ExportModelOperationsMixin("event_roster_invitation"), models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):
        PENDING = "Pending", _("Pending")
        ACCEPTED = "Accepted", _("Accepted")
        DECLINED = "Declined", _("Declined")
        EXPIRED = "Expired", _("Expired")

    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    from_user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="event_invitations_sent"
    )
    to_player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="event_invitations_received"
    )
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    expires_on = models.DateField(default=default_invitation_expiry_date)


class Registration(ExportModelOperationsMixin("registration"), models.Model):  # type: ignore[misc]
    Role = Role

    series_registration = models.ForeignKey(
        SeriesRegistration, on_delete=models.CASCADE, blank=True, null=True
    )
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    player = models.ForeignKey(Player, on_delete=models.CASCADE)
    is_playing = models.BooleanField(default=True)
    role = models.CharField(max_length=6, choices=Role.choices, default=Role.DEFAULT)
    points = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ("event", "player")

    def __str__(self) -> str:
        return f"{self.player} on {self.team}, {self.event}"


@receiver(post_save, sender=Registration)
@receiver(post_save, sender=SeriesRegistration)
def link_player_to_team(sender: Any, instance: Any, created: bool, **kwargs: Any) -> None:
    """Put a team on a player's profile when they are rostered onto it.

    A signal rather than a call in each roster path: players are rostered by the
    roster endpoint, by the series invitation flow, by the payment webhook, by two
    CSV commands and by the admin, and only this catches all six. The merge moves
    a player's whole `teams` set itself, so repointing a registration onto the
    survivor needs nothing here.

    Only on create, which holds because no path changes an existing row's player
    or team behind it: the API has no such endpoint, the admin makes the team
    read-only once the row exists, and an Ops swap (server/registration/swap.py)
    moves the links itself. Every other save -- a role, `is_playing`, the nightly
    points -- leaves who is on which team alone.

    `raw` is a fixture being loaded. It arrives with the rows in whatever order
    the dump happened to take, so the player may not exist yet, and `loaddata`
    carries its own `Player.teams` anyway.
    """
    if created and not kwargs.get("raw"):
        instance.player.teams.add(instance.team_id)


@receiver(post_delete, sender=Registration)
@receiver(post_delete, sender=SeriesRegistration)
def unlink_player_from_team(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Take the team off again once nothing rosters the player onto it.

    A player can reach one team through several registrations -- a series roster
    and an event roster, or two events in a season -- so the link only goes when
    the last of them does.

    This fires for cascades too, which is the point: deleting an event, a team or
    an account leaves no roster row behind to justify the link. It writes through
    the join table rather than `player.teams` to save fetching a player that, in
    a cascade, is on its way out anyway.

    It cannot tell a link a roster made from one the Ultimate Central import left
    behind, so taking the last roster row off a team also drops a coinciding
    import link -- 677 pairs on production are both. Accepted rather than carry a
    provenance column for a field this soft: the import is switched off, and
    linking an Ultimate Central profile again restores them.
    """
    pair = {"player_id": instance.player_id, "team_id": instance.team_id}
    if Registration.objects.filter(**pair).exists():
        return
    if SeriesRegistration.objects.filter(**pair).exists():
        return
    Player.teams.through.objects.filter(**pair).delete()


class UCRegistration(ExportModelOperationsMixin("uc_registration"), models.Model):  # type: ignore[misc]
    event = models.ForeignKey(Event, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    person = models.ForeignKey(UCPerson, on_delete=models.CASCADE)
    roles = models.JSONField()


class Pool(ExportModelOperationsMixin("pool"), models.Model):  # type: ignore[misc]
    class Ranking(models.TextChoices):
        WINS = "WIN", _("Wins")
        POWER = "PWR", _("Power rating")

    sequence_number = models.PositiveIntegerField()
    name = models.CharField(max_length=2, default="NA")
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    ranking = models.CharField(
        max_length=3, choices=Ranking.choices, db_default=Ranking.WINS, default=Ranking.WINS
    )

    initial_seeding = models.JSONField()
    results = models.JSONField()
    # A power pool's last tie-break, drawn when it is made: team id -> lot number.
    lots = models.JSONField(default=dict, db_default={}, blank=True)

    class Meta:
        unique_together = ["name", "tournament"]


class SwissRound(ExportModelOperationsMixin("swiss_round"), models.Model):  # type: ignore[misc]
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    sequence_number = models.PositiveIntegerField(default=1)
    name = models.CharField(max_length=2, default="A")
    num_rounds = models.PositiveIntegerField()
    current_round = models.PositiveIntegerField(default=0)
    initial_seeding = models.JSONField()
    results = models.JSONField()
    round_results = models.JSONField(default=dict, blank=True)
    byes = models.JSONField(default=dict, blank=True)
    lots = models.JSONField(default=dict, blank=True)

    class Meta:
        unique_together = ["name", "tournament"]


class CrossPool(ExportModelOperationsMixin("cross_pool"), models.Model):  # type: ignore[misc]
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)

    initial_seeding = models.JSONField(default=dict)
    current_seeding = models.JSONField(default=dict)


class Bracket(ExportModelOperationsMixin("bracket"), models.Model):  # type: ignore[misc]
    sequence_number = models.PositiveIntegerField()
    name = models.CharField(max_length=5, default="1-8")
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)

    initial_seeding = models.JSONField()
    current_seeding = models.JSONField()

    class Meta:
        unique_together = ["name", "tournament"]


class PositionPool(ExportModelOperationsMixin("position_pool"), models.Model):  # type: ignore[misc]
    sequence_number = models.PositiveIntegerField()
    name = models.CharField(max_length=2, default="NA")
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)

    initial_seeding = models.JSONField()
    results = models.JSONField()

    class Meta:
        unique_together = ["name", "tournament"]


# Every field the rendered Format table reads. A save limited to anything else
# cannot change it. `num_rounds` is Swiss-only and the rest are shared.
FORMAT_TABLE_FIELDS = frozenset({"name", "initial_seeding", "sequence_number", "num_rounds"})


@receiver(post_save, sender=Pool)
@receiver(post_save, sender=SwissRound)
@receiver(post_save, sender=CrossPool)
@receiver(post_save, sender=Bracket)
@receiver(post_save, sender=PositionPool)
@receiver(post_delete, sender=Pool)
@receiver(post_delete, sender=SwissRound)
@receiver(post_delete, sender=CrossPool)
@receiver(post_delete, sender=Bracket)
@receiver(post_delete, sender=PositionPool)
def update_rules_format_on_stage_change(sender: Any, instance: Any, **kwargs: Any) -> None:
    """Keep the Format table in the tournament's rules describing the real stages.

    A signal rather than a call inside each stage builder: the staff API, the
    tournament agent's apply path, the admin and the shell all create stages, and
    only this catches deletions too. `sync_rules_format` is a no-op unless the
    rules carry the managed-block markers, so it cannot surprise anyone.

    Scoring saves a stage on every submitted result, and rendering the table to
    discover it has not changed costs a query per stage type. Where the caller
    said which fields it touched, that is enough to skip: the table is built from
    names, seedings and ordering, so a write to `results` cannot affect it.
    """
    from server.tournament.rules import sync_rules_format

    update_fields = kwargs.get("update_fields")
    if update_fields is not None and not (set(update_fields) & FORMAT_TABLE_FIELDS):
        return

    try:
        tournament = instance.tournament
    except Tournament.DoesNotExist:
        return  # the tournament itself is being cascade-deleted; nothing to update
    sync_rules_format(tournament)


@receiver(post_save, sender="server.Match")
@receiver(post_delete, sender="server.Match")
def update_rules_format_on_cross_pool_match(sender: Any, instance: Any, **kwargs: Any) -> None:
    """A cross pool's Format row exists only while it has matches."""
    from server.tournament.rules import sync_rules_format

    if instance.cross_pool_id is None or kwargs.get("created") is False:
        return
    try:
        tournament = instance.tournament
    except Tournament.DoesNotExist:
        return  # cascade-deleted along with its tournament
    sync_rules_format(tournament)


class MatchScore(ExportModelOperationsMixin("match_score"), models.Model):  # type: ignore[misc]
    score_team_1 = models.PositiveIntegerField(default=0)
    score_team_2 = models.PositiveIntegerField(default=0)

    entered_by = models.ForeignKey(Player, on_delete=models.CASCADE)


class SpiritScore(ExportModelOperationsMixin("spirit_score"), models.Model):  # type: ignore[misc]
    rules = models.PositiveIntegerField()
    fouls = models.PositiveIntegerField()
    fair = models.PositiveIntegerField()
    positive = models.PositiveIntegerField()
    communication = models.PositiveIntegerField()
    total = models.PositiveIntegerField(default=0)

    mvp = models.ForeignKey(
        UCPerson, on_delete=models.CASCADE, related_name="mvp", blank=True, null=True
    )
    msp = models.ForeignKey(
        UCPerson, on_delete=models.CASCADE, related_name="msp", blank=True, null=True
    )

    mvp_v2 = models.ForeignKey(
        Player, on_delete=models.SET_NULL, related_name="mvp_v2", blank=True, null=True
    )
    msp_v2 = models.ForeignKey(
        Player, on_delete=models.SET_NULL, related_name="msp_v2", blank=True, null=True
    )

    comments = models.CharField(max_length=500, blank=True, null=True)


class TournamentField(ExportModelOperationsMixin("tournament_field"), models.Model):  # type: ignore[misc]
    name = models.CharField(max_length=25)
    address = models.CharField(max_length=25, blank=True, null=True)
    is_broadcasted = models.BooleanField(default=False)
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    location_url = models.URLField(max_length=255, null=True, blank=True)

    class Meta:
        unique_together = ["tournament", "name"]


class Match(ExportModelOperationsMixin("match"), models.Model):  # type: ignore[misc]
    class Status(models.TextChoices):
        YET_TO_FIX = "YTF", _("Yet To Fix")
        SCHEDULED = "SCH", _("Scheduled")
        COMPLETED = "COM", _("Completed")

    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE)
    pool = models.ForeignKey(Pool, on_delete=models.CASCADE, blank=True, null=True)
    cross_pool = models.ForeignKey(CrossPool, on_delete=models.CASCADE, blank=True, null=True)
    bracket = models.ForeignKey(Bracket, on_delete=models.CASCADE, blank=True, null=True)
    position_pool = models.ForeignKey(PositionPool, on_delete=models.CASCADE, blank=True, null=True)
    swiss_round = models.ForeignKey(SwissRound, on_delete=models.CASCADE, blank=True, null=True)
    sequence_number = (
        models.PositiveIntegerField()
    )  # For Cross Pool and Brackets to have round number

    name = models.CharField(max_length=20, null=True, blank=True)
    status = models.CharField(max_length=3, choices=Status.choices, default=Status.YET_TO_FIX)
    time = models.DateTimeField(null=True, blank=True)
    field = models.ForeignKey(TournamentField, on_delete=models.SET_NULL, null=True, blank=True)
    video_url = models.URLField(max_length=255, null=True, blank=True)
    duration_mins = models.PositiveIntegerField(default=75)

    team_1 = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="team_1", blank=True, null=True
    )
    team_2 = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="team_2", blank=True, null=True
    )
    placeholder_seed_1 = models.PositiveIntegerField()
    placeholder_seed_2 = models.PositiveIntegerField()

    score_team_1 = models.PositiveIntegerField(default=0)
    score_team_2 = models.PositiveIntegerField(default=0)
    suggested_score_team_1 = models.OneToOneField(
        MatchScore,
        on_delete=models.CASCADE,
        related_name="suggested_score_team_1",
        blank=True,
        null=True,
    )
    suggested_score_team_2 = models.OneToOneField(
        MatchScore,
        on_delete=models.CASCADE,
        related_name="suggested_score_team_2",
        blank=True,
        null=True,
    )

    spirit_score_team_1 = models.OneToOneField(
        SpiritScore,
        on_delete=models.CASCADE,
        related_name="spirit_score_team_1",
        blank=True,
        null=True,
    )
    spirit_score_team_2 = models.OneToOneField(
        SpiritScore,
        on_delete=models.CASCADE,
        related_name="spirit_score_team_2",
        blank=True,
        null=True,
    )

    self_spirit_score_team_1 = models.OneToOneField(
        SpiritScore,
        on_delete=models.CASCADE,
        related_name="self_spirit_score_team_1",
        blank=True,
        null=True,
    )
    self_spirit_score_team_2 = models.OneToOneField(
        SpiritScore,
        on_delete=models.CASCADE,
        related_name="self_spirit_score_team_2",
        blank=True,
        null=True,
    )

    class Meta:
        unique_together = ["tournament", "time", "field"]


class MatchStats(models.Model):
    class Status(models.TextChoices):
        FIRST_HALF = "FH", _("First Half")
        SECOND_HALF = "SH", _("Second Half")
        COMPLETED = "COM", _("Completed")

    # For the UI to know what options to show: weather Line selection page or Offense page or Defense Page
    class TeamStatus(models.TextChoices):
        PENDING_LINE_SELECTION = "PLS", _("Pending Line Selection")
        COMPLETED_LINE_SELECTION = "CLS", _("Completed Line Selection")

    class GenderRatio(models.TextChoices):
        FEMALE = "FEMALE", _("Female")
        MALE = "MALE", _("Male")
        NA = "NA", _("NA")

    match = models.OneToOneField(Match, on_delete=models.CASCADE, related_name="stats")
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, related_name="match_stats")
    status = models.CharField(max_length=3, choices=Status.choices, default=Status.FIRST_HALF)
    score_team_1 = models.PositiveIntegerField(default=0)
    score_team_2 = models.PositiveIntegerField(default=0)
    initial_possession = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="initial_possession"
    )
    current_possession = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name="current_possession"
    )
    status_team_1 = models.CharField(
        max_length=3, choices=TeamStatus.choices, default=TeamStatus.PENDING_LINE_SELECTION
    )
    status_team_2 = models.CharField(
        max_length=3, choices=TeamStatus.choices, default=TeamStatus.PENDING_LINE_SELECTION
    )
    initial_ratio = models.CharField(
        max_length=10, choices=GenderRatio.choices, default=GenderRatio.NA
    )
    current_ratio = models.CharField(
        max_length=10, choices=GenderRatio.choices, default=GenderRatio.NA
    )


class MatchEvent(models.Model):
    class EventType(models.TextChoices):
        LINE_SELECTED = "LS", _("Line Selected")
        SCORE = "SC", _("Score")
        DROP = "DR", _("Drop")
        THROWAWAY = "TA", _("Throwaway")
        BLOCK = "BL", _("Block")

    class Mode(models.TextChoices):
        OFFENSE = "OF", _("Offense")
        DEFENSE = "DE", _("Defense")

    stats = models.ForeignKey(MatchStats, on_delete=models.CASCADE, related_name="events")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="match_events")
    players = models.ManyToManyField(Player, related_name="match_events_played", blank=True)
    started_on = models.CharField(max_length=3, choices=Mode.choices)
    time = models.DateTimeField(auto_now_add=True)
    type = models.CharField(max_length=3, choices=EventType.choices)
    post_event_score_team_1 = models.PositiveIntegerField(null=True, blank=True)
    post_event_score_team_2 = models.PositiveIntegerField(null=True, blank=True)

    scored_by = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="match_events_scored", blank=True, null=True
    )
    assisted_by = models.ForeignKey(
        Player,
        on_delete=models.CASCADE,
        related_name="match_events_assisted",
        blank=True,
        null=True,
    )
    drop_by = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="match_events_drops", blank=True, null=True
    )
    throwaway_by = models.ForeignKey(
        Player,
        on_delete=models.CASCADE,
        related_name="match_events_throwaways",
        blank=True,
        null=True,
    )
    block_by = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="match_events_blocks", blank=True, null=True
    )
