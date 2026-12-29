"""The human gate: header parsing and its fail-closed default.

These target ``require_human_token`` directly. The API contract tests prove the route
calls it; these pin down what it accepts, because the interesting failures are all in the
parsing -- a scheme in the wrong case, a token with stray whitespace, an empty secret that
must not compare equal to an empty header.
"""

from __future__ import annotations

import pytest
from studio_api.deps import require_human_token
from studio_core.config import Settings, load_settings
from studio_core.errors import ForbiddenError

TOKEN = "s3cret-operator-token"


def _settings(token: str | None) -> Settings:
    return load_settings().model_copy(update={"human_token": token})


def _auth(value: str | None) -> None:
    require_human_token(_settings(TOKEN), value)


def test_correct_bearer_token_is_accepted() -> None:
    _auth(f"Bearer {TOKEN}")


def test_scheme_is_case_insensitive() -> None:
    """HTTP auth schemes are case-insensitive, so a lowercase client must work."""
    _auth(f"bearer {TOKEN}")


def test_surrounding_whitespace_is_tolerated() -> None:
    _auth(f"Bearer   {TOKEN}  ")


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        TOKEN,  # bare token, no scheme
        f"Basic {TOKEN}",  # right secret, wrong scheme
        "Bearer",  # scheme with no credential
        "Bearer wrong-token",
        f"Bearer {TOKEN}x",  # prefix of the real token must not pass
    ],
)
def test_bad_requests_are_refused(header: str | None) -> None:
    with pytest.raises(ForbiddenError):
        _auth(header)


def test_unset_secret_refuses_even_a_plausible_header() -> None:
    """ "No token configured" must mean "no human actions", not "no check".

    Failing open here would turn a forgotten environment variable into an
    unauthenticated approval endpoint, which is precisely the DS-01 hole this closes.
    """
    with pytest.raises(ForbiddenError, match="STUDIO_HUMAN_TOKEN"):
        require_human_token(_settings(None), f"Bearer {TOKEN}")


def test_empty_secret_does_not_match_an_empty_presentation() -> None:
    """``"" == ""`` is true; authorization must not be satisfied by two empty strings."""
    with pytest.raises(ForbiddenError, match="STUDIO_HUMAN_TOKEN"):
        require_human_token(_settings(""), "Bearer ")
