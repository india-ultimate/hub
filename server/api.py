import contextlib
import csv
import datetime
import functools
import hashlib
import io
import logging
import re
from base64 import b32encode
from collections.abc import Callable
from http import HTTPStatus
from io import StringIO
from typing import Any, cast

import cloudinary
import cloudinary.exceptions
import cloudinary.uploader
import pyotp
import sentry_sdk
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.base_user import AbstractBaseUser
from django.core import mail
from django.core.exceptions import PermissionDenied, SuspiciousOperation, ValidationError
from django.core.files.storage import default_storage
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Avg, Count, F, OuterRef, Prefetch, Q, QuerySet, Subquery, Value
from django.db.models.functions import Concat, ExtractYear
from django.db.utils import IntegrityError
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.utils.text import slugify
from django.utils.timezone import now
from django.views.decorators.csrf import csrf_exempt
from ninja import NinjaAPI, UploadedFile
from ninja.errors import HttpError
from ninja.pagination import PageNumberPagination, paginate
from ninja.params.functions import File, Query
from ninja.security import django_auth
from ninja.utils import check_csrf

from server.accreditation.api import router as accreditation_router
from server.ai.api import router as ai_router
from server.announcements.api import router as announcements_router
from server.announcements.models import Announcement
from server.announcements.schema import AnnouncementHeadlineSchema
from server.calendars.api import router as calendars_router
from server.committee.api import router as committees_router
from server.core import otp as otp_limits
from server.core.accounts import find_login_user, find_user, resolve_login_user
from server.core.cities import city_label, normalise_city
from server.core.models import (
    CollegeId,
    CommentaryInfo,
    Guardianship,
    OTPAttempt,
    Player,
    StatesUTs,
    Team,
    UCPerson,
    User,
    Vaccination,
)
from server.duplicates.players.api import router as merge_router
from server.duplicates.players.identity import full_email_match
from server.duplicates.teams.api import router as team_merge_router
from server.election.api import router as election_router
from server.eligibility.api import router as eligibility_router
from server.forms.api import router as forms_router
from server.guardians.access import minor_cutoff
from server.guardians.api import guardian_router
from server.guardians.api import link_router as guardian_link_router
from server.guardians.emails import send_link
from server.home.api import router as home_router
from server.home.cached import cached
from server.home.schema import TeamFacetsSchema
from server.home.teams import facets as team_facet_counts
from server.home.teams import search as team_search
from server.mcp.apps_api import router as connected_apps_router
from server.middleware import unlogged
from server.national_teams.api import router as national_teams_router
from server.partners.api import router as partners_router
from server.partners.models import TournamentPartner
from server.passkey_utils import PassKeyClient
from server.payment_account.api import router as payment_account_router
from server.payment_account.setup_api import router as setup_router
from server.player_profile.api import router as player_profile_router
from server.receipts.api import router as receipts_router
from server.registration.api import router as registration_router
from server.registration.state import (
    PAID_REMOVAL_REFUSED,
    build_context,
    entry_reasons,
    removal_refused,
)
from server.reminders.api import router as reminders_router
from server.schema import (
    CodeOfConductFormSchema,
    CollegeIdFormSchema,
    CollegeIdSchema,
    CommentaryInfoFormSchema,
    CommentaryInfoSchema,
    ContactFormSchema,
    Credentials,
    GuardianshipFormSchema,
    MeSchema,
    NotVaccinatedFormSchema,
    OTPLoginCredentials,
    OTPRequestCredentials,
    OTPRequestResponse,
    PasskeyRequestSchema,
    PasskeyResponseSchema,
    PlayerFormSchema,
    PlayerSchema,
    PlayerTinySchema,
    RegistrationGuardianSchema,
    RegistrationOthersSchema,
    RegistrationSchema,
    RegistrationWardSchema,
    Response,
    RosterPlayerSchema,
    TeamCreateSchema,
    TeamNameUpdateSchema,
    TeamSchema,
    TeamSearchSchema,
    TeamUpdateSchema,
    TopScoreCredentials,
    UserAccessSchema,
    UserFormSchema,
    UserSearchSchema,
    VaccinatedFormSchema,
    VaccinationSchema,
    WaiverFormSchema,
)
from server.season.api import router as season_router
from server.season.models import Season
from server.series.api import router as series_router
from server.series.models import Role, SeriesRegistration, is_playing_role
from server.servicerequests.api import router as servicerequests_router
from server.subscription import eligibility
from server.subscription.api import may_see
from server.subscription.api import router as subscription_router
from server.subscription.bulk_check import get_subscription_status
from server.subscription.models import Subscription
from server.task.api import router as task_router
from server.team_profile.api import router as team_profile_router
from server.ticket.api import ticket_api
from server.top_score_utils import TopScoreClient
from server.tournament.match_stats_min import (
    handle_all_events,
    handle_full_time,
    handle_half_time,
    handle_switch_offense,
    handle_undo,
)
from server.tournament.models import (
    Bracket,
    CrossPool,
    Event,
    Match,
    MatchEvent,
    MatchScore,
    MatchStats,
    Pool,
    PositionPool,
    Registration,
    SwissRound,
    Tournament,
    TournamentField,
    UCRegistration,
)
from server.tournament.schema import (
    AddOrRemoveTeamRegistrationSchema,
    AddToRosterSchema,
    BracketCreateSchema,
    BracketSchema,
    CrossPoolSchema,
    EventSchema,
    MatchCreateSchema,
    MatchEventCreateSchema,
    MatchSchema,
    MatchScoreSchema,
    MatchStatsCreateSchema,
    MatchStatsSchema,
    MatchUpdateSchema,
    PoolCreateSchema,
    PoolSchema,
    PositionPoolCreateSchema,
    PositionPoolSchema,
    PublicMatchSchema,
    PublicMatchStatsSchema,
    PublicRosterEntrySchema,
    PublicUCRegistrationSchema,
    RecentMatchSchema,
    RosterPointsSchema,
    SpiritScoreSubmitSchema,
    SpiritScoreUpdateSchema,
    SwissRoundCreateSchema,
    SwissRoundSchema,
    TournamentCardsSchema,
    TournamentCreateFromEventSchema,
    TournamentCreateSchema,
    TournamentDirectorAddSchema,
    TournamentFieldCreateSchema,
    TournamentFieldSchema,
    TournamentFieldUpdateSchema,
    TournamentMinSchema,
    TournamentPlayerRegistrationSchema,
    TournamentPlayerRegistrationUpdateSchema,
    TournamentRulesSchema,
    TournamentSchema,
    TournamentSeededSchema,
    TournamentUpdateSeedingSchema,
    UCRegistrationSchema,
    public_match_stats,
    public_matches,
)
from server.tournament.utils import (
    SpiritScoreError,
    as_match_time,
    build_bracket,
    build_pool,
    build_position_pool,
    build_swiss_round,
    can_manage_tournament,
    can_register_player_to_series_event,
    create_spirit_scores,
    draw_tournament_seeding,
    get_bracket_match_name,
    get_default_rules,
    is_submitted_scores_equal,
    parse_match_time,
    populate_fixtures,
    rerun_swiss_round,
    roster_player,
    series_role,
    set_tournament_seeded,
    update_match_score_and_results,
    update_tournament_seeding,
    update_tournament_spirit_rankings,
    user_tournament_teams,
)
from server.tournament.utils import start_tournament as begin_tournament
from server.tournament_agent.api import router as tournament_agent_router
from server.transaction.api import router as transaction_router
from server.types import message_response
from server.utils import (
    IMAGE_TYPES,
    PDF_TYPE,
    csv_safe,
    if_dates_are_not_in_order,
    is_today_in_between_dates,
    slugify_max,
    today,
    upload_problem,
)
from server.wrapped.api import router as wrapped_router

# Initialize Cloudinary
cloudinary.config(
    cloud_name=settings.CLOUDINARY_CLOUD_NAME,
    api_key=settings.CLOUDINARY_API_KEY,
    api_secret=settings.CLOUDINARY_API_SECRET,
)

logger = logging.getLogger(__name__)


STALE_SESSION = "Your session needs a refresh. Reload the page and try again."
VOLUNTEERS_START_STATS = (
    "Only tournament volunteers can start stats. "
    "Ask a tournament director to add you as a volunteer."
)
VOLUNTEERS_RECORD_STATS = (
    "Only tournament volunteers can record stats. "
    "Ask a tournament director to add you as a volunteer."
)


def _check_csrf(view_func: Callable[..., Any]) -> Callable[..., Any]:
    """What ninja 0.22's csrf=True did: check every unsafe request, auth=None
    ones (login, OTP, passkeys) included, unless the view is csrf_exempt.
    ninja 1.x checks CSRF only inside cookie auth (django_auth)."""

    @functools.wraps(view_func)
    def checked(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
        if check_csrf(request, view_func):
            return JsonResponse({"message": STALE_SESSION}, status=403)
        return view_func(request, *args, **kwargs)

    return checked


COMMENTARY_HEADER = [
    "Team",
    "Player",
    "Jersey",
    "Match up",
    "How they started",
    "What drew them in",
    "Favourite role",
    "Favourite moment",
    "Interests",
    "Fun fact",
]

# The labels the roster shows, as in frontend/src/constants.js.
MATCH_UPS = {"F": "Female-matching", "M": "Male-matching"}

api = NinjaAPI(auth=django_auth)
api.add_decorator(_check_csrf)


@api.exception_handler(HttpError)
def http_error(request: HttpRequest, exc: HttpError) -> HttpResponse:
    """Ninja's own answer, except its cookie-auth CSRF refusal says what to do."""
    if exc.status_code == HTTPStatus.FORBIDDEN and str(exc) == "CSRF check Failed":
        return api.create_response(request, {"message": STALE_SESSION}, status=403)
    return api.create_response(request, {"detail": str(exc)}, status=exc.status_code)


@api.exception_handler(SuspiciousOperation)
def unreadable(request: HttpRequest, exc: SuspiciousOperation) -> HttpResponse:
    return api.create_response(request, {"message": "Hub couldn't read that request."}, status=400)


@api.exception_handler(PermissionDenied)
def forbidden(request: HttpRequest, exc: PermissionDenied) -> HttpResponse:
    return api.create_response(request, {"message": "You don't have access to this."}, status=403)


@api.exception_handler(Exception)
def crashed(request: HttpRequest, exc: Exception) -> HttpResponse:
    """Say something broke, and give the Sentry reference, not a bare 500 page."""
    # Not logger.error: Sentry would report it a second time.
    logger.warning("API request failed", exc_info=exc)
    event_id = sentry_sdk.capture_exception(exc)
    message = "Something went wrong on Hub's side. We've been told."
    if event_id:
        message += f" Reference: {event_id}"
    return api.create_response(request, {"message": message}, status=500)


@api.exception_handler(cloudinary.exceptions.Error)
def cloudinary_failed(request: HttpRequest, exc: cloudinary.exceptions.Error) -> HttpResponse:
    """A file couldn't reach Cloudinary: say so, instead of a 500."""
    logger.error("Cloudinary upload failed", exc_info=exc)
    return api.create_response(
        request, {"message": "Couldn't save the file. Try again."}, status=400
    )


class AuthenticatedHttpRequest(HttpRequest):
    user: User


def _deny_unless_manager(user: User, tournament: Tournament) -> tuple[int, message_response] | None:
    if not can_manage_tournament(user, tournament):
        return 401, {"message": "Only staff or assigned tournament directors can do this"}
    return None


# Routers
api.add_router("/seasons", season_router)
api.add_router("/", subscription_router)
api.add_router("/", receipts_router)
api.add_router("/", accreditation_router)
api.add_router("/registration", registration_router)
api.add_router("/series/", series_router)
api.add_router("/transactions", transaction_router)
api.add_router("/payment-accounts/setup", setup_router)
api.add_router("/payment-accounts", payment_account_router)
api.add_router("/partners", partners_router)
api.add_router("/forms", forms_router)
api.add_router("/ticket", ticket_api)
api.add_router("/ai", ai_router)
api.add_router("/merge-accounts", merge_router)
api.add_router("/election", election_router)
api.add_router("/tournament-agent", tournament_agent_router)
api.add_router("/service-requests", servicerequests_router)
api.add_router("/team-merge", team_merge_router)
api.add_router("/announcements", announcements_router)
api.add_router("/committees", committees_router)
api.add_router("/reminders", reminders_router)
api.add_router("/calendar", calendars_router)
api.add_router("/eligibility", eligibility_router)
api.add_router("/task", task_router)
api.add_router("/wrapped", wrapped_router)
api.add_router("/national-teams", national_teams_router)
api.add_router("/home", home_router)
api.add_router("/player-profile", player_profile_router)
api.add_router("/team-profile", team_profile_router)
api.add_router("/", connected_apps_router)
api.add_router("/guardians", guardian_link_router)
api.add_router("/players", guardian_router)

# User #########


@api.get("/me", response={200: MeSchema})
def me(request: AuthenticatedHttpRequest) -> User:
    return request.user


@api.get(
    "/me/access",
    response={200: UserAccessSchema, 400: Response, 401: Response},
)
def me_access(
    request: AuthenticatedHttpRequest, tournament_slug: str
) -> tuple[int, dict[str, bool | set[int] | str | int | None]]:
    try:
        event = Event.objects.get(slug=tournament_slug)
        tournament = Tournament.objects.get(event=event)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}
    except Event.DoesNotExist:
        return 400, {"message": "Event does not exist"}

    player_team_id, admin_team_ids = user_tournament_teams(tournament, request.user)

    return 200, {
        "is_staff": request.user.is_staff,
        "is_tournament_admin": request.user.is_tournament_admin,
        "is_tournament_director": tournament.directors.filter(pk=request.user.pk).exists(),
        "playing_team_id": player_team_id,
        "admin_team_ids": admin_team_ids,
        "is_tournament_volunteer": request.user in tournament.volunteers.all(),
    }


@api.get("/me/registrations", response={200: list[TournamentPlayerRegistrationSchema]})
def me_registrations(request: AuthenticatedHttpRequest) -> list[Registration]:
    try:
        player = request.user.player_profile
    except Player.DoesNotExist:
        return []

    return list(Registration.objects.filter(player=player).order_by("-event__start_date"))


@api.get("/me/subscription", response={200: dict[str, Any], 404: Response})
def me_subscription(
    request: AuthenticatedHttpRequest,
) -> tuple[int, dict[str, Any] | message_response]:
    try:
        player = request.user.player_profile
    except Player.DoesNotExist:
        return 404, {"message": "Player profile not found"}

    subscription = player.current_subscription
    if not subscription:
        return 200, {
            "has_subscription": False,
            "is_active": False,
        }

    return 200, {
        "has_subscription": True,
        "is_active": subscription.is_active,
    }


# Users ##########


# Enough to pick someone from, too few to page through everyone.
USER_SEARCH_MIN_LENGTH = 3
USER_SEARCH_LIMIT = 20


def _name_or_email(user: Any, text: str, username_field: str) -> Q:
    """Names match for everyone. An address matches only whole for everyone but staff,
    so no one can probe for one a few characters at a time."""
    match = Q(full_name__icontains=text)
    if user.is_staff:
        return match | Q(**{f"{username_field}__icontains": text})
    return match | full_email_match(text, username_field)


def _too_short(user: Any, text: str) -> bool:
    return not user.is_staff and len(text) < USER_SEARCH_MIN_LENGTH


@api.get("/users/search", response={200: list[UserSearchSchema]})
def search_users(request: AuthenticatedHttpRequest, text: str = "") -> QuerySet[User] | list[User]:
    text = text.strip().lower()
    if len(text) < USER_SEARCH_MIN_LENGTH:
        return []
    return (
        User.objects.annotate(full_name=Concat("first_name", Value(" "), "last_name"))
        .filter(_name_or_email(request.user, text, "username"))
        .order_by("full_name", "id")[:USER_SEARCH_LIMIT]
    )


# Players ##########


def _attach_subscription_prefetch(players: list[Player]) -> None:
    """Bulk-load what schema.py's subscription resolver needs.

    `Player.current_subscription` runs its own query per player; for a page of
    players that's several queries per row.
    Load it all here in a handful of queries, fixed regardless of page size,
    and stash it on each player for the resolvers to pick up.
    """
    ids = [p.id for p in players]
    if not ids:
        return
    current_season = Season.current()

    held_current_by_player: dict[int, Subscription] = {}
    if current_season is not None:
        held_current_by_player = {
            sub.player_id: sub
            for sub in Subscription.objects.filter(player_id__in=ids, season=current_season)
            .live()
            .select_related("season")
        }

    missing_ids = [pid for pid in ids if pid not in held_current_by_player]
    future_by_player: dict[int, Subscription] = {}
    if missing_ids:
        for sub in (
            Subscription.objects.filter(player_id__in=missing_ids, start_date__gt=today())
            .live()
            .select_related("season")
            .order_by("player_id", "start_date")
        ):
            future_by_player.setdefault(sub.player_id, sub)

    for player in players:
        held_current = held_current_by_player.get(player.id)
        player._prefetched_subscription = held_current or future_by_player.get(player.id)


@api.get("/players", response={200: list[dict[str, Any]], 403: Response})
def list_players(
    request: AuthenticatedHttpRequest, full_schema: bool = False
) -> tuple[int, list[dict[str, Any]] | message_response]:
    # Every player's email and phone: only the staff's player list reads it.
    if not request.user.is_staff:
        return 403, {"message": "Only staff can list every player"}
    schema = PlayerSchema if full_schema else PlayerTinySchema
    # This list is not paginated, and both schemas read a player's name, email,
    # phone, subscription and teams -- five queries each over every player there is.
    players = list(Player.objects.select_related("user").prefetch_related("teams"))
    _attach_subscription_prefetch(players)
    return 200, [schema.model_validate(p).model_dump(mode="json") for p in players]


@api.get("/players/search", response={200: list[PlayerTinySchema]})
@paginate(PageNumberPagination, page_size=5)
def search_players(request: AuthenticatedHttpRequest, text: str = "") -> QuerySet[Player]:
    text = text.strip().lower()
    if _too_short(request.user, text):
        return Player.objects.none()
    found = (
        Player.objects.annotate(full_name=Concat("user__first_name", Value(" "), "user__last_name"))
        .filter(_name_or_email(request.user, text, "user__username"))
        .order_by("full_name", "id")
    )
    return found if request.user.is_staff else found[:USER_SEARCH_LIMIT]


@api.get("/players/recommend", response={200: list[PlayerTinySchema], 400: Response})
@paginate(PageNumberPagination, page_size=5)
def recommend_players(
    request: AuthenticatedHttpRequest, team_slug: str
) -> QuerySet[Player] | tuple[int, message_response]:
    try:
        team = Team.objects.get(slug=team_slug)
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    # Get players who have registered with this team before
    # Count their registrations and order by most frequent players first
    return (
        Player.objects.filter(registration__team=team)
        .annotate(
            registration_count=Count("registration"),
            full_name=Concat("user__first_name", Value(" "), "user__last_name"),
        )
        .order_by("-registration_count", "full_name")
        .distinct()
    )


@api.get(
    "/players/{player_id}",
    response={
        # PlayerSchema or RosterPlayerSchema: ninja can't validate a union of
        # schemas with resolvers, so each is serialized here.
        200: dict[str, Any],
        400: Response,
        403: Response,
        404: Response,
    },
)
def get_player(
    request: AuthenticatedHttpRequest, player_id: int
) -> tuple[int, dict[str, Any] | message_response]:
    """A player in full for themselves, their guardian and staff. An admin of a
    team whose roster holds them gets what paying for them needs."""
    try:
        player = Player.objects.get(id=player_id)
    except Player.DoesNotExist:
        return 404, {"message": "Player not found"}
    if may_see(request.user, player):
        return 200, PlayerSchema.model_validate(player).model_dump(mode="json")
    if Team.objects.filter(admins=request.user, roster_entries__player=player).exists():
        return 200, RosterPlayerSchema.model_validate(player).model_dump(mode="json")
    return 403, {"message": "You can't see this player's details"}


# Teams #########
@api.get("/health", auth=None)
def health(request: HttpRequest) -> dict[str, str]:
    # Fly's HTTP check. No DB query, so a Postgres blip doesn't fail every machine.
    return {"status": "ok"}


@api.get("/teams", auth=None, response={200: list[TeamSchema]})
def list_teams(request: AuthenticatedHttpRequest) -> QuerySet[Team]:
    return Team.objects.prefetch_related("admins").order_by("name")


@api.get("/teams/search", auth=None, response={200: list[TeamSearchSchema]})
@paginate(PageNumberPagination, page_size=10)
def search_teams(
    request: AuthenticatedHttpRequest,
    text: str = "",
    city: str = "",
    team_type: str = Query("", alias="type"),
    active: bool = False,
) -> QuerySet[Team]:
    return team_search(text, city, team_type, active)


@api.get("/teams/facets", auth=None, response={200: TeamFacetsSchema})
def team_facets(
    request: AuthenticatedHttpRequest, text: str = "", city: str = "", active: bool = False
) -> Any:
    return team_facet_counts(text, city, active)


@api.get("/teams/cities", auth=None, response={200: list[str]})
def team_cities(request: AuthenticatedHttpRequest) -> Any:
    def cities() -> list[str]:
        found = Team.objects.exclude(city__isnull=True).exclude(city="")
        keys = {normalise_city(city) for city in found.values_list("city", flat=True).distinct()}
        return sorted(city_label(key) for key in keys if key)

    return cached("teams:cities", cities, 300)


@api.get("/team/{team_slug}", auth=None, response={200: TeamSchema, 400: Response})
def get_team(
    request: AuthenticatedHttpRequest, team_slug: str
) -> tuple[int, Team | message_response]:
    try:
        team = Team.objects.get(slug=team_slug)
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    return 200, team


@api.put("/teams/edit-name", response={200: TeamSchema, 400: Response, 401: Response})
def update_team_name(
    request: AuthenticatedHttpRequest,
    team_details: TeamNameUpdateSchema,
) -> tuple[int, Team | message_response]:
    try:
        team = Team.objects.get(id=team_details.id)
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    if request.user not in team.admins.all():
        return 401, {"message": "Only team admins can edit the team's name"}

    team.name = team_details.name.strip()

    # update team slug
    slug = slugify_max(team_details.name, 45)
    unique_slug = slug

    number = 1
    while Team.objects.filter(slug=unique_slug).exclude(id=team.id).exists():
        unique_slug = f"{slug}-{number}"
        number += 1

    team.slug = unique_slug
    team.save()

    return 200, team


@api.post("/teams/edit", response={200: TeamSchema, 400: Response})
def update_team(
    request: AuthenticatedHttpRequest,
    team_details: TeamUpdateSchema,
    image: UploadedFile | None = File(None),  # noqa: B008
) -> tuple[int, Team | message_response]:
    try:
        team = Team.objects.get(id=team_details.id)
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    if request.user not in team.admins.all():
        return 400, {"message": "User not an admin of the team"}
    if image is not None and (problem := upload_problem(image, IMAGE_TYPES, "team logo")):
        return 400, {"message": problem}

    if team_details.admin_ids is not None and len(team_details.admin_ids) == 0:
        return 400, {"message": "Admin IDs cant be empty"}
    if team_details.admin_ids is not None:
        if request.user.id not in team_details.admin_ids:
            return 400, {"message": "You can't remove yourself as an admin"}
        admins = list(User.objects.filter(id__in=team_details.admin_ids))
        if len(admins) != len(set(team_details.admin_ids)):
            return 400, {"message": "Some of those admins don't exist"}

    # Checked before anything is saved: the column rejects these (or the
    # response does), and the row would already be changed by then.
    if team_details.category is not None and team_details.category not in Team.CategoryTypes:
        return 400, {"message": "That team category doesn't exist"}
    if team_details.state_ut is not None and team_details.state_ut not in StatesUTs:
        return 400, {"message": "That state or UT doesn't exist"}
    max_city = cast(int, Team._meta.get_field("city").max_length)
    if team_details.city is not None and len(team_details.city) > max_city:
        return 400, {"message": "That city name is too long"}

    if team_details.category is not None:
        team.category = team_details.category
    if team_details.state_ut is not None:
        team.state_ut = team_details.state_ut
    if team_details.city is not None:
        team.city = team_details.city
    if image is not None:
        team.image = image

    team.save()

    if team_details.admin_ids is not None:
        # The form sends the admins to keep, so ones left out are removed.
        team.admins.set(admins)

    return 200, team


@api.post("/teams", response={200: TeamSchema, 400: Response})
def create_team(
    request: AuthenticatedHttpRequest,
    team_details: TeamCreateSchema,
    image: UploadedFile = File(...),  # noqa: B008
) -> tuple[int, Team | message_response]:
    if not image:
        return 400, {"message": "Team logo needs to be uploaded!"}
    if problem := upload_problem(image, IMAGE_TYPES, "team logo"):
        return 400, {"message": problem}

    team = Team(
        name=team_details.name,
        category=team_details.category,
        state_ut=team_details.state_ut,
        city=team_details.city,
        image=image,
    )
    team.save()
    team.admins.add(request.user)

    return 200, team


# Login #########


@api.post("/login", auth=None, response={200: MeSchema, 403: Response, 429: Response})
def api_login(
    request: HttpRequest, credentials: Credentials
) -> tuple[int, AbstractBaseUser | message_response]:
    username = credentials.username.strip().lower()
    ip = otp_limits.client_ip(request)
    if wait := otp_limits.attempt(OTPAttempt.Kind.PASSWORD, username, ip):
        return 429, otp_limits.too_many(wait)
    user = authenticate(request, username=username, password=credentials.password)
    if user is not None:
        otp_limits.withdraw(OTPAttempt.Kind.PASSWORD, username, ip)
        login(request, user)

        return 200, user
    else:
        return 403, {"message": "Invalid credentials"}


@api.post("/logout", response={200: Response})
@csrf_exempt
def api_logout(request: AuthenticatedHttpRequest) -> tuple[int, message_response]:
    logout(request)
    return 200, {"message": "Logged out"}


def get_email_hash(email: str) -> str:
    email_hash = hashlib.sha256()
    email_hash.update(email.encode("utf-8"))
    email_hash.update(settings.OTP_EMAIL_HASH_KEY.encode("utf-8"))
    return b32encode(email_hash.hexdigest().encode("utf-8")).decode("utf-8")


@api.post("/send-otp", auth=None, response={200: OTPRequestResponse, 400: Response, 429: Response})
def get_otp(
    request: HttpRequest, credentials: OTPRequestCredentials
) -> tuple[int, dict[str, int] | message_response]:
    credentials.email = credentials.email.strip().lower()
    try:
        validate_email(credentials.email)
    except ValidationError:
        return 400, {"message": "Enter a valid email address."}
    ip = otp_limits.client_ip(request)
    if wait := otp_limits.attempt(OTPAttempt.Kind.SEND, credentials.email, ip):
        return 429, otp_limits.too_many(wait)
    email_hash = get_email_hash(credentials.email)
    totp = pyotp.TOTP(email_hash)
    current_ts = int(now().timestamp())
    otp = totp.generate_otp(current_ts)

    subject = "OTP to Sign in to India Ultimate Hub"
    html_message = render_to_string("otp_email.html", {"otp": otp})
    plain_message = strip_tags(html_message)
    from_email = settings.EMAIL_HOST_USER
    to = credentials.email

    mail.send_mail(subject, plain_message, from_email, [to], html_message=html_message)

    return 200, {"otp_ts": current_ts}


# How old an emailed code may be, and how far ahead a client's clock may run.
OTP_MAX_AGE = 10 * 60
OTP_MAX_SKEW = 30


@api.post(
    "/otp-login", auth=None, response={200: MeSchema, 403: Response, 404: Response, 429: Response}
)
def otp_login(
    request: HttpRequest, credentials: OTPLoginCredentials
) -> tuple[int, User | message_response]:
    credentials.email = credentials.email.strip().lower()
    ip = otp_limits.client_ip(request)
    if wait := otp_limits.attempt(OTPAttempt.Kind.GUESS, credentials.email, ip):
        return 429, otp_limits.too_many(wait)
    age = now().timestamp() - credentials.otp_ts
    if not -OTP_MAX_SKEW <= age <= OTP_MAX_AGE:
        return 403, {"message": "This code has expired. Ask for a new one."}
    email_hash = get_email_hash(credentials.email)
    totp = pyotp.TOTP(email_hash)
    actual_otp = totp.generate_otp(credentials.otp_ts)

    if actual_otp == credentials.otp:
        user = resolve_login_user(credentials.email)
        request.user = user
        login(request, user)

        return 200, user

    return 403, {"message": "Invalid OTP"}


passkey_client = PassKeyClient()


@api.post("/passkey/create/start", response={200: PasskeyResponseSchema, 400: Response})
def passkey_start_creation(request: AuthenticatedHttpRequest) -> tuple[int, message_response]:
    data, error, _ = passkey_client.start_registration(str(request.user.id), request.user.username)

    if error:
        return 400, {"message": error}

    return 200, {"passkey_response": data}


@api.post("/passkey/create/finish", response={200: Response, 400: Response})
def passkey_finish_creation(
    request: AuthenticatedHttpRequest, body: PasskeyRequestSchema
) -> tuple[int, message_response]:
    _data, error, _ = passkey_client.finish_registration(body.passkey_request)

    if error:
        return 400, {"message": error}

    return 200, {"message": "Success"}


@api.post("/passkey/login/start", auth=None, response={200: PasskeyResponseSchema, 400: Response})
def passkey_start_login(request: HttpRequest) -> tuple[int, message_response]:
    data, error, _ = passkey_client.start_login()

    if error:
        return 400, {"message": error}

    return 200, {"passkey_response": data}


@api.post("/passkey/login/finish", auth=None, response={200: MeSchema, 400: Response})
def passkey_finish_login(
    request: HttpRequest, body: PasskeyRequestSchema
) -> tuple[int, User | message_response]:
    _data, error, user_id = passkey_client.finish_login(body.passkey_request)

    if error:
        return 400, {"message": error}

    user = find_user(int(user_id))
    if user is None or not user.is_active:
        return 400, {"message": "User does not exist"}

    request.user = user
    login(request, user)
    return 200, user


# Registration #########


@api.post("/registration", response={200: PlayerSchema, 400: Response})
def register_self(
    request: AuthenticatedHttpRequest, registration: RegistrationSchema
) -> tuple[int, Player | message_response]:
    return do_register(request.user, registration)


@api.put("/registration", response={200: PlayerSchema, 400: Response})
def edit_registration(
    request: AuthenticatedHttpRequest, registration: RegistrationSchema
) -> tuple[int, Player | message_response]:
    if not registration.player_id:
        return 400, {"message": "Need a player ID to edit profile information"}

    try:
        player = Player.objects.get(id=registration.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}
    if not may_see(request.user, player):
        return 400, {"message": "Only this player or their guardian can edit their profile"}

    player_data = PlayerFormSchema(**registration.model_dump()).model_dump()
    player_data["id"] = registration.player_id
    for key, value in player_data.items():
        setattr(player, key, value)

    try:
        player.full_clean()
    except ValidationError as e:
        return 400, {"message": str(e)}
    else:
        player.save()
        player.refresh_from_db()

    user_data = UserFormSchema(**registration.model_dump()).model_dump()
    for attr, value in user_data.items():
        setattr(player.user, attr, value)
    player.user.save()

    return 200, player


def do_register(
    user: User,
    registration: RegistrationSchema | RegistrationOthersSchema | RegistrationWardSchema,
    guardian: User | None = None,
    own_account: bool = True,
) -> tuple[int, Player | message_response]:
    """own_account is False when registering someone else: what their
    account already has is theirs, so the form only fills in blanks."""
    try:
        Player.objects.get(user=user)
        return 400, {"message": "Player already exists"}
    except Player.DoesNotExist:
        pass

    player_data = PlayerFormSchema(**registration.model_dump()).model_dump()
    player = Player(**player_data, user=user)
    try:
        player.full_clean()
    except ValidationError as e:
        return 400, {"message": str(e)}

    if player.is_minor and not guardian:
        return 400, {"message": "Minors need to have a guardian! Use the form for minors"}
    if not player.is_minor and guardian:
        return 400, {"message": "Only minors can have a guardian! Use the form for adults"}

    player.save()

    user_data = UserFormSchema(**registration.model_dump()).model_dump()
    for attr, value in user_data.items():
        if own_account or not getattr(user, attr):
            setattr(user, attr, value)
    user.save()

    if player.ultimate_central_id is None:
        try:
            person = UCPerson.objects.get(email=user.email.strip().lower())
        except UCPerson.DoesNotExist:
            pass
        else:
            player.ultimate_central_id = person.id
            with contextlib.suppress(IntegrityError):
                player.save(update_fields=["ultimate_central_id"])

    if guardian:
        g = cast(GuardianshipFormSchema, registration)
        Guardianship.objects.create(
            user=guardian,
            player=player,
            relation=g.relation,  # type: ignore[attr-defined]
        )

    return 200, player


@api.post("/registration/others", response={200: PlayerSchema, 400: Response})
def register_others(
    request: AuthenticatedHttpRequest, registration: RegistrationOthersSchema
) -> tuple[int, Player | message_response]:
    user = resolve_login_user(
        registration.email,  # type: ignore[attr-defined]
        phone=registration.phone,  # type: ignore[attr-defined]
        first_name=registration.first_name,  # type: ignore[attr-defined]
        last_name=registration.last_name,  # type: ignore[attr-defined]
    )
    return do_register(user, registration, own_account=False)


@api.post("/registration/ward", response={200: PlayerSchema, 400: Response})
def register_ward(
    request: AuthenticatedHttpRequest, registration: RegistrationWardSchema
) -> tuple[int, Player | message_response]:
    email = registration.email.strip().lower() if registration.email else None  # type: ignore[attr-defined]

    if request.user.email == email:
        return 400, {"message": "Use the players form instead of the guardians form"}

    if email is None:
        # A child without an address gets a name for one, and another child
        # can have the same name.
        name = slugify(f"{registration.first_name} {registration.last_name}")  # type: ignore[attr-defined]
        email, n = name, 1
        while User.objects.filter(username=email).exists():
            n += 1
            email = f"{name}-{n}"
    with transaction.atomic():
        user = resolve_login_user(
            email,
            phone=registration.phone,  # type: ignore[attr-defined]
            first_name=registration.first_name,  # type: ignore[attr-defined]
            last_name=registration.last_name,  # type: ignore[attr-defined]
        )
        # An address the guardian's own account absorbed in a merge is them.
        if user.pk == request.user.pk:
            return 400, {"message": "Use the players form instead of the guardians form"}
        if Player.objects.filter(user=user).exists():
            first = user.first_name or registration.first_name  # type: ignore[attr-defined]
            return 400, {
                "message": f"{first} already has a hub account. "
                "Ask them to add you as guardian from their profile."
            }
        status, result = do_register(user, registration, guardian=request.user, own_account=False)
        if not isinstance(result, Player):
            transaction.set_rollback(True)
            return status, result
    return status, result


@api.post("/registration/guardian", response={200: PlayerSchema, 400: Response})
def register_guardian(
    request: AuthenticatedHttpRequest, registration: RegistrationGuardianSchema
) -> tuple[int, Player | message_response]:
    if Player.objects.filter(user=request.user).exists():
        return 400, {
            "message": "You're already registered. "
            "To change your guardian, open your profile on the Dashboard."
        }
    email = registration.guardian_email.strip().lower()
    if request.user.email == email:
        return 400, {"message": "Use the guardians form instead of the players form"}

    existing = find_login_user(email)
    if (
        existing is not None
        and Player.objects.filter(user=existing, date_of_birth__gt=minor_cutoff()).exists()
    ):
        return 400, {
            "message": "A guardian must be 18 or older. Please use a parent or another adult."
        }

    with transaction.atomic():
        user = resolve_login_user(
            email,
            phone=registration.guardian_phone,
            first_name=registration.guardian_first_name,
            last_name=registration.guardian_last_name,
        )
        # An address the player's own account absorbed in a merge is them.
        if user.pk == request.user.pk:
            return 400, {"message": "Use the guardians form instead of the players form"}
        status, result = do_register(request.user, registration, guardian=user)
        if not isinstance(result, Player):
            transaction.set_rollback(True)
            return status, result
    try:
        send_link(result.guardianship)
    except Exception:
        logger.exception("Couldn't email the guardian of player %s", result.pk)
    return status, result


# Events ##########


@api.get("/events", auth=None, response={200: list[EventSchema]})
def list_events(request: AuthenticatedHttpRequest, include_all: bool = False) -> QuerySet[Event]:
    events = Event.objects.select_related("series", "payment_account").prefetch_related(
        "series__teams", "series__seriesregistration_set"
    )
    return events if include_all else events.filter(start_date__gte=now().date())


# Registrations ##########

REGISTRATIONS_STAFF_ONLY = "Only staff and the tournament's directors can see its registrations"


@api.get(
    "/registrations/{event_id}",
    response={200: list[UCRegistrationSchema], 400: Response, 403: Response, 404: Response},
)
def list_registrations(
    request: AuthenticatedHttpRequest, event_id: int
) -> tuple[int, QuerySet[UCRegistration] | dict[str, str]]:
    try:
        event = Event.objects.get(id=event_id)
    except Event.DoesNotExist:
        return 404, {"message": f"Event with {event_id} not found."}

    tournament = Tournament.objects.filter(event=event).first()
    allowed = request.user.is_staff or (
        tournament is not None and can_manage_tournament(request.user, tournament)
    )
    if not allowed:
        return 403, {"message": REGISTRATIONS_STAFF_ONLY}

    registrations = UCRegistration.objects.filter(event=event)

    return 200, registrations


# Subscriptions ##########


@api.post(
    "/check-subscriptions", response={200: list[dict[str, Any]], 400: Response, 401: Response}
)
def check_subscription_status(
    request: AuthenticatedHttpRequest,
    info_csv: UploadedFile = File(...),  # noqa: B008
) -> tuple[int, message_response] | tuple[int, list[dict[str, Any]]]:
    if not request.user.is_staff:
        return 401, {"message": "Only Admins can check subscription status"}

    if not info_csv.name or not info_csv.name.endswith(".csv"):
        return 400, {"message": "Please upload a CSV file!"}

    text = info_csv.read().decode("utf-8")
    data = get_subscription_status(io.StringIO(text))
    if data is None:
        return 400, {"message": "Could not file an Email header in the CSV!"}

    return 200, list(data.values())


# Vaccination ##########


@api.post("/vaccination", response={200: VaccinationSchema, 400: Response})
def vaccination(
    request: AuthenticatedHttpRequest,
    vaccination: VaccinatedFormSchema | NotVaccinatedFormSchema,
    certificate: UploadedFile | None = File(None),  # noqa: B008
) -> tuple[int, Vaccination | message_response]:
    if vaccination.is_vaccinated and not certificate:
        return 400, {"message": "Certificate needs to be uploaded!"}
    if certificate and (
        problem := upload_problem(certificate, (*IMAGE_TYPES, PDF_TYPE), "vaccination certificate")
    ):
        return 400, {"message": problem}

    try:
        player = Player.objects.get(id=vaccination.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}
    if not may_see(request.user, player):
        return 400, {"message": "Only this player or their guardian can add their vaccination"}

    try:
        vaccine = player.vaccination
        edit = True
    except Vaccination.DoesNotExist:
        edit = False

    vaccination_data = vaccination.model_dump()
    vaccination_data["certificate"] = certificate
    vaccination_data["player"] = player
    if not edit:
        vaccine = Vaccination(**vaccination_data)
    else:
        vaccine.certificate = certificate
        vaccine.is_vaccinated = vaccination_data.get("is_vaccinated", False)
        vaccine.name = vaccination_data.get("name")
        vaccine.explain_not_vaccinated = vaccination_data.get("explain_not_vaccinated", "")

    vaccine.full_clean()
    vaccine.save()
    return 200, vaccine


# College ID Card ##########


@api.post("/college-id", response={200: CollegeIdSchema, 400: Response})
def college_id(
    request: AuthenticatedHttpRequest,
    college_id: CollegeIdFormSchema,
    card_front: UploadedFile = File(...),  # noqa: B008
    card_back: UploadedFile = File(...),  # noqa: B008
) -> tuple[int, CollegeId | message_response]:
    if not card_front:
        return 400, {"message": "ID Card front side needs to be uploaded!"}
    if not card_back:
        return 400, {"message": "ID Card back side needs to be uploaded!"}
    for side, card in (("front", card_front), ("back", card_back)):
        if problem := upload_problem(card, IMAGE_TYPES, f"ID card {side}"):
            return 400, {"message": problem}

    try:
        player = Player.objects.get(id=college_id.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}
    # A replaced card's images are deleted, so not just anyone may replace it.
    if not may_see(request.user, player):
        return 400, {"message": "Only this player or their guardian can upload their college ID"}

    try:
        c_id = player.college_id
        edit = True
    except CollegeId.DoesNotExist:
        edit = False

    old_images: set[str] = set()
    college_id_data = college_id.model_dump()
    college_id_data["card_front"] = card_front
    college_id_data["card_back"] = card_back
    college_id_data["player"] = player

    # card_front_content = card_front.read()
    # img = Image.open(io.BytesIO(card_front_content))
    # img = img.resize((640, 480), Image.LANCZOS)

    # img_byte_arr = io.BytesIO()
    # img.save(img_byte_arr, format="PNG", optimize=True, quality=85)

    # payload = {"apikey": OCR_API_KEY, "filetype": "PNG"}
    # r = requests.post(
    #     "https://api.ocr.space/parse/image",
    #     files={"filename": img_byte_arr.getvalue()},
    #     data=payload,
    #     timeout=10,
    # )
    # resp = r.json()
    # if (
    #     not resp["IsErroredOnProcessing"]
    #     and len(resp["ParsedResults"]) > 0
    #     and resp["ParsedResults"][0]["ParsedText"]
    # ):
    #     collection = [player.user.get_full_name(), player.educational_institution]
    #     fuzz_result = process.extract(
    #         resp["ParsedResults"][0]["ParsedText"], collection, scorer=fuzz.token_set_ratio
    #     )
    #     college_id_data["ocr_name"] = fuzz_result[0][1]
    #     college_id_data["ocr_college"] = fuzz_result[1][1]

    if not edit:
        c_id = CollegeId(**college_id_data)
    else:
        old_images = {c_id.card_front.name, c_id.card_back.name} - {""}
        c_id.card_front = card_front
        c_id.card_back = card_back
        c_id.expiry = college_id_data["expiry"]
        c_id.ocr_name = college_id_data.get("ocr_name", None)
        c_id.ocr_college = college_id_data.get("ocr_college", None)
        c_id.images_removed_at = None  # a new card is active again

    try:
        c_id.full_clean()
    except ValidationError as e:
        return 400, {"message": " ".join(e.messages)}

    c_id.save()
    # Nothing else would delete the old card's scans.
    for name in old_images - {c_id.card_front.name, c_id.card_back.name}:
        try:
            default_storage.delete(name)
        except (OSError, cloudinary.exceptions.Error):
            logger.exception("Couldn't delete the old college ID image %s", name)
    return 200, c_id


# Commentary Info #########


@api.post("/commentary-info", response={200: CommentaryInfoSchema, 400: Response})
def upsert_commentary_info(
    request: AuthenticatedHttpRequest, commentary_info: CommentaryInfoFormSchema
) -> tuple[int, CommentaryInfo | message_response]:
    try:
        player = Player.objects.get(id=commentary_info.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}
    if not may_see(request.user, player):
        return 400, {"message": "Only this player or their guardian can edit their commentary info"}

    com_info, _created = CommentaryInfo.objects.update_or_create(
        player=player, defaults=commentary_info.model_dump()
    )
    return 200, com_info


# Waiver ##########


@api.post("/waiver", response={200: PlayerSchema, 400: Response})
def waiver(
    request: AuthenticatedHttpRequest, waiver: WaiverFormSchema
) -> tuple[int, Player] | tuple[int, message_response]:
    try:
        player = Player.objects.get(id=waiver.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}

    subscription = player.current_subscription
    if subscription is None:
        return 400, {"message": "Player does not have a subscription"}

    if player.is_minor:
        if request.user == player.user:
            return 400, {"message": "Waiver can only signed by a guardian"}

        try:
            guardianship = player.guardianship
        except Guardianship.DoesNotExist:
            return 400, {"message": "Guardian does not exist for player"}

        if guardianship.user.id != request.user.id:
            # Not their username: that's the guardian's email address.
            return 400, {"message": "Only this player's guardian can sign their waiver"}
    elif request.user != player.user:
        return 400, {
            "message": f"Only {unlogged(player.user.get_full_name())} can sign their waiver"
        }

    subscription.waiver_signed_by = request.user
    subscription.waiver_signed_at = now()
    subscription.waiver_valid = True
    subscription.save(update_fields=["waiver_signed_by", "waiver_signed_at", "waiver_valid"])

    return 200, player


@api.post("/code-of-conduct", response={200: PlayerSchema, 400: Response})
def code_of_conduct(
    request: AuthenticatedHttpRequest, form: CodeOfConductFormSchema
) -> tuple[int, Player] | tuple[int, message_response]:
    """Agree to the code of conduct for the current season, as the waiver is
    signed: an adult for themselves, a minor's guardian on their behalf."""
    try:
        player = Player.objects.get(id=form.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}

    subscription = player.current_subscription
    if subscription is None:
        return 400, {"message": "Get this season's subscription first"}

    if player.is_minor:
        if request.user == player.user:
            return 400, {"message": "Only your guardian can agree for you"}
        try:
            guardianship = player.guardianship
        except Guardianship.DoesNotExist:
            return 400, {"message": "Guardian does not exist for player"}
        if guardianship.user.id != request.user.id:
            # Not their username: that's the guardian's email address.
            return 400, {"message": "Only this player's guardian can agree for them"}
    elif request.user != player.user:
        return 400, {
            "message": f"Only {unlogged(player.user.get_full_name())} can agree to their code of conduct"
        }

    if not subscription.coc_agreed:  # the first agreement is the record
        subscription.coc_agreed = True
        subscription.coc_agreed_by = request.user
        subscription.coc_agreed_at = now()
        subscription.save(update_fields=["coc_agreed", "coc_agreed_by", "coc_agreed_at"])
    return 200, player


@api.post("/profile-pic", response={200: PlayerSchema, 400: Response, 401: Response})
def upload_profile_pic(
    request: AuthenticatedHttpRequest,
    profile_pic: UploadedFile = File(...),  # noqa: B008
) -> tuple[int, Player] | tuple[int, message_response]:
    """Upload profile picture to Cloudinary and update player profile"""

    # Validate file type
    allowed_types = [
        "image/jpeg",
        "image/png",
        "image/gif",
        "image/webp",
        "image/bmp",
        "image/tiff",
    ]

    if profile_pic.content_type not in allowed_types:
        return 400, {"message": "Only image files are allowed for profile pictures."}

    # Validate file size (max 10MB)
    max_size = 10 * 1024 * 1024  # 10MB
    if profile_pic.size is not None and profile_pic.size > max_size:
        return 400, {"message": "Profile picture size must not exceed 10MB."}

    try:
        player = request.user.player_profile
    except Player.DoesNotExist:
        return 400, {"message": "Player profile does not exist"}

    # Upload to Cloudinary
    try:
        result = cloudinary.uploader.upload(
            profile_pic.file,
            resource_type="image",
            folder="profile_pictures/",
            use_filename=True,
            unique_filename=True,
            transformation=[
                {"width": 400, "height": 400, "crop": "fill", "gravity": "face"},
                {"quality": "auto", "fetch_format": "auto"},
            ],
        )
        profile_pic_url = result.get("secure_url")

        if not profile_pic_url:
            return 400, {"message": "Failed to upload profile picture"}

        # Update player profile
        player.profile_pic_url = profile_pic_url
        player.save(update_fields=["profile_pic_url"])

        return 200, player

    except Exception as e:
        return 400, {"message": f"Failed to upload profile picture: {e}"}


# UPAI ID ##########


@api.post(
    "/upai/me",
    response={200: PlayerSchema, 403: PlayerTinySchema | Response, 400: Response, 404: Response},
)
def upai_person(
    request: AuthenticatedHttpRequest, credentials: TopScoreCredentials
) -> tuple[int, Player] | tuple[int, message_response]:
    try:
        player = Player.objects.get(id=credentials.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}
    if not may_see(request.user, player):
        return 403, {"message": "You can only link Ultimate Central for yourself or your ward"}
    client = TopScoreClient(credentials.username, credentials.password)
    person = client.get_person()
    if person is None or person["person_id"] is None:
        return 404, {"message": "Failed to fetch person information from Ultimate Central"}
    person_id = person["person_id"]
    if person_id:
        player.ultimate_central_id = person_id
        try:
            player.full_clean()
        except ValidationError as e:
            other_player = Player.objects.filter(ultimate_central_id=person_id).first()
            if other_player is None:
                return 400, {"message": e.messages[0]}
            else:
                return 403, other_player
        else:
            player.save()
            # Populate teams for the player from UC Registration data
            team_ids = UCRegistration.objects.filter(person_id=person_id).values_list(
                "team_id", flat=True
            )
            for team_id in set(team_ids):
                player.teams.add(team_id)

    return 200, player


# Tournaments ##########


@api.get("/tournaments", auth=None, response={200: list[TournamentMinSchema]})
def get_all_tournaments(request: AuthenticatedHttpRequest) -> tuple[int, QuerySet[Tournament]]:
    """Get tournaments, most recently started tournament first"""
    return 200, (
        Tournament.objects.select_related("event__series", "event__payment_account")
        .prefetch_related("teams", "partial_teams")
        .order_by("-event__start_date")
    )


@api.get("/tournaments/public", auth=None, response={200: TournamentCardsSchema})
def get_tournament_cards(
    request: HttpRequest,
    year: int | None = Query(None, ge=1, le=9999),
    recent: bool = False,
) -> tuple[int, dict[str, Any]]:
    """Cards for the public pages: a year's, or the home page's recent few.

    No year means this year and anything not yet ended, so a January
    tournament is still listed in December. The home page lists drafts too.
    """
    tournaments = (
        Tournament.objects.select_related("event__series")
        .annotate(team_count=Count("teams", distinct=True))
        .order_by("-event__start_date")
    )
    published = tournaments.exclude(status=Tournament.Status.DRAFT)
    years = (
        published.annotate(year=ExtractYear("event__start_date"))
        .values_list("year", flat=True)
        .distinct()
        .order_by("-year")
    )
    day = today()
    if recent:
        # The window the home page applies itself: within 3 months, else the 2 latest.
        latest = tournaments.filter(event__end_date__lt=day).order_by("-event__end_date")
        chosen = tournaments.filter(
            Q(event__end_date__gte=day - datetime.timedelta(days=92))
            | Q(id__in=latest.values("id")[:2])
        )
    elif year is not None:
        chosen = published.filter(event__start_date__year=year)
    else:
        chosen = published.filter(Q(event__start_date__year=day.year) | Q(event__end_date__gte=day))
    return 200, {"years": list(years), "tournaments": list(chosen)}


@api.get("/tournament", auth=None, response={200: TournamentSchema, 400: Response})
def get_tournament(
    request: AuthenticatedHttpRequest, id: int | None = None, slug: str | None = None
) -> tuple[int, Tournament | message_response]:
    if id is None and slug is None:
        return 400, {"message": "Need either tournament id or slug"}
    tournaments = Tournament.objects.select_related(
        "event__series", "event__payment_account"
    ).prefetch_related(Prefetch("partners", TournamentPartner.objects.select_related("partner")))
    try:
        tournament = tournaments.get(id=id) if id is not None else tournaments.get(event__slug=slug)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    return 200, tournament


@api.get(
    "/tournament/{event_slug}/commentary.csv",
    response={200: None, 403: message_response, 404: message_response},
)
def commentary_sheet(
    request: AuthenticatedHttpRequest, event_slug: str
) -> HttpResponse | tuple[int, message_response]:
    """What commentators need to talk about each playing player, for directors and staff."""
    try:
        tournament = Tournament.objects.get(event__slug=event_slug)
    except Tournament.DoesNotExist:
        return 404, {"message": "Tournament does not exist"}
    if not can_manage_tournament(request.user, tournament):
        return 403, {"message": "Only this tournament's directors and staff can download this."}

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{event_slug}-commentary.csv"'
    response.write("\ufeff")  # So Excel on Windows reads the names as UTF-8.
    writer = csv.writer(response)
    writer.writerow(COMMENTARY_HEADER)
    # UC-registration tournaments keep their rosters elsewhere: header only.
    if tournament.use_uc_registrations:
        return response
    registrations = (
        Registration.objects.filter(event=tournament.event, is_playing=True)
        .select_related("team", "player__user", "player__commentary_info")
        .order_by("team__name", "player__user__first_name", "player__user__last_name")
    )
    for registration in registrations:
        info = getattr(registration.player, "commentary_info", None)
        writer.writerow(
            [
                csv_safe(registration.team.name),
                csv_safe(registration.player.user.get_full_name()),
                info.jersey_number if info else "",
                MATCH_UPS.get(registration.player.match_up, ""),
                *(
                    [
                        csv_safe(text)
                        for text in (
                            info.ultimate_origin,
                            info.ultimate_attraction,
                            info.ultimate_fav_role,
                            info.ultimate_fav_exp,
                            info.interests,
                            info.fun_fact,
                        )
                    ]
                    if info
                    else [""] * 6
                ),
            ]
        )
    return response


# Tournaments - Roster ##########


@api.get(
    "/tournament/{tournament_slug}/team/{team_slug}/players/search",
    response={200: list[PlayerTinySchema], 400: Response},
)
@paginate(PageNumberPagination, page_size=5)
def event_roster_player_search(
    request: AuthenticatedHttpRequest, tournament_slug: str, team_slug: str, text: str = ""
) -> list[Player] | QuerySet[Player]:
    try:
        event = Event.objects.get(slug=tournament_slug)
    except Event.DoesNotExist:
        return []

    try:
        team = Team.objects.get(slug=team_slug)
    except Team.DoesNotExist:
        return []

    text = text.strip().lower()
    if _too_short(request.user, text):
        return []

    if not event.series:
        found = (
            Player.objects.annotate(
                full_name=Concat("user__first_name", Value(" "), "user__last_name")
            )
            .filter(_name_or_email(request.user, text, "user__username"))
            .order_by("full_name", "id")
        )
        return found if request.user.is_staff else found[:USER_SEARCH_LIMIT]

    # Players have to be in the series roster first, to be added to the event roster
    # Subscription active status already checked before adding to the season roster
    series_roster_player_ids = SeriesRegistration.objects.filter(
        series=event.series, team=team
    ).values_list("player__id", flat=True)

    found = (
        Player.objects.filter(id__in=series_roster_player_ids)
        .annotate(full_name=Concat("user__first_name", Value(" "), "user__last_name"))
        .filter(_name_or_email(request.user, text, "user__username"))
        .order_by("full_name", "id")
    )
    return found if request.user.is_staff else found[:USER_SEARCH_LIMIT]


def playing_roster_error(event: Event, playing: bool = True) -> message_response | None:
    # Rostering here would skip paying the place's fee.
    if event.roster_fee(playing):
        return {
            "message": "This tournament has a player fee — add players from the team's registration page."
        }

    if not is_today_in_between_dates(
        event.player_registration_start_date, event.last_rostering_day()
    ):
        return {"message": "Rostering has closed, you can't roster players now !"}

    return None


@api.post(
    "/tournament/{event_id}/team/{team_id}/roster",
    response={200: TournamentPlayerRegistrationSchema, 400: Response, 401: Response},
)
def add_player_to_roster(
    request: AuthenticatedHttpRequest,
    event_id: int,
    team_id: int,
    registration_details: AddToRosterSchema,
) -> tuple[int, Registration] | tuple[int, message_response]:
    try:
        team = Team.objects.get(id=team_id)
        event = Event.objects.get(id=event_id)
        tournament = Tournament.objects.get(event=event)
    except (Event.DoesNotExist, Team.DoesNotExist, Tournament.DoesNotExist):
        return 400, {"message": "Team/Event/Tournament does not exist"}

    if team not in tournament.teams.all():
        return 400, {"message": f"{team.name} is not registered for ${event.title} !"}

    if request.user not in team.admins.all():
        return 401, {"message": "Only team admins can roster players to the team"}

    try:
        player = Player.objects.get(id=registration_details.player_id)
    except Player.DoesNotExist:
        return 400, {"message": "Player does not exist"}

    playing = registration_details.is_playing is not False
    if event.series:
        playing = is_playing_role(series_role(event, team, player) or Role.DEFAULT)
    if error := playing_roster_error(event, playing):
        return 400, error

    if (
        registration_details.role is not None
        and registration_details.role not in Registration.Role._value2member_map_
    ):
        return 400, {"message": "Invalid role"}

    registration, error = roster_player(
        event,
        team,
        player,
        role=registration_details.role,
        is_playing=registration_details.is_playing,
    )
    if error is not None or registration is None:
        return 400, error or {"message": "Couldn't register player"}
    return 200, registration


@api.delete(
    "/tournament/{event_id}/team/{team_id}/roster/{registration_id}",
    response={200: Response, 400: Response, 401: Response},
)
def remove_from_roster(
    request: AuthenticatedHttpRequest,
    event_id: int,
    team_id: int,
    registration_id: int,
) -> tuple[int, message_response]:
    try:
        event = Event.objects.get(id=event_id)
        team = Team.objects.get(id=team_id)
        tournament = Tournament.objects.get(event=event)
    except (Event.DoesNotExist, Team.DoesNotExist, Tournament.DoesNotExist):
        return 400, {"message": "Team/Event/Tournament does not exist"}

    rostering_open = is_today_in_between_dates(
        tournament.event.player_registration_start_date, tournament.event.last_rostering_day()
    )
    if not rostering_open:
        return 400, {"message": "Rostering has closed, you can't remove players now !"}

    if request.user not in team.admins.all():
        return 401, {"message": "Only team admins can remove players from the roster"}

    try:
        registration = Registration.objects.get(id=registration_id, event=event, team=team)
    except Registration.DoesNotExist:
        return 400, {"message": "Registration does not exist"}

    reason = entry_reasons(build_context(event, team, request.user)).get(registration.player_id)
    if reason is not None and removal_refused(
        event, reason, rostering_open=rostering_open, playing=registration.is_playing
    ):
        return 400, {"message": PAID_REMOVAL_REFUSED}
    registration.delete()
    return 200, {"message": "Player registration removed successfully"}


@api.put(
    "/tournament/{event_id}/team/{team_id}/roster/{registration_id}",
    response={200: TournamentPlayerRegistrationSchema, 400: Response, 401: Response},
)
def update_registration(
    request: AuthenticatedHttpRequest,
    event_id: int,
    team_id: int,
    registration_id: int,
    registration_details: TournamentPlayerRegistrationUpdateSchema,
) -> tuple[int, Registration] | tuple[int, message_response]:
    try:
        event = Event.objects.get(id=event_id)
        team = Team.objects.get(id=team_id)
        Tournament.objects.get(event=event)
    except (Event.DoesNotExist, Team.DoesNotExist, Tournament.DoesNotExist):
        return 400, {"message": "Team/Event/Tournament does not exist"}

    if request.user not in team.admins.all():
        return 401, {"message": "Only team admins can remove players from the roster"}

    try:
        registration = Registration.objects.get(id=registration_id, event=event, team=team)
    except Registration.DoesNotExist:
        return 400, {"message": "Registration does not exist"}

    if registration_details.role:
        if registration_details.role not in Registration.Role._value2member_map_:
            return 400, {"message": "Invalid role"}
        registration.role = registration_details.role

    was_playing = registration.is_playing
    if event.series:
        # Same rule as adding: the series role decides, not the caller.
        registration.is_playing = is_playing_role(
            series_role(event, team, registration.player) or Role.DEFAULT
        )
    elif registration_details.is_playing is not None:
        registration.is_playing = registration_details.is_playing

    # Taking a playing spot here has to pass the same caps as being added to
    # one; otherwise staff could be rostered onto a full event and promoted.
    if registration.is_playing and not was_playing:
        if closed := playing_roster_error(event):
            return 400, closed
        can_register, error = can_register_player_to_series_event(
            event=event, team=team, player=registration.player
        )
        if not can_register and error:
            return 400, error

    subscription_error = eligibility.check(
        registration.player, event, is_playing=registration.is_playing
    )
    if subscription_error is not None:
        return 400, subscription_error

    registration.save()
    return 200, registration


@api.get(
    "/v1/tournament/{tournament_slug}/team/{team_slug}/roster",
    auth=None,
    response={200: list[PublicUCRegistrationSchema], 400: Response},
)
def get_tournament_team_roster(
    request: AuthenticatedHttpRequest, tournament_slug: str, team_slug: str
) -> tuple[int, QuerySet[UCRegistration] | message_response]:
    try:
        event = Event.objects.get(slug=tournament_slug)
        team = Team.objects.get(slug=team_slug)

    except (Event.DoesNotExist, Team.DoesNotExist):
        return 400, {"message": "Tournament/Team does not exist"}

    player_gender = Player.objects.filter(ultimate_central_id=OuterRef("person_id"))
    uc_registrations = (
        UCRegistration.objects.filter(team=team, event=event)
        .select_related("team", "person")
        .annotate(player_gender=Subquery(player_gender.values("gender")[:1]))
        .order_by("person__first_name")
    )

    return 200, uc_registrations


@api.get(
    "/v2/tournament/{tournament_slug}/team/{team_slug}/roster",
    auth=None,
    response={200: list[PublicRosterEntrySchema], 400: Response},
)
def get_tournament_team_roster_new(
    request: AuthenticatedHttpRequest, tournament_slug: str, team_slug: str
) -> tuple[int, QuerySet[Registration]] | tuple[int, message_response]:
    try:
        event = Event.objects.get(slug=tournament_slug)
        team = Team.objects.get(slug=team_slug)
    except (Event.DoesNotExist, Team.DoesNotExist):
        return 400, {"message": "Tournament/Team does not exist"}

    registrations = (
        Registration.objects.filter(event=event, team=team)
        .select_related("team", "player__user", "player__commentary_info")
        .order_by("player__user__first_name")
    )

    return 200, registrations


@api.get(
    "/v2/tournament/{tournament_slug}/team/{team_slug}/roster-points",
    auth=None,
    response={200: RosterPointsSchema, 400: Response},
)
def get_tournament_team_roster_points(
    request: AuthenticatedHttpRequest, tournament_slug: str, team_slug: str
) -> tuple[int, dict[str, float]] | tuple[int, message_response]:
    try:
        event = Event.objects.get(slug=tournament_slug)
        team = Team.objects.get(slug=team_slug)
    except (Event.DoesNotExist, Team.DoesNotExist):
        return 400, {"message": "Tournament/Team does not exist"}

    # Each roster player's average from earlier events, then the average of those above 0.
    averages = list(
        Registration.objects.filter(
            player__in=Registration.objects.filter(event=event, team=team).values("player"),
            event__end_date__lt=event.start_date,
            points__isnull=False,
        )
        .values("player")
        .annotate(average=Avg("points"))
        .filter(average__gt=0)
        .values_list("average", flat=True)
    )
    avg_points = round(sum(averages) / len(averages), 1) if averages else 0.0

    return 200, {"points": avg_points}


######## Fields


@api.get(
    "/tournament/{tournament_id}/fields",
    auth=None,
    response={200: list[TournamentFieldSchema], 400: Response},
)
def get_fields_by_tournament_id(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, QuerySet[TournamentField] | message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    return 200, TournamentField.objects.filter(tournament=tournament).order_by("name")


@api.get(
    "/tournament/slug/{slug}/fields",
    auth=None,
    response={200: list[TournamentFieldSchema], 400: Response},
)
def get_fields_by_tournament_slug(
    request: AuthenticatedHttpRequest, slug: str
) -> tuple[int, QuerySet[TournamentField] | message_response]:
    try:
        event = Event.objects.get(slug=slug)
        tournament = Tournament.objects.get(event=event)
    except Event.DoesNotExist:
        return 400, {"message": "Event does not exist"}
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    return 200, TournamentField.objects.filter(tournament=tournament).order_by("name")


@api.post(
    "/tournament/{tournament_id}/field",
    response={200: TournamentFieldSchema, 400: Response, 401: Response},
)
def create_field(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    field_details: TournamentFieldCreateSchema,
) -> tuple[int, TournamentField | message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    field = TournamentField(
        name=field_details.name.strip(),
        address=field_details.address,
        is_broadcasted=field_details.is_broadcasted,
        tournament=tournament,
    )

    try:
        field.full_clean()

    except ValidationError as e:
        return 400, {"message": str(e)}

    field.save()

    return 200, field


@api.put(
    "/tournament/field/{field_id}",
    response={200: TournamentFieldSchema, 400: Response, 401: Response, 409: Response},
)
def update_field(
    request: AuthenticatedHttpRequest, field_id: int, field_details: TournamentFieldUpdateSchema
) -> tuple[int, TournamentField | message_response]:
    try:
        tournament = Tournament.objects.get(id=field_details.tournament_id)
        field = TournamentField.objects.get(id=field_id, tournament=tournament)

    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    except TournamentField.DoesNotExist:
        return 400, {"message": "Field does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    if field_details.name:
        field.name = field_details.name

    if field_details.is_broadcasted is not None:
        field.is_broadcasted = field_details.is_broadcasted

    if field_details.address:
        field.address = field_details.address

    try:
        field.full_clean()
    except ValidationError as e:
        return 400, {"message": str(e)}

    field.save()

    return 200, field


@api.delete(
    "/tournament/field/{field_id}",
    response={200: Response, 400: Response, 401: Response},
)
def delete_field(request: AuthenticatedHttpRequest, field_id: int) -> tuple[int, message_response]:
    try:
        field = TournamentField.objects.select_related("tournament").get(id=field_id)
    except TournamentField.DoesNotExist:
        return 400, {"message": "Field does not exist"}

    denied = _deny_unless_manager(request.user, field.tournament)
    if denied:
        return denied

    match_count = Match.objects.filter(field=field).count()
    if match_count:
        return 400, {
            "message": (
                f"Field '{field.name}' still has {match_count} match(es) assigned. "
                "Move those matches to another field first, then delete."
            )
        }

    field.delete()
    return 200, {"message": "Success"}


@api.get(
    "/tournament/slug/{slug}/matches",
    auth=None,
    response={200: list[PublicMatchSchema], 400: Response},
)
def get_tournament_matches_by_slug(
    request: AuthenticatedHttpRequest, slug: str
) -> tuple[int, QuerySet[Match] | message_response]:
    try:
        event = Event.objects.get(slug=slug)
        tournament = Tournament.objects.get(event=event)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}
    except Event.DoesNotExist:
        return 400, {"message": "Event does not exist"}

    return 200, public_matches(Match.objects.filter(tournament=tournament)).order_by("time")


@api.get(
    "/tournament/{tournament_slug}/team/{team_slug}/matches",
    auth=None,
    response={200: list[PublicMatchSchema], 400: Response},
)
def get_tournament_team_matches(
    request: AuthenticatedHttpRequest, tournament_slug: str, team_slug: str
) -> tuple[int, QuerySet[Match] | message_response]:
    try:
        event = Event.objects.get(slug=tournament_slug)
        tournament = Tournament.objects.get(event=event)
        team = Team.objects.get(slug=team_slug)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}
    except Event.DoesNotExist:
        return 400, {"message": "Event does not exist"}
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    tournament_team_matches = public_matches(
        Match.objects.filter(Q(team_1=team) | Q(team_2=team), tournament=tournament)
    ).order_by("time")

    return 200, tournament_team_matches


@api.post("/tournaments", response={200: TournamentSchema, 400: Response, 401: Response})
def create_tournament(
    request: AuthenticatedHttpRequest,
    tournament_details: TournamentCreateSchema,
    logo_light: UploadedFile | None = File(None),  # noqa: B008
    logo_dark: UploadedFile | None = File(None),  # noqa: B008
) -> tuple[int, Tournament] | tuple[int, message_response]:
    if not request.user.is_staff:
        return 401, {"message": "Only Admins can create tournament"}

    # A cleared late or partial date means none: it falls back to the end date.
    for name in (
        "team_partial_registration_end_date",
        "team_late_penalty_end_date",
        "player_late_penalty_end_date",
    ):
        setattr(tournament_details, name, getattr(tournament_details, name) or None)

    days = [
        getattr(tournament_details, name)
        for name in Event.DATE_FIELDS
        if getattr(tournament_details, name, None)
    ]
    try:
        for day in days:
            datetime.date.fromisoformat(day)
    except ValueError:
        return 400, {"message": "Dates must be YYYY-MM-DD"}

    if if_dates_are_not_in_order(tournament_details.start_date, tournament_details.end_date):
        return 400, {"message": "Start date can't be after end date"}

    if if_dates_are_not_in_order(
        tournament_details.team_registration_start_date,
        tournament_details.team_registration_end_date,
    ):
        return 400, {
            "message": "Team Registration Start date can't be after Team Registration end date"
        }

    if if_dates_are_not_in_order(
        tournament_details.team_registration_end_date, tournament_details.start_date
    ):
        return 400, {"message": "Registration End date can't be after Tournament Start date"}

    if if_dates_are_not_in_order(
        tournament_details.player_registration_start_date,
        tournament_details.player_registration_end_date,
    ):
        return 400, {
            "message": "Player Registration Start date can't be after Player Registration End date"
        }

    if if_dates_are_not_in_order(
        tournament_details.team_registration_start_date,
        tournament_details.player_registration_start_date,
    ):
        return 400, {"message": "Player registration can't start before Team registration starts"}

    if if_dates_are_not_in_order(
        tournament_details.team_registration_end_date,
        tournament_details.player_registration_end_date,
    ):
        return 400, {"message": "Player registration can't end before Team registration ends"}

    if tournament_details.team_partial_registration_end_date and if_dates_are_not_in_order(
        tournament_details.team_registration_start_date,
        tournament_details.team_partial_registration_end_date,
    ):
        return 400, {
            "message": "Team partial registration end date can't be before team registration start date"
        }

    if tournament_details.team_partial_registration_end_date and if_dates_are_not_in_order(
        tournament_details.team_partial_registration_end_date,
        tournament_details.team_registration_end_date,
    ):
        return 400, {
            "message": "Team partial registration end date can't be after team registration end date"
        }

    if tournament_details.team_late_penalty_end_date and if_dates_are_not_in_order(
        tournament_details.team_registration_end_date,
        tournament_details.team_late_penalty_end_date,
    ):
        return 400, {
            "message": "Team late penalty end date can't be before team registration end date"
        }

    if tournament_details.player_late_penalty_end_date and if_dates_are_not_in_order(
        tournament_details.player_registration_end_date,
        tournament_details.player_late_penalty_end_date,
    ):
        return 400, {
            "message": "Player late penalty end date can't be before player registration end date"
        }

    event = Event(
        title=tournament_details.title,
        start_date=tournament_details.start_date,
        end_date=tournament_details.end_date,
        team_registration_start_date=tournament_details.team_registration_start_date,
        team_registration_end_date=tournament_details.team_registration_end_date,
        player_registration_start_date=tournament_details.player_registration_start_date,
        player_registration_end_date=tournament_details.player_registration_end_date,
        team_partial_registration_end_date=tournament_details.team_partial_registration_end_date,
        team_late_penalty_end_date=tournament_details.team_late_penalty_end_date,
        player_late_penalty_end_date=tournament_details.player_late_penalty_end_date,
        location=tournament_details.location,
        type=tournament_details.type,
        team_fee=tournament_details.team_fee,
        player_fee=tournament_details.player_fee,
        non_player_fee=tournament_details.non_player_fee,
        partial_team_fee=tournament_details.partial_team_fee,
        team_late_penalty=tournament_details.team_late_penalty,
        player_late_penalty=tournament_details.player_late_penalty,
        is_iu_sanctioned=tournament_details.is_iu_sanctioned,
        age=tournament_details.age,
        surface=tournament_details.surface,
        level=tournament_details.level,
        stage=tournament_details.stage,
        format=tournament_details.format,
        skill_division=tournament_details.skill_division,
        is_adaptive=tournament_details.is_adaptive,
        is_subscription_needed=tournament_details.is_subscription_needed,
    )
    try:
        event.clean()
    except ValidationError as error:
        return 400, {"message": " ".join(error.messages)}
    event.save()

    tournament = Tournament(event=event)

    if logo_light:
        tournament.logo_light = logo_light
    if logo_dark:
        tournament.logo_dark = logo_dark

    tournament.rules = get_default_rules()

    if datetime.date.fromisoformat(tournament_details.team_registration_start_date) <= today():
        tournament.status = Tournament.Status.SCHEDULING

    tournament.save()

    return 200, tournament


@api.post("/tournaments/event", response={200: TournamentSchema, 400: Response, 401: Response})
def create_tournament_from_event(
    request: AuthenticatedHttpRequest,
    tournament_details: TournamentCreateFromEventSchema,
    logo_light: UploadedFile | None = File(None),  # noqa: B008
    logo_dark: UploadedFile | None = File(None),  # noqa: B008
) -> tuple[int, Tournament] | tuple[int, message_response]:
    if not request.user.is_staff:
        return 401, {"message": "Only Admins can create tournament"}

    try:
        event = Event.objects.get(id=tournament_details.event_id)
    except Event.DoesNotExist:
        return 400, {"message": "Event does not exist"}

    tournament, created = Tournament.objects.get_or_create(event=event)

    if not created:
        return 400, {"message": "Tournament already exists"}

    team_list = UCRegistration.objects.filter(event=event).values_list("team", flat=True).distinct()
    for team_id in team_list:
        tournament.teams.add(team_id)

    if logo_light:
        tournament.logo_light = logo_light
    if logo_dark:
        tournament.logo_dark = logo_dark

    tournament.rules = get_default_rules()
    tournament.use_uc_registrations = True

    tournament.save()

    return 200, tournament


@api.put(
    "/tournament/{tournament_id}/register-team",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def add_team_registration(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    team_details: AddOrRemoveTeamRegistrationSchema,
) -> tuple[int, Tournament] | tuple[int, message_response]:
    try:
        team = Team.objects.get(id=team_details.team_id)
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    if request.user not in team.admins.all():
        return 401, {"message": "Only team admins can register a team to a tournament !"}

    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    if not is_today_in_between_dates(
        tournament.event.team_registration_start_date,
        tournament.event.last_team_registration_day(),
    ):
        return 400, {"message": "Team registration has closed, you can't register a team now !"}

    if tournament.event.series and team not in tournament.event.series.teams.all():
        return 400, {
            "message": "Team is not part of the series",
            "description": f"Your team has to be registered for the {tournament.event.series.name} series, to participate in this tournament.",
            "action_name": "Register",
            "action_href": f"/series/{tournament.event.series.slug}/",
        }

    if tournament.event.team_fee > 0:
        return 400, {"message": "Team registration can be done only after payment of team fee !"}

    if (
        tournament.event.max_num_teams
        and len(tournament.teams.all()) >= tournament.event.max_num_teams
    ):
        return 400, {"message": "Tournament already has maximum registered teams!"}

    tournament.teams.add(team)

    return 200, tournament


@api.put(
    "/tournament/{tournament_id}/deregister-team",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def remove_team_registration(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    team_details: AddOrRemoveTeamRegistrationSchema,
) -> tuple[int, Tournament] | tuple[int, message_response]:
    try:
        team = Team.objects.get(id=team_details.team_id)
    except Team.DoesNotExist:
        return 400, {"message": "Team does not exist"}

    if request.user not in team.admins.all():
        return 401, {"message": "Only team admins can de-register a team from a tournament !"}

    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    if not is_today_in_between_dates(
        tournament.event.team_registration_start_date,
        tournament.event.last_team_registration_day(),
    ):
        return 400, {"message": "Team registration has closed, you can't de-register a team now !"}

    tournament.teams.remove(team)

    return 200, tournament


@api.put(
    "/tournament/update/{tournament_id}",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def update_standings(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    tournament_details: TournamentUpdateSeedingSchema,
) -> tuple[int, Tournament] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    ok, error = update_tournament_seeding(tournament, tournament_details.seeding)
    if not ok:
        return 400, error or {"message": "Cannot update seeding"}

    return 200, tournament


@api.put(
    "/tournament/{tournament_id}/seeded",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def update_tournament_seeded(
    request: AuthenticatedHttpRequest, tournament_id: int, details: TournamentSeededSchema
) -> tuple[int, Tournament] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    ok, error = set_tournament_seeded(tournament, details.seeded)
    if not ok:
        return 400, error or {"message": "Cannot change seeding"}

    return 200, tournament


@api.post(
    "/tournament/{tournament_id}/draw",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def draw_tournament(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, Tournament] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    if tournament.seeded:
        return 400, {"message": "This tournament is seeded. Switch it to unseeded to draw."}

    ok, error = draw_tournament_seeding(tournament)
    if not ok:
        return 400, error or {"message": "Cannot draw seeding"}

    return 200, tournament


@api.delete(
    "/tournament/delete/{tournament_id}", response={200: Response, 400: Response, 401: Response}
)
def delete_tournament(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, message_response]:
    if not request.user.is_staff:
        return 401, {"message": "Only Admins can delete tournament"}

    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    tournament.delete()

    return 200, {"message": "Tournament successfully deleted"}


@api.get(
    "/tournament/{tournament_id}/directors",
    response={200: list[UserSearchSchema], 400: Response, 401: Response},
)
def list_tournament_directors(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, QuerySet[User] | message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    return 200, tournament.directors.all().order_by("first_name", "last_name", "username")


@api.post(
    "/tournament/{tournament_id}/directors",
    response={200: list[UserSearchSchema], 400: Response, 401: Response},
)
def add_tournament_director(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    body: TournamentDirectorAddSchema,
) -> tuple[int, QuerySet[User] | message_response]:
    if not request.user.is_staff:
        return 401, {"message": "Only staff can appoint tournament directors"}

    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    try:
        director = User.objects.get(id=body.user_id)
    except User.DoesNotExist:
        return 400, {"message": "User does not exist"}

    tournament.directors.add(director)
    return 200, tournament.directors.all().order_by("first_name", "last_name", "username")


@api.delete(
    "/tournament/{tournament_id}/directors/{user_id}",
    response={200: list[UserSearchSchema], 400: Response, 401: Response},
)
def remove_tournament_director(
    request: AuthenticatedHttpRequest, tournament_id: int, user_id: int
) -> tuple[int, QuerySet[User] | message_response]:
    if not request.user.is_staff:
        return 401, {"message": "Only staff can remove tournament directors"}

    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    try:
        director = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return 400, {"message": "User does not exist"}

    tournament.directors.remove(director)
    return 200, tournament.directors.all().order_by("first_name", "last_name", "username")


@api.post(
    "/tournament/pool/{tournament_id}", response={200: PoolSchema, 400: Response, 401: Response}
)
def create_pool(
    request: AuthenticatedHttpRequest, tournament_id: int, pool_details: PoolCreateSchema
) -> tuple[int, Pool] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    try:
        pool = build_pool(
            tournament,
            name=pool_details.name,
            sequence_number=pool_details.sequence_number,
            seeding=pool_details.seeding,
        )
    except ValueError as exc:
        return 400, {"message": str(exc)}

    return 200, pool


@api.get("/tournament/pools", auth=None, response={200: list[PoolSchema], 400: Response})
def get_pools(
    request: AuthenticatedHttpRequest, id: int = 0, slug: str = ""
) -> tuple[int, QuerySet[Pool]] | tuple[int, message_response]:
    if id == 0 and slug == "":
        return 400, {"message": "Need either tournament id or slug"}
    try:
        if id != 0:
            tournament = Tournament.objects.get(id=id)
        else:
            tournament = Tournament.objects.get(event__slug=slug)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    return 200, Pool.objects.filter(tournament=tournament).order_by("name")


@api.post(
    "/tournament/swiss-round/{tournament_id}",
    response={200: SwissRoundSchema, 400: Response, 401: Response},
)
def create_swiss_round(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    swiss_details: SwissRoundCreateSchema,
) -> tuple[int, SwissRound] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    try:
        swiss_round = build_swiss_round(
            tournament,
            name=swiss_details.name,
            sequence_number=swiss_details.sequence_number,
            seeding=swiss_details.seeding,
            num_rounds=swiss_details.num_rounds,
        )
    except ValueError as exc:
        return 400, {"message": str(exc)}

    return 200, swiss_round


@api.get(
    "/tournament/swiss-rounds", auth=None, response={200: list[SwissRoundSchema], 400: Response}
)
def get_swiss_rounds(
    request: AuthenticatedHttpRequest, id: int | None = None, slug: str | None = None
) -> tuple[int, QuerySet[SwissRound]] | tuple[int, message_response]:
    if id is None and slug is None:
        return 400, {"message": "Need either tournament id or slug"}
    try:
        if id is not None:
            tournament = Tournament.objects.get(id=id)
        else:
            tournament = Tournament.objects.get(event__slug=slug)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    return 200, SwissRound.objects.filter(tournament=tournament).order_by("sequence_number")


@api.post(
    "/tournament/swiss-round/{swiss_round_id}/rerun",
    response={200: list[SwissRoundSchema], 400: Response, 401: Response},
)
def rerun_swiss_round_api(
    request: AuthenticatedHttpRequest, swiss_round_id: int
) -> tuple[int, QuerySet[SwissRound]] | tuple[int, message_response]:
    try:
        swiss_round = SwissRound.objects.get(id=swiss_round_id)
    except SwissRound.DoesNotExist:
        return 400, {"message": "Swiss round does not exist"}

    tournament = swiss_round.tournament
    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied
    rerun_swiss_round(tournament, swiss_round)

    return 200, SwissRound.objects.filter(tournament=tournament).order_by("sequence_number")


@api.post(
    "/tournament/cross-pool/{tournament_id}",
    response={200: CrossPoolSchema, 400: Response, 401: Response},
)
def create_cross_pool(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, CrossPool] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    cross_pool = CrossPool(tournament=tournament)
    cross_pool.save()

    return 200, cross_pool


@api.get("/tournament/cross-pool", auth=None, response={200: CrossPoolSchema, 400: Response})
def get_cross_pool(
    request: AuthenticatedHttpRequest, id: int | None = None, slug: str | None = None
) -> tuple[int, CrossPool] | tuple[int, message_response]:
    if id is None and slug is None:
        return 400, {"message": "Need either tournament id or slug"}
    try:
        if id is not None:
            tournament = Tournament.objects.get(id=id)
        else:
            tournament = Tournament.objects.get(event__slug=slug)
        cross_pool = CrossPool.objects.get(tournament=tournament)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}
    except CrossPool.DoesNotExist:
        return 400, {"message": "Cross Pool does not exist"}

    return 200, cross_pool


@api.post(
    "/tournament/bracket/{tournament_id}",
    response={200: BracketSchema, 400: Response, 401: Response},
)
def create_bracket(
    request: AuthenticatedHttpRequest, tournament_id: int, bracket_details: BracketCreateSchema
) -> tuple[int, Bracket] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    try:
        bracket = build_bracket(
            tournament,
            name=bracket_details.name,
            sequence_number=bracket_details.sequence_number,
        )
    except ValueError as exc:
        return 400, {"message": str(exc)}

    return 200, bracket


@api.get("/tournament/brackets", auth=None, response={200: list[BracketSchema], 400: Response})
def get_brackets(
    request: AuthenticatedHttpRequest, id: int | None = None, slug: str | None = None
) -> tuple[int, QuerySet[Bracket]] | tuple[int, message_response]:
    if id is None and slug is None:
        return 400, {"message": "Need either tournament id or slug"}
    try:
        if id is not None:
            tournament = Tournament.objects.get(id=id)
        else:
            event = Event.objects.get(slug=slug)
            tournament = Tournament.objects.get(event=event)
    except (Tournament.DoesNotExist, Event.DoesNotExist):
        return 400, {"message": "Tournament does not exist"}

    return 200, Bracket.objects.filter(tournament=tournament)


@api.post(
    "/tournament/position-pool/{tournament_id}",
    response={200: PositionPoolSchema, 400: Response, 401: Response},
)
def create_position_pool(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    position_pool_details: PositionPoolCreateSchema,
) -> tuple[int, PositionPool] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    try:
        pool = build_position_pool(
            tournament,
            name=position_pool_details.name,
            sequence_number=position_pool_details.sequence_number,
            seeding=position_pool_details.seeding,
        )
    except ValueError as exc:
        return 400, {"message": str(exc)}

    return 200, pool


@api.get(
    "/tournament/position-pools",
    auth=None,
    response={200: list[PositionPoolSchema], 400: Response},
)
def get_position_pools(
    request: AuthenticatedHttpRequest, id: int | None = None, slug: str | None = None
) -> tuple[int, QuerySet[PositionPool]] | tuple[int, message_response]:
    if id is None and slug is None:
        return 400, {"message": "Need either tournament id or slug"}
    try:
        if id is not None:
            tournament = Tournament.objects.get(id=id)
        else:
            event = Event.objects.get(slug=slug)
            tournament = Tournament.objects.get(event=event)
    except (Tournament.DoesNotExist, Event.DoesNotExist):
        return 400, {"message": "Tournament does not exist"}

    return 200, PositionPool.objects.filter(tournament=tournament)


@api.post(
    "/tournament/match/{tournament_id}", response={200: MatchSchema, 400: Response, 401: Response}
)
def create_match(
    request: AuthenticatedHttpRequest, tournament_id: int, match_details: MatchCreateSchema
) -> tuple[int, Match] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    try:
        match_datetime = parse_match_time(match_details.time)
    except ValueError as exc:
        return 400, {"message": str(exc)}

    try:
        field = TournamentField.objects.get(id=match_details.field_id, tournament=tournament)
    except TournamentField.DoesNotExist:
        return 400, {"message": "Field does not exist"}

    match = Match(
        tournament=tournament,
        sequence_number=match_details.seq_num,
        time=match_datetime,
        field=field,
        placeholder_seed_1=match_details.seed_1,
        placeholder_seed_2=match_details.seed_2,
    )

    try:
        seed_1 = min(match_details.seed_1, match_details.seed_2)
        seed_2 = max(match_details.seed_1, match_details.seed_2)

        if match_details.stage == "pool":
            pool = Pool.objects.get(id=match_details.stage_id)
            match.pool = pool
            match.name = f"{pool.name}{seed_1} v {pool.name}{seed_2}"

        elif match_details.stage == "bracket":
            bracket = Bracket.objects.get(id=match_details.stage_id)
            match.bracket = bracket
            seeds = sorted(map(int, bracket.initial_seeding.keys()))
            start, end = seeds[0], seeds[-1]
            match.name = get_bracket_match_name(start=start, end=end, seed_1=seed_1, seed_2=seed_2)

        elif match_details.stage == "cross_pool":
            cross_pool = CrossPool.objects.get(id=match_details.stage_id)
            match.cross_pool = cross_pool
            match.name = "Cross Pool"

        elif match_details.stage == "position_pool":
            position_pool = PositionPool.objects.get(id=match_details.stage_id)
            match.position_pool = position_pool
            match.name = f"{position_pool.name}{seed_1} v {position_pool.name}{seed_2}"

        elif match_details.stage == "swiss_round":
            swiss_round = SwissRound.objects.get(id=match_details.stage_id)
            match.swiss_round = swiss_round
            match.name = f"Swiss {swiss_round.name} R{match_details.seq_num}"

    except (
        Pool.DoesNotExist,
        Bracket.DoesNotExist,
        CrossPool.DoesNotExist,
        PositionPool.DoesNotExist,
        SwissRound.DoesNotExist,
    ):
        return 400, {"message": "Stage does not exist"}

    match.save()

    return 200, match


@api.get(
    "/tournament/{tournament_id}/matches",
    auth=None,
    response={200: list[PublicMatchSchema], 400: Response},
)
def get_matches(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, QuerySet[Match]] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    return 200, public_matches(Match.objects.filter(tournament=tournament)).order_by("time")


@api.post(
    "/tournament/start/{tournament_id}",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def start_tournament(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, Tournament] | tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    try:
        begin_tournament(tournament)
    except ValueError as exc:
        return 400, {"message": str(exc)}

    return 200, tournament


@api.post(
    "/tournament/generate-fixtures/{tournament_id}",
    response={200: Response, 400: Response, 401: Response},
)
def generate_tournament_fixtures(
    request: AuthenticatedHttpRequest, tournament_id: int
) -> tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    populate_fixtures(tournament.id)

    return 200, {"message": "Tournament fixtures populated"}


@api.post(
    "/tournament/rules/{tournament_id}",
    response={200: TournamentSchema, 400: Response, 401: Response},
)
def update_rules(
    request: AuthenticatedHttpRequest, tournament_id: int, tournament_rules: TournamentRulesSchema
) -> tuple[int, Tournament | message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    tournament.rules = tournament_rules.rules
    tournament.save()

    return 200, tournament


@api.get("/match/{match_id}", auth=None, response={200: PublicMatchSchema, 400: Response})
def get_match(request: HttpRequest, match_id: int) -> tuple[int, Match | message_response]:
    try:
        match = public_matches(Match.objects.all()).get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    return 200, match


# Website ##########
# The India Ultimate website shows these and links to the hub for the rest.


@api.get("/public/matches", auth=None, response={200: list[RecentMatchSchema]})
def get_recent_matches(request: HttpRequest) -> QuerySet[Match]:
    """Matches from five days ago to five days ahead, in published tournaments."""
    days = datetime.timedelta(days=5)
    return (
        public_matches(Match.objects.filter(time__range=(now() - days, now() + days)))
        .exclude(tournament__status=Tournament.Status.DRAFT)
        .select_related("tournament__event")
        .order_by("time")
    )


@api.get("/public/announcements", auth=None, response={200: list[AnnouncementHeadlineSchema]})
def get_announcement_headlines(request: HttpRequest) -> QuerySet[Announcement]:
    """Every published headline, members-only ones too: reading one needs a sign-in."""
    return (
        Announcement.objects.filter(is_published=True)
        .only(*AnnouncementHeadlineSchema.Meta.fields)
        .order_by("-created_at")
    )


ALREADY_FINAL = {"message": "This match already has a final score."}
NO_TEAMS_YET = {"message": "This match's teams aren't set yet."}


@api.post("/match/{match_id}/score", response={200: MatchSchema, 400: Response, 401: Response})
def add_match_score(
    request: AuthenticatedHttpRequest, match_id: int, match_scores: MatchScoreSchema
) -> tuple[int, Match | message_response]:
    try:
        match = Match.objects.get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    denied = _deny_unless_manager(request.user, match.tournament)
    if denied:
        return denied

    if match.status == Match.Status.YET_TO_FIX:
        return 400, NO_TEAMS_YET
    if match.status == Match.Status.COMPLETED or not update_match_score_and_results(
        match, match_scores.team_1_score, match_scores.team_2_score
    ):
        return 400, ALREADY_FINAL
    populate_fixtures(match.tournament.id)

    return 200, match


@api.post(
    "/match/{match_id}/submit-score", response={200: MatchSchema, 400: Response, 401: Response}
)
def submit_match_score(
    request: AuthenticatedHttpRequest, match_id: int, match_scores: MatchScoreSchema
) -> tuple[int, Match | message_response]:
    try:
        match = Match.objects.get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    if match.status == Match.Status.COMPLETED:
        return 400, ALREADY_FINAL
    if match.status == Match.Status.YET_TO_FIX or match.team_1 is None or match.team_2 is None:
        return 400, NO_TEAMS_YET

    _player_team_id, admin_team_ids = user_tournament_teams(match.tournament, request.user)

    if match.team_1.id not in admin_team_ids and match.team_2.id not in admin_team_ids:
        return 401, {"message": "User not authorised to add score for this match"}

    match_score = MatchScore.objects.create(
        score_team_1=match_scores.team_1_score,
        score_team_2=match_scores.team_2_score,
        entered_by=request.user.player_profile,
    )

    suggested = []
    if match.team_1.id in admin_team_ids:
        match.suggested_score_team_1 = match_score
        suggested.append("suggested_score_team_1")
    if match.team_2.id in admin_team_ids:
        match.suggested_score_team_2 = match_score
        suggested.append("suggested_score_team_2")

    match.save(update_fields=suggested)
    match.refresh_from_db()

    if is_submitted_scores_equal(match) and update_match_score_and_results(
        match, match_scores.team_1_score, match_scores.team_2_score
    ):
        populate_fixtures(match.tournament.id)

    return 200, match


SPIRIT_BLOCK_TEAMS = {
    "spirit_score_team_1": 1,
    "spirit_score_team_2": 2,
    "self_spirit_score_team_1": 1,
    "self_spirit_score_team_2": 2,
}


def _save_spirit_blocks(
    match: Match, blocks: dict[str, SpiritScoreUpdateSchema]
) -> message_response | None:
    """Replace the named spirit blocks of `match`, all or none."""
    try:
        with transaction.atomic():
            for attr, score in blocks.items():
                team_id = match.team_1_id if SPIRIT_BLOCK_TEAMS[attr] == 1 else match.team_2_id
                if team_id is None:
                    raise SpiritScoreError("The match does not have both teams yet")
                if attr.startswith("self_"):
                    no_nominees = {"mvp_id": None, "msp_id": None}
                    given = score.model_copy(update=no_nominees)
                else:
                    given = score
                setattr(
                    match,
                    attr,
                    create_spirit_scores(given, match.tournament, team_id, getattr(match, attr)),
                )
    except SpiritScoreError as exc:
        return {"message": str(exc)}
    return None


@api.post("/match/{match_id}/update", response={200: MatchSchema, 400: Response, 401: Response})
def update_match(
    request: AuthenticatedHttpRequest, match_id: int, match_details: MatchUpdateSchema
) -> tuple[int, Match] | tuple[int, message_response]:
    try:
        match = Match.objects.get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    denied = _deny_unless_manager(request.user, match.tournament)
    if denied:
        return denied

    if match_details.time:
        try:
            match.time = parse_match_time(match_details.time)
        except ValueError as exc:
            # Previously an unhandled strptime failure, i.e. a 500.
            return 400, {"message": str(exc)}

    if match_details.field_id:
        try:
            field = TournamentField.objects.get(
                id=match_details.field_id, tournament=match.tournament
            )
        except TournamentField.DoesNotExist:
            return 400, {"message": "Field does not exist"}

        match.field = field

    if match_details.video_url:
        match.video_url = match_details.video_url

    if match_details.duration_mins:
        match.duration_mins = match_details.duration_mins

    blocks = {
        attr: score
        for attr in SPIRIT_BLOCK_TEAMS
        if (score := getattr(match_details, attr)) is not None
    }
    if blocks:
        if match.status == Match.Status.YET_TO_FIX:
            return 400, NO_TEAMS_YET
        error = _save_spirit_blocks(match, blocks)
        if error:
            return 400, error

    match.save()

    if blocks:
        update_tournament_spirit_rankings(match.tournament)

    return 200, match


@api.post(
    "/match/{match_id}/submit-spirit-score",
    response={200: MatchSchema, 400: Response, 401: Response},
)
def submit_match_spirit_score(
    request: AuthenticatedHttpRequest, match_id: int, spirit_score: SpiritScoreSubmitSchema
) -> tuple[int, Match] | tuple[int, message_response]:
    try:
        match = Match.objects.get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    _player_team_id, admin_team_ids = user_tournament_teams(match.tournament, request.user)

    if spirit_score.team_id not in admin_team_ids:
        return 401, {"message": "User not authorised to add score for this match"}

    if match.status not in {Match.Status.SCHEDULED, Match.Status.COMPLETED}:
        return 400, NO_TEAMS_YET

    if match.team_1 is not None and match.team_1.id == spirit_score.team_id:
        own, opponent = "1", "2"
    elif match.team_2 is not None and match.team_2.id == spirit_score.team_id:
        own, opponent = "2", "1"
    else:
        return 401, {"message": "User not authorised to add score for this match"}

    if (
        match.status == Match.Status.SCHEDULED
        and getattr(match, f"suggested_score_team_{own}") is None
    ):
        return 400, {"message": "Submit the match score before the spirit scores"}

    blocks = {
        f"spirit_score_team_{opponent}": spirit_score.opponent,
        f"self_spirit_score_team_{own}": spirit_score.self,
    }
    error = _save_spirit_blocks(match, blocks)
    if error:
        return 400, error

    match.save(update_fields=list(blocks))
    update_tournament_spirit_rankings(match.tournament)
    return 200, match


@api.delete("/match/{match_id}", response={200: Response, 400: Response, 401: Response})
def delete_match(request: AuthenticatedHttpRequest, match_id: int) -> tuple[int, message_response]:
    try:
        match = Match.objects.get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    denied = _deny_unless_manager(request.user, match.tournament)
    if denied:
        return denied

    match.delete()

    return 200, {"message": "Success"}


# Match Stats ##########


@api.post("/match/{match_id}/stats", response={200: MatchStatsSchema, 400: Response, 401: Response})
def create_match_stats(
    request: AuthenticatedHttpRequest, match_id: int, body: MatchStatsCreateSchema
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
        team = Team.objects.get(id=body.initial_possession_team_id)
    except (Match.DoesNotExist, Team.DoesNotExist):
        return 400, {"message": "Match or Team does not exist"}

    if request.user not in match.tournament.volunteers.all():
        return 401, {"message": VOLUNTEERS_START_STATS}

    if match.status in {Match.Status.YET_TO_FIX} or match.team_1 is None or match.team_2 is None:
        return 400, {"message": "Match stats cant be created in current status"}

    ratio = MatchStats.GenderRatio.NA

    if match.tournament.event.type == Event.Type.MIXED and body.initial_ratio is None:
        return 400, {"message": "Initial ratio is required for mixed tournament match stats"}

    if match.tournament.event.type == Event.Type.MIXED and body.initial_ratio is not None:
        if body.initial_ratio.upper() == MatchStats.GenderRatio.MALE.value.upper():
            ratio = MatchStats.GenderRatio.MALE
        elif body.initial_ratio.upper() == MatchStats.GenderRatio.FEMALE.value.upper():
            ratio = MatchStats.GenderRatio.FEMALE

    # Another volunteer may have started this match's stats already: theirs stand.
    match_stats, _ = MatchStats.objects.get_or_create(
        match=match,
        defaults={
            "tournament": match.tournament,
            "initial_possession": team,
            "current_possession": team,
            "initial_ratio": ratio,
            "current_ratio": ratio,
            # NOTE: ignoring line selection for regionals stats
            "status_team_1": MatchStats.TeamStatus.COMPLETED_LINE_SELECTION,
            "status_team_2": MatchStats.TeamStatus.COMPLETED_LINE_SELECTION,
        },
    )

    return 200, match_stats


@api.get(
    "/match/{match_id}/stats", auth=None, response={200: PublicMatchStatsSchema, 400: Response}
)
def get_match_stats(
    request: HttpRequest, match_id: int
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
    except Match.DoesNotExist:
        return 400, {"message": "Match does not exist"}

    try:
        stats = public_match_stats(MatchStats.objects.all()).get(match=match)
    except MatchStats.DoesNotExist:
        return 400, {"message": "Stats does not exist"}

    return 200, stats


@api.post(
    "/match/{match_id}/stats/event",
    response={200: MatchStatsSchema, 400: Response, 401: Response, 422: Response},
)
def create_match_stats_event(
    request: AuthenticatedHttpRequest, match_id: int, body: MatchEventCreateSchema
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
        MatchStats.objects.get(match=match)
        team = Team.objects.get(id=body.team_id)
    except (Match.DoesNotExist, MatchStats.DoesNotExist, Team.DoesNotExist):
        return 400, {"message": "Match or Stats or Team does not exist"}

    if request.user not in match.tournament.volunteers.all():
        return 401, {"message": VOLUNTEERS_START_STATS}

    return handle_all_events(match_event=body, match=match, team=team)


@api.post(
    "/match/{match_id}/stats/switch-offense",
    response={200: MatchStatsSchema, 400: Response, 401: Response, 422: Response},
)
def switch_offense(
    request: AuthenticatedHttpRequest, match_id: int
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
        MatchStats.objects.get(match=match)
    except (Match.DoesNotExist, MatchStats.DoesNotExist):
        return 400, {"message": "Match or Stats does not exist"}

    if request.user not in match.tournament.volunteers.all():
        return 401, {"message": VOLUNTEERS_RECORD_STATS}

    return handle_switch_offense(match=match)


@api.post(
    "/match/{match_id}/stats/event/undo",
    response={200: MatchStatsSchema, 400: Response, 401: Response, 422: Response},
)
def match_stats_undo(
    request: AuthenticatedHttpRequest, match_id: int
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
        MatchStats.objects.get(match=match)
    except (Match.DoesNotExist, MatchStats.DoesNotExist):
        return 400, {"message": "Match or Team does not exist"}

    if request.user not in match.tournament.volunteers.all():
        return 401, {"message": VOLUNTEERS_RECORD_STATS}

    return handle_undo(match)


@api.post(
    "/match/{match_id}/stats/half-time",
    response={200: MatchStatsSchema, 400: Response, 401: Response, 422: Response},
)
def match_stats_half_time(
    request: AuthenticatedHttpRequest, match_id: int
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
        MatchStats.objects.get(match=match)
    except (Match.DoesNotExist, MatchStats.DoesNotExist):
        return 400, {"message": "Match or Team does not exist"}

    if request.user not in match.tournament.volunteers.all():
        return 401, {"message": VOLUNTEERS_RECORD_STATS}

    return handle_half_time(match)


@api.post(
    "/match/{match_id}/stats/full-time",
    response={200: MatchStatsSchema, 400: Response, 401: Response, 422: Response},
)
def match_stats_full_time(
    request: AuthenticatedHttpRequest, match_id: int
) -> tuple[int, MatchStats | message_response]:
    try:
        match = Match.objects.get(id=match_id)
        MatchStats.objects.get(match=match)
    except (Match.DoesNotExist, MatchStats.DoesNotExist):
        return 400, {"message": "Match or Team does not exist"}

    if request.user not in match.tournament.volunteers.all():
        return 401, {"message": VOLUNTEERS_RECORD_STATS}

    return handle_full_time(match)


@api.get(
    "/tournament/{tournament_slug}/leaderboard",
    auth=None,
    response={200: dict[str, list[dict[str, Any]]], 400: Response},
)
def get_tournament_leaderboard(
    request: HttpRequest, tournament_slug: str
) -> tuple[int, Any | message_response]:
    try:
        event = Event.objects.get(slug=tournament_slug)
        tournament = Tournament.objects.get(event=event)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament does not exist"}
    except Event.DoesNotExist:
        return 400, {"message": "Event does not exist"}

    match_stats = MatchStats.objects.filter(tournament=tournament).values_list("id", flat=True)

    scores = (
        MatchEvent.objects.filter(
            stats_id__in=match_stats,
            type=MatchEvent.EventType.SCORE,
            scored_by__isnull=False,
        )
        .annotate(
            player_id=F("scored_by_id"),
            first_name=F("scored_by__user__first_name"),
            last_name=F("scored_by__user__last_name"),
            team_name=F("team__name"),
            gender=F("scored_by__gender"),
            slug=F("scored_by__slug"),
        )
        .values("player_id", "first_name", "last_name", "team_name", "gender", "slug")
        .annotate(num_scores=Count("player_id"))
        .order_by("-num_scores")
    )

    assists = (
        MatchEvent.objects.filter(
            stats_id__in=match_stats,
            type=MatchEvent.EventType.SCORE,
            assisted_by__isnull=False,
        )
        .annotate(
            player_id=F("assisted_by_id"),
            first_name=F("assisted_by__user__first_name"),
            last_name=F("assisted_by__user__last_name"),
            team_name=F("team__name"),
            gender=F("assisted_by__gender"),
            slug=F("assisted_by__slug"),
        )
        .values("player_id", "first_name", "last_name", "team_name", "gender", "slug")
        .annotate(num_assists=Count("player_id"))
        .order_by("-num_assists")
    )

    blocks = (
        MatchEvent.objects.filter(
            stats_id__in=match_stats,
            type=MatchEvent.EventType.BLOCK,
            block_by__isnull=False,
        )
        .annotate(
            player_id=F("block_by_id"),
            first_name=F("block_by__user__first_name"),
            last_name=F("block_by__user__last_name"),
            team_name=F("team__name"),
            gender=F("block_by__gender"),
            slug=F("block_by__slug"),
        )
        .values("player_id", "first_name", "last_name", "team_name", "gender", "slug")
        .annotate(num_blocks=Count("player_id"))
        .order_by("-num_blocks")
    )

    players_map = {}

    for score in scores:
        players_map[score["player_id"]] = score

    for assist in assists:
        player = players_map.setdefault(assist["player_id"], assist)
        player["num_assists"] = assist["num_assists"]

    for block in blocks:
        player = players_map.setdefault(block["player_id"], block)
        player["num_blocks"] = block["num_blocks"]

    players = list(players_map.values())

    for player in players:
        player["num_total"] = (
            player.get("num_scores", 0) + player.get("num_assists", 0) + player.get("num_blocks", 0)
        )

    players = sorted(players, key=lambda p: p["num_total"], reverse=True)

    return 200, {
        "scores": list(scores),
        "assists": list(assists),
        "blocks": list(blocks),
        "total": players,
    }


# Contact Form ##########
@api.post("/contact", response={200: Response, 400: Response, 422: Response})
def contact(
    request: AuthenticatedHttpRequest,
    contact_form: ContactFormSchema,
    attachment: UploadedFile | None = File(None),  # noqa: B008
) -> tuple[int, message_response]:
    name = request.user.get_full_name()
    message = f"Name: {name}\nEmail: {request.user.email}\n\n{contact_form.description}"
    if attachment:
        name = f"contact-form-attachments/{attachment.name}"
        path = default_storage.save(name, attachment)
        # The storage's URL: on Cloudinary, the file isn't under MEDIA_URL.
        url = request.build_absolute_uri(default_storage.url(path))
        message += f"\n\nAttachment: {url}"

    try:
        mail.send_mail(
            subject=contact_form.subject,
            message=message,
            from_email=settings.EMAIL_HOST_USER,
            recipient_list=[settings.EMAIL_SUPPORT],
            fail_silently=False,
        )
        return 200, {"message": "Email sent successfully."}
    except Exception as e:
        return 422, {"message": str(e)}


def parse_match_name(name: str) -> tuple[str | None, list[str | int] | None]:
    """
    Parse match name to determine type and seeds.
    Returns: (match_type, seeds) where match_type is 'pool', 'cross_pool', 'swiss_round', or 'bracket'.
    For swiss_round, seeds = [round_num, match_num].
    """
    name = name.strip().upper()

    # Pool match pattern: "A1 vs A2" or "PP1 vs PP2"
    pool_pattern = r"^([A-Z]+)(\d+)\s+(?:vs|VS)\s+([A-Z]+)(\d+)$"
    pool_match = re.match(pool_pattern, name)
    if pool_match:
        pool1, seed1, pool2, seed2 = pool_match.groups()
        if pool1 == pool2:  # Same pool/position pool
            return "pool", [int(seed1), int(seed2)]
        return None, None

    # Cross pool pattern: "CP 1 vs 2"
    cp_pattern = r"^CP\s+(\d+)\s+(?:vs|VS)\s+(\d+)$"
    cp_match = re.match(cp_pattern, name)
    if cp_match:
        seed1, seed2 = cp_match.groups()
        return "cross_pool", [int(seed1), int(seed2)]

    # Swiss round pattern: "SW A - 1 M1" or "SA R1 M1"
    swiss_pattern = r"^SW\s+([A-Z]+)\s*-\s*(\d+)\s+M(\d+)$"
    swiss_match = re.match(swiss_pattern, name)
    if swiss_match:
        group_name, round_num, match_num = swiss_match.groups()
        return "swiss_round", [group_name, int(round_num), int(match_num)]

    # Legacy format: "SA R1 M1"
    swiss_pattern = r"^S([A-Z]+)\s*R(\d+)\s+M(\d+)$"
    swiss_match = re.match(swiss_pattern, name)
    if swiss_match:
        group_name, round_num, match_num = swiss_match.groups()
        return "swiss_round", [group_name, int(round_num), int(match_num)]

    # Bracket pattern: "1 vs 2"
    bracket_pattern = r"^(\d+)\s+(?:vs|VS)\s+(\d+)$"
    bracket_match = re.match(bracket_pattern, name)
    if bracket_match:
        seed1, seed2 = bracket_match.groups()
        return "bracket", [int(seed1), int(seed2)]

    return None, None


@api.post(
    "/tournament/{tournament_id}/update-schedule",
    response={200: Response, 400: Response, 401: Response},
)
def update_tournament_schedule(
    request: AuthenticatedHttpRequest,
    tournament_id: int,
    schedule_file: UploadedFile = File(...),  # noqa: B008
) -> tuple[int, message_response]:
    try:
        tournament = Tournament.objects.get(id=tournament_id)
    except Tournament.DoesNotExist:
        return 400, {"message": "Tournament not found"}

    denied = _deny_unless_manager(request.user, tournament)
    if denied:
        return denied

    # Read CSV file
    try:
        file_content = schedule_file.read().decode("utf-8")
        csv_file = StringIO(file_content)
        reader = csv.DictReader(csv_file)

        # Check if fieldnames exists
        if not reader.fieldnames:
            return 400, {"message": "CSV file has no headers"}

        # Get field columns dynamically
        # Get all field names from tournament
        tournament_field_names = {
            field.name for field in TournamentField.objects.filter(tournament=tournament)
        }
        field_columns = [col for col in reader.fieldnames if col in tournament_field_names]
        if not field_columns:
            return 400, {
                "message": "No valid field columns found in CSV. Column names should match field names in tournament settings."
            }

        # Validate all fields exist in tournament
        tournament_fields = {
            field.name: field for field in TournamentField.objects.filter(tournament=tournament)
        }

        missing_fields = [col for col in field_columns if col not in tournament_fields]
        if missing_fields:
            return 400, {
                "message": f"Following fields do not exist in tournament: {', '.join(missing_fields)}. "
                "Please create them in tournament settings first."
            }

        updates: list[dict[str, Any]] = []
        for row in reader:
            try:
                # Skip empty rows
                if not any(row.values()):
                    continue

                # Parse date and times
                date_str = row.get("Date", "").strip()
                if not date_str:
                    continue

                start_time = row.get("Start Time", "").strip()
                end_time = row.get("End Time", "").strip()

                # Convert date and times to datetime objects
                if start_time:
                    # Same conversion the manager and the agent use, so a schedule
                    # imported from a spreadsheet reads back identically to one
                    # typed in by hand. The dd/mm/yyyy layout is this endpoint's own.
                    start_datetime = as_match_time(
                        datetime.datetime.strptime(  # noqa: DTZ007 — as_match_time attaches it
                            f"{date_str} {start_time}", "%d/%m/%Y %H:%M:%S"
                        )
                    )

                    # Calculate duration in minutes
                    if end_time:
                        end_datetime = as_match_time(
                            datetime.datetime.strptime(  # noqa: DTZ007 — as_match_time attaches it
                                f"{date_str} {end_time}", "%d/%m/%Y %H:%M:%S"
                            )
                        )
                        duration = int((end_datetime - start_datetime).total_seconds() / 60)
                    else:
                        duration = 75  # Default duration

                    # Process each field column
                    for field_col in field_columns:
                        match_name = row.get(field_col, "").strip()
                        if not match_name:
                            continue

                        # Get the existing tournament field
                        field_obj = tournament_fields[field_col]

                        # Parse match name to determine type and seeds
                        match_type, seeds = parse_match_name(match_name)
                        if not match_type or not seeds:
                            return 400, {"message": f"Invalid match name format: {match_name}"}

                        # Find match based on type
                        if match_type == "pool":
                            # Look in pools and position pools
                            match = Match.objects.filter(
                                Q(pool__isnull=False) | Q(position_pool__isnull=False),
                                tournament=tournament,
                                name__iexact=match_name,
                            ).first()
                        elif match_type == "cross_pool":
                            match = Match.objects.filter(
                                cross_pool__isnull=False,
                                tournament=tournament,
                                placeholder_seed_1=seeds[0],
                                placeholder_seed_2=seeds[1],
                            ).first()
                        elif match_type == "swiss_round":
                            # seeds = [group_name, round_number, match_num]
                            match = Match.objects.filter(
                                swiss_round__isnull=False,
                                tournament=tournament,
                                name=f"Swiss {seeds[0]} R{seeds[1]} M{seeds[2]}",
                            ).first()
                        elif match_type == "bracket":
                            match = Match.objects.filter(
                                bracket__isnull=False,
                                tournament=tournament,
                                placeholder_seed_1=seeds[0],
                                placeholder_seed_2=seeds[1],
                            ).first()
                        else:
                            match = None

                        if match is not None:
                            updates.append(
                                {
                                    "match": match,
                                    "time": start_datetime,
                                    "duration_mins": duration,
                                    "field": field_obj,
                                }
                            )
                        else:
                            return 400, {
                                "message": f"Match not found: {match_name}. "
                                f"Make sure the match exists in the tournament."
                            }

            except (ValueError, KeyError) as e:
                return 400, {"message": f"Error processing row: {e!s}"}

        # Perform all updates in a transaction
        with transaction.atomic():
            for update in updates:
                match = cast(Match, update["match"])
                match.time = update["time"]
                match.duration_mins = update["duration_mins"]
                match.field = update["field"]
                match.save()

        return 200, {"message": f"Successfully updated {len(updates)} matches"}

    except Exception as e:
        return 400, {"message": f"Error processing file: {e!s}"}
