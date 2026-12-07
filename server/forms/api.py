from typing import Any

from django.db.models import Q, QuerySet
from django.http import HttpResponse
from django.utils import timezone
from ninja import Router

from server.schema import Response
from server.transaction.models import AuthenticatedHttpRequest
from server.types import message_response
from server.utils import slugify_max

from .access import can_manage_form, request_can_create_forms
from .models import Form, FormResponse
from .schema import (
    FormCreateSchema,
    FormListSchema,
    FormResponseCreateSchema,
    FormResponseSchema,
    FormSchema,
    FormSubmitResponseSchema,
    MyFormResponseSchema,
    SubmitErrorSchema,
)
from .utils import (
    build_responses_csv,
    closed_message,
    create_form_payment_order,
    naive_closing_error,
    path_fields,
    send_form_submission_email,
    validate_answers,
    validate_structure,
)

router = Router()


def _unique_slug(title: str) -> str:
    base = slugify_max(title) or "form"
    slug = base
    n = 1
    while Form.objects.filter(slug=slug).exists():
        n += 1
        slug = f"{base}-{n}"
    return slug


@router.get("/", response={200: list[FormListSchema]})
def list_forms(request: AuthenticatedHttpRequest) -> QuerySet[Form]:
    forms = Form.objects.all()
    if not request.user.is_staff:
        visible = Q(is_active=True)
        if request_can_create_forms(request):
            visible |= Q(created_by=request.user)
        forms = forms.filter(visible)
    return forms.order_by("-created_at")


@router.post("/", response={200: FormSchema, 400: Response, 401: Response})
def create_form(
    request: AuthenticatedHttpRequest, data: FormCreateSchema
) -> tuple[int, Form | message_response]:
    if not request_can_create_forms(request):
        return 401, {"message": "Only form creators can create forms"}

    sections = [s.model_dump() for s in data.sections]
    fields = [f.model_dump() for f in data.fields]
    error = validate_structure(sections, fields) or naive_closing_error(data.closes_at)
    if error:
        return 400, {"message": error}

    form = Form.objects.create(
        title=data.title,
        description=data.description,
        slug=_unique_slug(data.title),
        sections=sections,
        fields=fields,
        payment_amount=data.payment_amount,
        is_active=data.is_active,
        closes_at=data.closes_at,
        created_by=request.user,
    )
    return 200, form


@router.get("/{slug}", response={200: FormSchema, 404: Response})
def get_form(request: AuthenticatedHttpRequest, slug: str) -> tuple[int, Form | message_response]:
    try:
        return 200, Form.objects.get(slug=slug)
    except Form.DoesNotExist:
        return 404, {"message": "Form does not exist"}


@router.put("/{slug}", response={200: FormSchema, 400: Response, 401: Response, 404: Response})
def update_form(
    request: AuthenticatedHttpRequest, slug: str, data: FormCreateSchema
) -> tuple[int, Form | message_response]:
    try:
        form = Form.objects.get(slug=slug)
    except Form.DoesNotExist:
        return 404, {"message": "Form does not exist"}
    if not can_manage_form(request.user, form):
        return 401, {"message": "Only this form's creator or staff can edit it"}

    sections = (
        [s.model_dump() for s in data.sections]
        if "sections" in data.model_fields_set
        else form.sections
    )
    fields = [f.model_dump() for f in data.fields]
    error = validate_structure(sections, fields) or naive_closing_error(data.closes_at)
    if error:
        return 400, {"message": error}

    form.title = data.title
    form.description = data.description
    form.sections = sections
    form.fields = fields
    form.payment_amount = data.payment_amount
    form.is_active = data.is_active
    columns = ["title", "description", "sections", "fields", "payment_amount", "is_active"]
    if "closes_at" in data.model_fields_set:
        form.closes_at = data.closes_at
        columns.append("closes_at")
    form.save(update_fields=columns)
    return 200, form


@router.post(
    "/{slug}/responses",
    response={200: FormSubmitResponseSchema, 400: SubmitErrorSchema, 404: Response, 502: str},
)
def submit_response(
    request: AuthenticatedHttpRequest, slug: str, data: FormResponseCreateSchema
) -> tuple[int, dict[str, Any] | message_response | str]:
    try:
        form = Form.objects.get(slug=slug, is_active=True)
    except Form.DoesNotExist:
        return 404, {"message": "Form does not exist or is not active"}
    if not form.is_open:
        return 400, {"message": closed_message(form, timezone.now()), "closed": True}

    error = validate_answers(form, data.answers)
    if error:
        return 400, {"message": error}

    answers = {
        f["key"]: data.answers[f["key"]]
        for f in path_fields(form, data.answers)
        if f["key"] in data.answers
    }
    response = FormResponse.objects.create(form=form, user=request.user, answers=answers)

    if form.needs_payment:
        order = create_form_payment_order(request, form, response)
        if order is None:
            return 502, "Failed to connect to Razorpay."
        return 200, {"status": "payment_required", "order": order}

    response.is_paid = True
    response.save(update_fields=["is_paid"])
    send_form_submission_email(response)
    return 200, {"status": "ok"}


@router.get(
    "/{slug}/responses", response={200: list[FormResponseSchema], 401: Response, 404: Response}
)
def list_responses(
    request: AuthenticatedHttpRequest, slug: str
) -> tuple[int, QuerySet[FormResponse] | message_response]:
    try:
        form = Form.objects.get(slug=slug)
    except Form.DoesNotExist:
        return 404, {"message": "Form does not exist"}
    if not can_manage_form(request.user, form):
        return 401, {"message": "Only this form's creator or staff can view its responses"}

    # Only finalized submissions count. Unpaid rows on paid forms are transient
    # payment-tracking state (free-form responses are marked paid on submit).
    return (
        200,
        form.responses.filter(is_paid=True).select_related("user").order_by("-submitted_at"),
    )


@router.get(
    "/{slug}/responses/csv",
    response={200: None, 401: Response, 404: Response},
)
def export_responses_csv(
    request: AuthenticatedHttpRequest, slug: str
) -> HttpResponse | tuple[int, message_response]:
    try:
        form = Form.objects.get(slug=slug)
    except Form.DoesNotExist:
        return 404, {"message": "Form does not exist"}
    if not can_manage_form(request.user, form):
        return 401, {"message": "Only this form's creator or staff can download its responses"}

    responses = form.responses.filter(is_paid=True).select_related("user").order_by("-submitted_at")
    csv_content = build_responses_csv(form, responses)
    response = HttpResponse(csv_content, content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{form.slug}-responses.csv"'
    return response


@router.get("/{slug}/my-responses", response={200: list[MyFormResponseSchema], 404: Response})
def list_my_responses(
    request: AuthenticatedHttpRequest, slug: str
) -> tuple[int, QuerySet[FormResponse] | message_response]:
    try:
        form = Form.objects.get(slug=slug)
    except Form.DoesNotExist:
        return 404, {"message": "Form does not exist"}

    return (
        200,
        form.responses.filter(user=request.user, is_paid=True).order_by("-submitted_at"),
    )
