import datetime
import random
import string
from http import HTTPStatus
from importlib import import_module
from typing import Any, TypeVar

from django.test import TestCase
from django.utils.timezone import now

from server.core.models import (
    Player,
    Team,
    UCPerson,
    User,
)
from server.payment_account.models import PaymentAccount, PaymentAccountInvite
from server.season import models as season_models
from server.season.models import Season
from server.subscription import catalog
from server.tournament.models import (
    Event,
    Match,
    Pool,
    Tournament,
    UCRegistration,
)

T = TypeVar("T")


# A valid POST /api/tournaments body, tags and all.
TOURNAMENT_DETAILS: dict[str, Any] = {
    "title": "Tagged Cup",
    "start_date": "2026-09-01",
    "end_date": "2026-09-02",
    "team_registration_start_date": "2026-08-01",
    "team_registration_end_date": "2026-08-10",
    "player_registration_start_date": "2026-08-11",
    "player_registration_end_date": "2026-08-20",
    "team_partial_registration_end_date": "2026-08-05",
    "team_late_penalty_end_date": "2026-08-12",
    "player_late_penalty_end_date": "2026-08-22",
    "location": "City",
    "type": "MXD",
    "team_fee": 0,
    "player_fee": 0,
    "partial_team_fee": 0,
    "team_late_penalty": 0,
    "player_late_penalty": 0,
    "is_iu_sanctioned": True,
    "age": "Masters",
    "surface": "Beach",
    "level": "Club",
    "stage": "Nationals",
    "format": "5v5",
    "skill_division": None,
    "is_adaptive": False,
    "is_subscription_needed": False,
}


def seed_seasons() -> None:
    """Put back the seasons 0146 seeded, which a transactional test flushes.

    Not 0146's own add_seasons: it sets price columns Season no longer has.
    """
    seasons = import_module("server.migrations.0146_legacy_seasons").SEASONS
    for name, start, end, *_prices in seasons:
        Season.objects.get_or_create(name=name, defaults={"start_date": start, "end_date": end})


def ensure_season_covers_today() -> None:
    """Make the season for today, with the previous one's plans, if none covers it."""
    day = season_models.today()  # type: ignore[attr-defined]
    if Season.containing(day):
        return
    start = datetime.date(day.year, 8, 1)
    if day < start:
        start = datetime.date(day.year - 1, 8, 1)
    year = start.year
    previous = Season.objects.filter(end_date__lt=start).order_by("-end_date").first()
    season = Season.objects.create(
        name=f"Season {year}-{year + 1}",
        start_date=start,
        end_date=datetime.date(year + 1, 7, 31),
    )
    if previous:
        catalog.copy_plans(previous, season)


def current_season() -> Season:
    return not_none(Season.current())


def not_none(value: T | None, message: str = "expected a value, got None") -> T:
    """Assert a value is present and hand it back with the `None` narrowed away.

    `assertIsNotNone` checks the same thing but tells mypy nothing, so callers
    then have to use the value as an Optional. Returning it is what lets the
    check and the narrowing be the same line.
    """
    if value is None:
        raise AssertionError(message)
    return value


def make_account(slug: str = "karnataka", **fields: Any) -> PaymentAccount:
    """A state's Razorpay account, with test keys that never reach Razorpay."""
    defaults: dict[str, Any] = {
        "name": "Karnataka Ultimate",
        "key_id": "rzp_test_state0000000001",
        "key_secret": "state-secret",
        "webhook_secret": "state-hook",
    }
    return PaymentAccount.objects.create(slug=slug, **{**defaults, **fields})


def make_invite(invitee: User, name: str = "Kerala Ultimate") -> PaymentAccountInvite:
    return PaymentAccountInvite.objects.create(name=name, invitee=invitee)


def fake_id(n: int) -> str:
    choices = string.digits + string.ascii_letters
    return "".join(random.choice(choices) for _ in range(n))  # noqa: S311


def fake_order(amount: int) -> dict[str, Any]:
    order_id = f"order_{fake_id(16)}"
    return {
        "order_id": order_id,
        # Razorpay's own order status, saved as returned: this is what an
        # unpaid order looks like in production, not PENDING.
        "status": "created",
        "amount": amount,
        "currency": "INR",
        "receipt": "78e1cdbe:2023-06-01:1689402191",
        "key": "rzp_test_2wH8PYPLML64BA",
        "name": "India Ultimate Hub",
        "image": "https://d36m266ykvepgv.cloudfront.net/uploads/media/o4G97mT9vR/s-448-250/upai-2.png",
        "description": "Subscription for ",
        "prefill": {"name": "John Doe", "email": "username@foo.com", "contact": "9898234512"},
    }


def wfdf_certificate_pdf(
    name: str = "John Williamson",
    code: str = "5905130059NR",
    level: str = "Advanced",
    issued: datetime.date | None = None,
    expires: datetime.date | None = None,
    glued: bool = False,
    split: int | None = None,
) -> bytes:
    """A PDF with the text of a WFDF Academy certificate, in the order pypdf
    reads it out of a real one. Some certificates read with the expiry glued
    to its label. With split, the lines from that one on go on a second page."""
    issued = issued or now().date() - datetime.timedelta(days=10)
    expires = expires or issued + datetime.timedelta(days=545)
    lines = [
        name,
        f"{issued.day} {issued:%B %Y}",
        "2",
        "Talent",
        f"Ultimate Rules {level} Accreditation",
        code,
        "Date of Issue:",
        "Certificate Code:",
        f"{expires.day} {expires:%B %Y}" + ("Date of Expiry:" if glued else ""),
    ]
    if not glued:
        lines.insert(7, "Date of Expiry:")
    return text_pdf([lines] if split is None else [lines[:split], lines[split:]])


def rules_certificate_pdf(
    name: str = "John",
    level: str = "Advanced",
    issued: datetime.date | None = None,
    expires: datetime.date | None = None,
) -> bytes:
    """A PDF with the text of a rules.wfdf.sport certificate, as pypdf reads it."""
    issued = issued or now().date() - datetime.timedelta(days=10)
    expires = expires or issued + datetime.timedelta(days=545)
    lines = [
        "WFDF Rules of Ultimate 2025-2028",
        "CERTIFICATE OF ACCREDITATION",
        "awarded to",
        name,
        "on",
        f"{issued:%B} {issued.day}, {issued.year}",
        "for",
        f"{level} Accreditation",
        "expires",
        f"{expires:%B} {expires.day}, {expires.year}",
        "84946",
        "player@example.com",
    ]
    return text_pdf([lines])


def text_pdf(pages: list[list[str]]) -> bytes:
    """A PDF with each list of lines as one page."""
    font = 3 + 2 * len(pages)
    kids = b" ".join(b"%d 0 R" % (3 + 2 * i) for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)),
    ]
    for i, page in enumerate(pages):
        text = " ".join(f"({line}) Tj 0 -20 Td" for line in page)
        stream = f"BT /F1 12 Tf 50 750 Td {text} ET".encode()
        objects += [
            (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R"
                b" /Resources << /Font << /F1 %d 0 R >> >> >>" % (4 + 2 * i, font)
            ),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        ]
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    pdf = b"%PDF-1.7\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return pdf


def create_player(user: User) -> Player:
    return Player.objects.create(user=user, date_of_birth=now().date())


def create_event(title: str) -> Event:
    today = now()
    days = random.randint(30, 100)  # noqa: S311
    start = (datetime.timedelta(days=days) + today).date()
    end = (datetime.timedelta(days=days + 2) + today).date()
    team_reg_start = today - datetime.timedelta(days=14)
    team_reg_end = today - datetime.timedelta(days=7)
    player_reg_start = team_reg_end + datetime.timedelta(days=1)
    player_reg_end = end - datetime.timedelta(days - 1)
    return Event.objects.create(
        title=title,
        start_date=start,
        end_date=end,
        team_registration_start_date=team_reg_start,
        team_registration_end_date=team_reg_end,
        player_registration_start_date=player_reg_start,
        player_registration_end_date=player_reg_end,
    )


def add_teams_to_event(event: Event, no_of_teams: int) -> list[Team]:
    teams = []
    for i in range(1, no_of_teams + 1):
        team = Team.objects.create(name="Team " + str(i), ultimate_central_id=i)
        teams.append(team)

    person = UCPerson.objects.create(email="john@gmail.com", slug="john")

    for team in teams:
        UCRegistration.objects.create(
            event=event, team=team, person=person, roles=["admin", "player"]
        )

    return teams


def create_tournament(event: Event) -> Tournament:
    tournament = Tournament.objects.create(event=event, use_uc_registrations=True)

    team_list = UCRegistration.objects.filter(event=event).values_list("team", flat=True).distinct()
    for team_id in team_list:
        tournament.teams.add(team_id)

    tournament.refresh_from_db()
    return tournament


def create_pool(name: str, tournament: Tournament, seeding: list[int]) -> Pool:
    pool_seeding = {}
    pool_results = {}
    for i, seed in enumerate(seeding):
        team_id = tournament.initial_seeding[str(seed)]

        pool_seeding[seed] = team_id
        pool_results[team_id] = {
            "rank": i + 1,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "GF": 0,  # Goals For
            "GA": 0,  # Goals Against
        }

    pool = Pool(
        sequence_number=1,
        name=name,
        tournament=tournament,
        initial_seeding=dict(sorted(pool_seeding.items())),
        results=pool_results,
    )
    pool.save()

    pool_seeding_list = list(map(int, pool.initial_seeding.keys()))

    for i, x in enumerate(pool_seeding_list):
        for _j, y in enumerate(pool_seeding_list[i + 1 :], i + 1):
            match = Match(
                tournament=tournament,
                pool=pool,
                sequence_number=1,
                placeholder_seed_1=x,
                placeholder_seed_2=y,
            )

            match.save()

    return pool


def start_tournament(tournament: Tournament) -> None:
    matches = Match.objects.filter(tournament=tournament).exclude(pool__isnull=True)

    for match in matches:
        team_1_id = tournament.initial_seeding[str(match.placeholder_seed_1)]
        team_2_id = tournament.initial_seeding[str(match.placeholder_seed_2)]

        team_1 = Team.objects.get(id=team_1_id)
        team_2 = Team.objects.get(id=team_2_id)

        match.team_1 = team_1
        match.team_2 = team_2
        match.status = Match.Status.SCHEDULED

        match.save()

    # Also assign teams to Swiss round 1 matches
    swiss_r1_matches = Match.objects.filter(
        tournament=tournament, swiss_round__isnull=False, sequence_number=1
    )
    for match in swiss_r1_matches:
        team_1_id = tournament.initial_seeding[str(match.placeholder_seed_1)]
        team_2_id = tournament.initial_seeding[str(match.placeholder_seed_2)]

        match.team_1 = Team.objects.get(id=team_1_id)
        match.team_2 = Team.objects.get(id=team_2_id)
        match.status = Match.Status.SCHEDULED
        match.save()

    tournament.status = Tournament.Status.LIVE
    tournament.save()


class ApiBaseTestCase(TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.username = "username@foo.com"
        self.password = "password"
        self.user = user = User.objects.create(
            username=self.username, email=self.username, first_name="John", last_name="Williamson"
        )
        user.set_password(self.password)
        user.save()
        person = UCPerson.objects.create(email=self.username, slug="username")
        self.player = Player.objects.create(
            user=self.user, date_of_birth="1990-01-01", ultimate_central_id=person.id
        )
        self.player.refresh_from_db()
        self.event = create_event("NCS Sectionals 2023")
        self.teams = add_teams_to_event(self.event, 8)
        UCRegistration.objects.create(
            event=self.event, team=self.teams[0], person=person, roles=["admin", "player"]
        )
        self.tournament = create_tournament(self.event)
        self.season = Season.objects.get(name="Season 2024-2025")

    def login(self) -> None:
        response = self.client.post(
            "/api/login",
            data={"username": self.username, "password": self.password},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
