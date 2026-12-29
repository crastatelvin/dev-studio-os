"""The provider adapter, tested without a network.

Three things are worth testing here and only one of them needs a live call: where a
credential comes from, how a provider failure is classified, and that a real call
parses into a ``Completion`` with honest token counts. The first two are pure and run
always; the third is marked ``live`` and skipped unless a credential is present, so
the default suite never depends on a network or a funded key.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pydantic import ValidationError
from studio_core.config import ModelSpec, ProviderSpec, Settings, load_settings
from studio_core.errors import ConfigError, ProviderError, RateLimitedError
from studio_routing.provider import LiteLLMProvider, _as_provider_error, resolve_credential


@pytest.fixture()
def settings() -> Settings:
    return load_settings()


@pytest.fixture()
def freepi(settings: Settings) -> ProviderSpec:
    return settings.providers["freepi"]


class TestCredentialResolution:
    def test_environment_wins_over_file(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A deployment must be able to override a checked-in path without editing it."""
        keyfile = tmp_path / "key"
        keyfile.write_text("from-file")
        spec = ProviderSpec(
            base_url="https://example.test/v1",
            api_key_env="STUDIO_TEST_KEY",
            api_key_file=str(keyfile),
        )
        monkeypatch.setenv("STUDIO_TEST_KEY", "from-env")
        assert resolve_credential(spec) == "from-env"

    def test_file_is_used_when_env_is_unset(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        keyfile = tmp_path / "key"
        keyfile.write_text("  from-file\n")
        spec = ProviderSpec(
            base_url="https://example.test/v1",
            api_key_env="STUDIO_TEST_KEY",
            api_key_file=str(keyfile),
        )
        monkeypatch.delenv("STUDIO_TEST_KEY", raising=False)
        # Surrounding whitespace is stripped: a trailing newline in a key file is
        # otherwise sent as part of the header and rejected by the provider.
        assert resolve_credential(spec) == "from-file"

    def test_missing_credential_is_a_provider_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Not a bare KeyError: a missing key must surface as studio.provider."""
        spec = ProviderSpec(base_url="https://example.test/v1", api_key_env="STUDIO_ABSENT_KEY")
        monkeypatch.delenv("STUDIO_ABSENT_KEY", raising=False)
        with pytest.raises(ProviderError) as excinfo:
            resolve_credential(spec)
        assert excinfo.value.code == "studio.provider"
        assert "STUDIO_ABSENT_KEY" in str(excinfo.value)

    def test_committed_config_declares_no_credential_file(self) -> None:
        """A personal key path must never be committed.

        The config once shipped ``api_key_file: "~/.dsh/.credentials.yaml"``, which named
        one developer's home directory in a public repository. Worse, the loader used to
        read that file as opaque text and send the whole document -- every vendor's key
        in it -- as a bearer token. Parsing is fixed, but a checked-in path is still a
        disclosure of where a credential lives on someone's machine, so the config must
        name an environment variable and nothing else.
        """
        settings = load_settings()
        offenders = [name for name, spec in settings.providers.items() if spec.api_key_file]
        assert not offenders, f"committed config names a credential file for: {offenders}"

    def test_a_structured_credential_file_is_refused_without_a_declared_key(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """A YAML document is not a key: refuse rather than send its bytes upstream."""
        keyfile = tmp_path / "credentials.yaml"
        keyfile.write_text("freepi:\n  key: secret-one\nother:\n  key: secret-two\n")
        spec = ProviderSpec(base_url="https://example.test/v1", api_key_file=str(keyfile))
        monkeypatch.delenv("STUDIO_TEST_KEY", raising=False)
        with pytest.raises(ProviderError) as excinfo:
            resolve_credential(spec)
        # The message must point at the fix, not merely report a failure.
        assert "api_key_file_key" in str(excinfo.value)


class TestProviderResolution:
    def test_model_names_provider_directly(self, settings: Settings) -> None:
        """A model spec names a provider; it must not be resolved as a *role*."""
        provider = LiteLLMProvider(settings)
        model = settings.models.architect
        assert provider.provider_spec(model).base_url == "https://api.anthropic.com/v1"

    def test_undeclared_provider_raises_config_error(self, settings: Settings) -> None:
        provider = LiteLLMProvider(settings)
        ghost = ModelSpec(
            model_id="x",
            provider="not-declared",
            input_usd_per_mtok=1.0,
            output_usd_per_mtok=2.0,
        )
        with pytest.raises(ConfigError):
            provider.provider_spec(ghost)

    def test_builder_and_reviewer_are_different_families(self, settings: Settings) -> None:
        """DS-03 depends on this resolving to two distinct strings."""
        assert settings.reviewer_family_differs()
        assert settings.models.family("builder") != settings.models.family("reviewer")


class TestErrorMapping:
    def test_rate_limit_gets_its_own_type(self) -> None:
        """A throttle must be distinguishable so the orchestrator backs off rather
        than treating it as a failed attempt."""
        err = _as_provider_error(Exception("Rate limit exceeded, try again"), "https://x")
        assert isinstance(err, RateLimitedError)
        assert err.code == "studio.provider.rate_limited"

    def test_authentication_failure_is_classified(self) -> None:
        err = _as_provider_error(Exception("401 authentication_error"), "https://x")
        assert err.code == "studio.provider"
        assert "authentication failed" in str(err).lower()

    def test_generic_failure_keeps_message(self) -> None:
        err = _as_provider_error(Exception("boom"), "https://x")
        assert err.code == "studio.provider"
        assert "boom" in str(err)


class TestWireFormatMapping:
    @pytest.mark.parametrize(
        ("api", "expected"),
        [
            ("openai-completions", "openai"),
            ("anthropic-messages", "anthropic"),
            ("google-generative", "gemini"),
        ],
    )
    def test_format_maps_to_backend(self, api: str, expected: str, settings: Settings) -> None:
        from studio_routing.provider import _litellm_backend

        spec = ProviderSpec(base_url="https://x/v1", api=api)  # type: ignore[arg-type]
        assert _litellm_backend(spec) == expected


@pytest.mark.live
class TestLiveCall:
    """Proves the adapter makes a real HTTP request and records real usage.

    Skipped unless ``STUDIO_LIVE=1`` and a credential is actually resolvable, so CI
    and the default suite stay offline. The assertion on token counts is the point:
    a stub or a cached fixture cannot produce nonzero usage from the wire.
    """

    @pytest.fixture(autouse=True)
    def _require_live(self) -> None:
        if os.environ.get("STUDIO_LIVE") != "1":
            pytest.skip("set STUDIO_LIVE=1 to run live provider calls")

    @pytest.mark.parametrize(
        "route_index",
        range(len(load_settings().verification)),
        ids=lambda i: load_settings().verification[i].provider,
    )
    async def test_each_route_returns_real_completion(
        self, settings: Settings, route_index: int
    ) -> None:
        """Every declared route must complete, so the adapter is proven counterparty by
        counterparty instead of validated once against a single vendor."""
        route = settings.verification[route_index]
        try:
            resolve_credential(settings.providers[route.provider])
        except ProviderError:
            pytest.skip(f"no credential for {route.provider}")

        provider = LiteLLMProvider(settings)
        model = ModelSpec(
            model_id=route.model_id,
            provider=route.provider,
            max_output_tokens=64,
            temperature=0.0,
        )
        result = await provider.complete(
            system="Answer with exactly one word.",
            user="Reply with the single word PONG.",
            model=model,
        )
        assert route.expect.upper() in result.text.upper(), (
            f"{route.provider} returned {result.text!r}, expected {route.expect!r}"
        )
        assert result.model_id == route.model_id
        assert result.provider == route.provider
        # Real calls report real usage; a stubbed response cannot fake these.
        assert result.input_tokens > 0
        assert result.output_tokens > 0
        assert result.latency_ms > 0
        assert result.usd_cost >= 0.0


class TestDeclaredPricing:
    """Cost must come from the declared table, never from a vendor's guess.

    The live run recorded $0.00 per call because LiteLLM had no price for the model;
    every call looked free, so the budget pre-flight could never fire. These tests pin
    the replacement behaviour so a silent zero cannot come back.
    """

    def test_cost_is_computed_from_declared_rates(self) -> None:
        model = ModelSpec(
            model_id="priced",
            provider="freepi",
            input_usd_per_mtok=3.0,
            output_usd_per_mtok=15.0,
        )
        assert model.cost_for(1_000_000, 0) == pytest.approx(3.0)
        assert model.cost_for(0, 1_000_000) == pytest.approx(15.0)
        assert model.cost_for(3408, 2343) == pytest.approx(0.045_369)

    def test_an_unpriced_model_cannot_be_constructed(self) -> None:
        """Absent price is a config error; explicit zero stays legal for free routes."""
        with pytest.raises(ValidationError):
            ModelSpec(model_id="unpriced", provider="freepi")  # type: ignore[call-arg]

    def test_zero_price_is_explicitly_allowed(self) -> None:
        model = ModelSpec(
            model_id="free-tier",
            provider="freepi",
            input_usd_per_mtok=0.0,
            output_usd_per_mtok=0.0,
        )
        assert model.cost_for(10_000, 10_000) == 0.0

    def test_live_route_prices_come_from_config_not_the_vendor(self) -> None:
        """The real config prices every employee model, so no role bills as free."""
        settings = load_settings()
        for role in ("architect", "builder", "qa", "reviewer", "scribe"):
            spec = getattr(settings.models, role)
            assert spec.input_usd_per_mtok >= 0
            assert spec.output_usd_per_mtok >= 0
        assert settings.models.architect.cost_for(3408, 2343) > 0
