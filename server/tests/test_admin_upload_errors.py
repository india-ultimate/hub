import io
from typing import Any
from unittest import mock

import cloudinary.exceptions
from django.contrib import messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from server.admin_upload_errors import AdminUploadErrorMiddleware
from server.core.models import Team
from server.tests.test_subscription_admin import staff_user

STORAGES = {
    "default": {"BACKEND": "server.storage.cloudinary.CloudinaryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=STORAGES, CLOUDINARY_API_SECRET="secret")  # noqa: S106
class TestAdminUploadErrors(TestCase):
    def setUp(self) -> None:
        self.team = Team.objects.create(name="Kites", slug="kites")
        user = self.user = staff_user("staff@example.com", everything=True)
        user.is_superuser = True
        user.save()
        self.client.force_login(user)
        self.url = reverse("admin:server_team_change", args=[self.team.pk])

    def post(self) -> Any:
        form = self.client.get(self.url).context["adminform"].form
        data = {name: form[name].value() for name in form.fields if form[name].value() is not None}
        data["admins"] = [self.user.pk]
        buffer = io.BytesIO()
        Image.new("RGB", (4, 4)).save(buffer, "PNG")
        data["image"] = SimpleUploadedFile("a.png", buffer.getvalue(), "image/png")
        return self.client.post(self.url, data, follow=True)

    def test_a_refused_upload_shows_the_form_with_an_error(self) -> None:
        with (
            mock.patch("cloudinary.uploader.upload", side_effect=cloudinary.exceptions.Error("x")),
            self.assertLogs("server.admin_upload_errors", "ERROR"),
        ):
            response = self.post()
        self.assertEqual(200, response.status_code)
        self.assertEqual([(self.url, 302)], response.redirect_chain)
        self.assertEqual(
            ["Couldn't upload the file, so nothing was saved. Try again."],
            [m.message for m in messages.get_messages(response.wsgi_request)],
        )

    def test_other_errors_still_raise(self) -> None:
        self.client.raise_request_exception = True
        with (
            mock.patch("cloudinary.uploader.upload", side_effect=RuntimeError("boom")),
            self.assertRaises(RuntimeError),
        ):
            self.post()

    def test_an_error_outside_the_admin_is_untouched(self) -> None:
        request = RequestFactory().post("/api/teams")
        middleware = AdminUploadErrorMiddleware(mock.Mock())
        self.assertIsNone(middleware.process_exception(request, cloudinary.exceptions.Error("x")))

    def test_a_page_that_fails_to_load_is_not_redirected_to_itself(self) -> None:
        request = RequestFactory().get(self.url)
        middleware = AdminUploadErrorMiddleware(mock.Mock())
        self.assertIsNone(middleware.process_exception(request, cloudinary.exceptions.Error("x")))
