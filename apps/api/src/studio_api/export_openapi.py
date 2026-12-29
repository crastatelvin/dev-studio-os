"""Write the OpenAPI document to disk.

``make codegen`` called ``python -m studio_api.export_openapi``, but no such module
existed: the target failed with ``No module named 'studio_api.export_openapi'``, and the
documented "regenerate the API contract" step had apparently never run. Keeping a target
that cannot succeed is worse than not having it, because a build that silently skips
codegen looks the same as one where the output was already current.

The document is derived from the live app, so a handler whose signature drifts from the
published contract shows up as a diff in the committed JSON rather than as a UI bug.
"""

from __future__ import annotations

import json
from pathlib import Path

from studio_api.app import create_app

#: Committed so a contract change is reviewable in the diff. Relative to the repo root.
DEFAULT_OUTPUT = Path("apps/api/openapi.json")


def render() -> str:
    """The OpenAPI document as stable, newline-terminated JSON."""
    # ``sort_keys`` keeps the file diff-friendly: key order comes from dict insertion
    # order otherwise, so an unrelated edit would churn the whole document.
    return json.dumps(create_app().openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write(path: str | Path = DEFAULT_OUTPUT) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Written whole, not appended to: a half-written schema is invalid JSON, and a
    # consumer that reads it during a rebuild gets a confusing parse error.
    target.write_text(render(), encoding="utf-8")
    return target


def main() -> None:
    target = write()
    print(f"wrote {target}")


if __name__ == "__main__":
    main()
