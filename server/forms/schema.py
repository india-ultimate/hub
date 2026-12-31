from datetime import datetime
from typing import Any, Literal

from ninja import ModelSchema, Schema

from server.schema import Response
from server.transaction.models import RazorpayRefund, RazorpayTransaction

from .access import request_can_create_forms
from .models import Form, FormResponse


class SubmitErrorSchema(Response):
    closed: bool = False


class FormFieldSchema(Schema):
    key: str
    label: str
    type: str
    required: bool = False
    options: list[str] = []
    section: str = ""
    goto: dict[str, str] = {}


class FormSectionSchema(Schema):
    key: str
    title: str = ""
    description: str = ""
    next: str = ""


class FormCreateSchema(Schema):
    title: str
    description: str = ""
    sections: list[FormSectionSchema] = []
    fields: list[FormFieldSchema]
    payment_amount: int | None = None
    is_active: bool = True
    closes_at: datetime | None = None


class CanManageMixin(Schema):
    can_manage: bool

    @staticmethod
    def resolve_can_manage(form: Form, context: dict[str, Any]) -> bool:
        request = context["request"]
        return request.user.is_staff or (
            form.created_by_id == request.user.id and request_can_create_forms(request)
        )


class FormListSchema(CanManageMixin, ModelSchema):
    is_open: bool

    class Meta:
        model = Form
        fields = [
            "id",
            "title",
            "description",
            "slug",
            "payment_amount",
            "is_active",
            "closes_at",
        ]


class FormSchema(CanManageMixin, ModelSchema):
    is_open: bool

    class Meta:
        model = Form
        fields = [
            "id",
            "title",
            "description",
            "slug",
            "sections",
            "fields",
            "payment_amount",
            "is_active",
            "closes_at",
        ]


class FormResponseCreateSchema(Schema):
    answers: dict[str, Any]


def _latest_refund(response: FormResponse) -> RazorpayRefund | None:
    """The newest refund on a response's payment; .all() reads the prefetch."""
    if response.transaction is None:
        return None
    return max(response.transaction.refunds.all(), key=lambda refund: refund.pk, default=None)


class FormResponseSchema(ModelSchema):
    """Staff view of a response, including the responder's identity."""

    name: str
    email: str
    phone: str
    has_payment: bool
    paid_amount: int | None
    payment_id: str | None
    refund_id: str | None
    refund_status: Literal["pending", "refunded", "failed"] | None

    @staticmethod
    def resolve_has_payment(response: FormResponse) -> bool:
        return response.transaction_id is not None

    @staticmethod
    def resolve_paid_amount(response: FormResponse) -> int | None:
        return response.transaction.amount if response.transaction else None

    @staticmethod
    def resolve_payment_id(response: FormResponse) -> str | None:
        return (response.transaction.payment_id or None) if response.transaction else None

    @staticmethod
    def resolve_refund_id(response: FormResponse) -> str | None:
        latest = _latest_refund(response)
        return (latest.razorpay_refund_id or None) if latest else None

    @staticmethod
    def resolve_refund_status(response: FormResponse) -> str | None:
        order = response.transaction
        if order is None:
            return None
        # The newest refund says where things stand: an order counts as
        # refunded while its refund is still pending.
        latest = _latest_refund(response)
        if latest is None:
            # Refunded with no record here: marked by hand or from the dashboard
            refunded = order.status == RazorpayTransaction.TransactionStatusChoices.REFUNDED
            return "refunded" if refunded else None
        if latest.status == RazorpayRefund.Status.PROCESSED:
            return "refunded"
        if latest.status == RazorpayRefund.Status.FAILED:
            return "failed"
        return "pending"

    @staticmethod
    def resolve_name(response: FormResponse) -> str:
        return response.user.get_full_name()

    @staticmethod
    def resolve_email(response: FormResponse) -> str:
        return response.user.email

    @staticmethod
    def resolve_phone(response: FormResponse) -> str:
        return response.user.phone

    class Meta:
        model = FormResponse
        fields = ["id", "answers", "is_paid", "submitted_at"]


class MyFormResponseSchema(ModelSchema):
    """The current user's own response."""

    class Meta:
        model = FormResponse
        fields = ["id", "answers", "is_paid", "submitted_at"]


class RefundRequestSchema(Schema):
    reason: str


class RefundFailureSchema(Schema):
    name: str
    error: str


class RefundAllSchema(Schema):
    refunded: int
    skipped: int
    failed: list[RefundFailureSchema]


class FormSubmitResponseSchema(Schema):
    status: str
    order: dict[str, Any] | None = None
