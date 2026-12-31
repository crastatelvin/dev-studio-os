"""Rendering the role prompts (D-2.1).

Prompts are templates, not f-strings, so a role's instructions can be reviewed and
edited without touching Python, and so a missing context variable is a hard error
rather than the string ``None`` reaching a paid model.

``StrictUndefined`` is the important setting here. Jinja's default renders an
undefined variable as an empty string, which turns "the ticket body was not passed"
into a prompt that asks a model to work on nothing at all -- and the model answers
anyway. Failing loudly costs one retry; the silent variant costs a whole stage.
"""

from __future__ import annotations

import html
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError, select_autoescape
from studio_core.errors import StudioError

PROMPT_DIR: Final[Path] = Path(__file__).with_name("prompts")

# System prompts: the role's rules and the JSON shape it must emit.
ROLE_PROMPTS: Final[dict[str, str]] = {
    "architect": "architect.j2",
    "qa_pre": "qa_author.j2",
    "qa_post": "qa_verify.j2",
    "builder": "builder.j2",
    "reviewer": "reviewer.j2",
    "scribe": "scribe.j2",
}

# User turns: the per-ticket payload spliced in after the system prompt. Kept apart
# from ``ROLE_PROMPTS`` because the two have different lifetimes -- the rules are
# reviewed and versioned, the turn changes on every ticket -- and because sending the
# ticket inside the system prompt would blur what the model treats as instructions.
TURN_PROMPTS: Final[dict[str, str]] = {
    "architect": "architect_turn.j2",
}


class PromptError(StudioError):
    code = "studio.prompt"


@lru_cache(maxsize=1)
def _environment() -> Environment:
    if not PROMPT_DIR.is_dir():
        raise PromptError(f"prompt directory is missing: {PROMPT_DIR}")
    return Environment(
        loader=FileSystemLoader(str(PROMPT_DIR)),
        undefined=StrictUndefined,
        # Prompts are not HTML: escaping would mangle the JSON shapes they must emit.
        autoescape=select_autoescape(enabled_extensions=(), default=False),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def available() -> list[str]:
    """Template names on disk, so a test can prove the registry matches reality."""
    return sorted(p.name for p in PROMPT_DIR.glob("*.j2"))


def render(name: str, **context: Any) -> str:
    """Render one template by file name (``architect.j2``) or by role."""
    template_name = ROLE_PROMPTS.get(name, name)
    try:
        template = _environment().get_template(template_name)
        text = template.render(**context)
    except TemplateError as exc:
        raise PromptError(f"cannot render prompt {template_name!r}: {exc}") from exc
    if not text.strip():
        raise PromptError(f"prompt {template_name!r} rendered empty")
    return text


def render_turn(role: str, **context: Any) -> str:
    """Render the per-ticket user turn for ``role``."""
    try:
        name = TURN_PROMPTS[role]
    except KeyError as exc:
        raise PromptError(
            f"no turn template registered for role {role!r}; known roles: {sorted(TURN_PROMPTS)}"
        ) from exc
    return render(name, **context)


def render_for_role(role: str, **context: Any) -> str:
    """Render the prompt belonging to ``role``."""
    try:
        name = ROLE_PROMPTS[role]
    except KeyError as exc:
        raise PromptError(
            f"no prompt registered for role {role!r}; known roles: {sorted(ROLE_PROMPTS)}"
        ) from exc
    return render(name, **context)


def untrusted_block(tag: str, text: str) -> str:
    """Wrap attacker-influenced text in an escaped element boundary.

    A closing tag written into an issue body must not be able to end the fence early and
    become instructions outside it. Escaping the content inside a named element keeps the
    model's view of where untrusted data starts and ends unambiguous.
    """
    safe_tag = "".join(ch for ch in tag if ch.isalnum() or ch in "_-")
    if not safe_tag:
        raise PromptError(f"invalid untrusted block tag: {tag!r}")
    return f'<{safe_tag} untrusted="true">\n{html.escape(text or "")}\n</{safe_tag}>'


__all__ = [
    "PROMPT_DIR",
    "ROLE_PROMPTS",
    "TURN_PROMPTS",
    "PromptError",
    "available",
    "render",
    "render_for_role",
    "render_turn",
    "untrusted_block",
]
