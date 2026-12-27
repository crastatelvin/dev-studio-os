"""Talking to whatever inference provider a role is configured against.

Providers are configuration (``Settings.providers``), not code: a new vendor with an
existing wire format is a config entry, and only a genuinely new protocol needs work
here. LiteLLM supplies the wire-format translations, so this module's job is the
policy around the call -- where the key comes from, what a call is allowed to cost,
and what gets recorded -- rather than HTTP plumbing for each vendor.

No credential is ever read from configuration. It is resolved at call time from the
environment variable or file the provider entry names, so a committed config file
stays safe and a leaked config cannot leak a key.
"""

from __future__ import annotations

import dataclasses
import os
import time
from pathlib import Path
from typing import Any, Protocol

from studio_core.config import ModelSpec, ProviderSpec, Settings
from studio_core.errors import ConfigError, ProviderError, RateLimitedError


@dataclasses.dataclass(frozen=True, slots=True)
class Completion:
    """One model response plus what it cost, in the units the ledger records."""

    text: str
    model_id: str
    provider: str
    input_tokens: int
    output_tokens: int
    usd_cost: float
    latency_ms: int
    raw: dict[str, Any] = dataclasses.field(default_factory=dict)


class Provider(Protocol):
    """The one thing an employee needs from a model."""

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model: ModelSpec,
        max_usd: float | None = None,
    ) -> Completion: ...


def resolve_credential(spec: ProviderSpec) -> str:
    """Read the provider's key from wherever its config entry says it lives.

    Environment wins over file: a deployment overrides a checked-in path without
    editing it. A missing credential is reported as a provider error rather than a
    bare KeyError, so it surfaces as ``studio.provider`` at the API boundary.
    """
    if spec.api_key_env:
        value = os.environ.get(spec.api_key_env)
        if value:
            return value.strip()
    if spec.api_key_file:
        path = Path(spec.api_key_file).expanduser()
        if path.exists():
            text = path.read_text().strip()
            if text:
                return text
    missing = spec.api_key_env or spec.api_key_file or "(no source configured)"
    raise ProviderError(
        f"no credential for provider {spec.base_url!r}: set {missing}",
        base_url=spec.base_url,
    )


class LiteLLMProvider:
    """Calls a provider through LiteLLM using an explicit base URL and key.

    ``base_url`` is always passed explicitly. Relying on LiteLLM's own provider
    inference would make the call depend on model-name prefixes, which is exactly the
    coupling this indirection exists to remove.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model: ModelSpec,
        max_usd: float | None = None,
    ) -> Completion:
        import litellm

        spec = self.provider_spec(model)
        api_key = resolve_credential(spec)
        started = time.monotonic()
        try:
            response = await litellm.acompletion(
                model=model.model_id,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=model.temperature,
                max_tokens=model.max_output_tokens,
                api_base=spec.base_url,
                api_key=api_key,
                custom_llm_provider=_litellm_backend(spec),
            )
        except Exception as exc:  # noqa: BLE001 - re-raised as a typed provider error
            raise _as_provider_error(exc, spec.base_url) from exc

        latency_ms = int((time.monotonic() - started) * 1000)
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        text = _extract_text(response)
        cost = _cost_of(prompt_tokens, completion_tokens, model)

        if max_usd is not None and cost > max_usd:
            # The call already happened, so this is a report, not a veto; the caller
            # decides whether the overspend ends the stage. Recording it is the point.
            raise ProviderError(
                f"completion cost ${cost:.4f} exceeded the ${max_usd:.4f} allowance "
                f"for {model.model_id}",
                base_url=spec.base_url,
            )

        return Completion(
            text=text,
            model_id=model.model_id,
            provider=model.provider,
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            usd_cost=cost,
            latency_ms=latency_ms,
            raw=_as_dict(response),
        )

    def provider_spec(self, model: ModelSpec) -> ProviderSpec:
        """Resolve the provider entry a model names.

        Looks up ``model.provider`` directly rather than going through
        ``Settings.provider_for``, which takes a *role*; a model spec names a
        provider, and conflating the two would silently resolve the wrong entry.
        """
        try:
            return self.settings.providers[model.provider]
        except KeyError as exc:
            raise ConfigError(
                f"model {model.model_id!r} names provider {model.provider!r}, "
                "which is not declared under providers"
            ) from exc


def _litellm_backend(spec: ProviderSpec) -> str:
    """Map our wire format onto LiteLLM's provider namespace."""
    return {
        "openai-completions": "openai",
        "anthropic-messages": "anthropic",
        "google-generative": "gemini",
    }.get(spec.api, "openai")


def _extract_text(response: Any) -> str:
    """Pull the assistant text out, tolerating both dict and object shapes."""
    choices = (
        response.get("choices")
        if isinstance(response, dict)
        else getattr(response, "choices", None)
    )
    if not choices:
        return ""
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else getattr(first, "message", None)
    if message is None:
        return ""
    content = (
        message.get("content") if isinstance(message, dict) else getattr(message, "content", None)
    )
    return content or ""


def _as_dict(response: Any) -> dict[str, Any]:
    for attr in ("model_dump", "dict", "to_dict"):
        fn = getattr(response, attr, None)
        if callable(fn):
            try:
                result = fn()
                if isinstance(result, dict):
                    return result
            except Exception:  # noqa: BLE001, S110 - best effort only
                pass
    return {}


def _cost_of(tokens_in: int, tokens_out: int, model: ModelSpec) -> float:
    """Dollar cost from the *declared* price table.

    Deliberately not LiteLLM's ``completion_cost``. Its price table does not know every
    model -- it returned 0.0 for the model used in the live run -- and a silent zero
    disables budget enforcement entirely: every call records as free, so the pre-flight
    check can never fire. The declared table is authoritative because it is the same
    number an operator would use to reason about spend.
    """
    return model.cost_for(tokens_in, tokens_out)


def _status_code_of(exc: Exception) -> int | None:
    """Best-effort HTTP status from a transport or SDK exception.

    Checked before any message matching because a throttle's own text is often just
    "429 Too Many Requests" -- no "rate", no "limit" -- so message sniffing alone lets
    a real throttle through as a generic failure and it is never retried.
    """
    for attr in ("status_code", "http_status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if isinstance(status, int):
        return status
    return None


def _as_provider_error(exc: Exception, base_url: str) -> ProviderError:
    """Translate a transport/provider failure into our typed errors.

    Rate limits get their own type so the orchestrator can back off rather than
    treat a throttle as a real failure and burn an attempt.
    """
    text = str(exc)
    lowered = text.lower()
    status = _status_code_of(exc)

    if status == 429 or ("rate" in lowered and "limit" in lowered):
        return RateLimitedError(text, base_url=base_url, status=status)
    if status == 402 or "insufficient credits" in lowered or "payment_required" in lowered:
        # The provider's account is out of money: retrying cannot fix it and the code
        # is correct, so name it distinctly rather than as a generic failure.
        return ProviderError(
            f"provider account out of credit at {base_url}: {text}", base_url=base_url
        )
    if status in (401, 403) or "authentication" in lowered or "invalid api key" in lowered:
        return ProviderError(f"authentication failed for {base_url}: {text}", base_url=base_url)
    if status == 410:
        return ProviderError(
            f"model retired at {base_url} (410 Gone); the configured model id is dead: {text}",
            base_url=base_url,
        )
    return ProviderError(text, base_url=base_url)


__all__ = ["Completion", "LiteLLMProvider", "Provider", "resolve_credential"]
