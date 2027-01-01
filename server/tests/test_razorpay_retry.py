from unittest import mock

import razorpay
import requests
from django.test import TestCase

from server.registration.api import settle_if_paid
from server.transaction.client import razorpay as razorpay_client
from server.transaction.models import RazorpayTransaction

TOO_MANY = razorpay.errors.BadRequestError("Too many requests")
ORDER = {"id": "order_1"}

SLEEP = "server.transaction.client.razorpay.time.sleep"
CREATE = "server.transaction.client.razorpay.CLIENT.order.create"
REFUND = "server.transaction.client.razorpay.CLIENT.payment.refund"


class TestCreateOrderRetry(TestCase):
    def test_a_rate_limited_call_is_tried_again(self) -> None:
        with mock.patch(SLEEP) as sleep, mock.patch(
            CREATE, side_effect=[TOO_MANY, dict(ORDER)]
        ) as create:
            order = razorpay_client.create_order(100)
        assert order is not None  # noqa: S101 - narrows the type
        self.assertEqual(order["order_id"], "order_1")
        self.assertEqual(create.call_count, 2)
        self.assertEqual(sleep.call_count, 1)

    def test_three_refusals_give_up_as_before(self) -> None:
        with mock.patch(SLEEP) as sleep, mock.patch(CREATE, side_effect=[TOO_MANY] * 3) as create:
            self.assertIsNone(razorpay_client.create_order(100))
        self.assertEqual(create.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_other_errors_are_not_tried_again(self) -> None:
        for error in (razorpay.errors.BadRequestError("Bad amount"), requests.Timeout()):
            with mock.patch(SLEEP) as sleep, mock.patch(CREATE, side_effect=error) as create:
                self.assertIsNone(razorpay_client.create_order(100))
            self.assertEqual(create.call_count, 1)
            sleep.assert_not_called()


class TestSettleIfPaidRetry(TestCase):
    def test_a_rate_limited_read_still_settles_the_order(self) -> None:
        order = RazorpayTransaction(order_id="order_1")
        fetch = "server.transaction.client.razorpay.CLIENT.order.fetch"
        payments = "server.transaction.client.razorpay.CLIENT.order.payments"
        with mock.patch(SLEEP), mock.patch(
            fetch, side_effect=[TOO_MANY, {"status": "paid"}]
        ) as fetched, mock.patch(
            payments, side_effect=[TOO_MANY, {"items": [{"id": "pay_1", "status": "captured"}]}]
        ), mock.patch(
            "server.registration.api.mark_transaction_completed"
        ) as complete, mock.patch(
            "server.registration.api.apply_transaction"
        ):
            self.assertTrue(settle_if_paid(order))
        self.assertEqual(fetched.call_count, 2)
        self.assertEqual(order.payment_id, "pay_1")
        complete.assert_called_once_with(order)


class TestListingRetry(TestCase):
    def test_a_rate_limited_page_is_read_again(self) -> None:
        listing = "server.transaction.client.razorpay.CLIENT.payment.all"
        empty = {"count": 0, "items": []}
        page = {"count": 1, "items": [{"id": "pay_1"}]}
        with mock.patch(SLEEP), mock.patch(
            listing, side_effect=[TOO_MANY, page, TOO_MANY, empty]
        ) as listed:
            payments = razorpay_client.get_transactions()
        self.assertEqual(payments, [{"id": "pay_1"}])
        # A refused page is asked for again, not skipped.
        self.assertEqual([c.args[0]["skip"] for c in listed.call_args_list], [0, 0, 100, 100])
