from typing import Any

import pytest
from django.test import TransactionTestCase
from seleniumbase.core import browser_launcher

_set_firefox_options = browser_launcher._set_firefox_options


def _with_bidi(*args: Any, **kwargs: Any) -> Any:
    options = _set_firefox_options(*args, **kwargs)
    options.web_socket_url = True
    return options


# SeleniumBase starts Firefox without BiDi, which slow_requests needs for
# preload scripts, and its --cap-string is read only for remote grids.
browser_launcher._set_firefox_options = _with_bidi


@pytest.fixture(autouse=True)
def _season_covers_today(request: pytest.FixtureRequest) -> None:
    """Migrations stop at 2026-27; later, give each DB test the season for today."""
    # test_season.py tests the gap itself; other tests have no database.
    if request.node.path.name != "test_season.py" and isinstance(
        request.instance, TransactionTestCase
    ):
        from server.tests.base import ensure_season_covers_today

        ensure_season_covers_today()
