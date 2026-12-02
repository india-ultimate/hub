"""Turn a Cloudinary refusal in the Django admin into a message on the form."""

import logging
from collections.abc import Callable

import cloudinary.exceptions
from django.contrib import messages
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect

logger = logging.getLogger(__name__)


class AdminUploadErrorMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        return self.get_response(request)

    def process_exception(self, request: HttpRequest, exception: Exception) -> HttpResponse | None:
        if not (
            request.method == "POST"
            and request.path.startswith("/admin/")
            and isinstance(exception, cloudinary.exceptions.Error)
        ):
            return None
        logger.error("Cloudinary refused an admin upload", exc_info=exception)
        messages.error(request, "Couldn't upload the file, so nothing was saved. Try again.")
        return HttpResponseRedirect(request.get_full_path())
