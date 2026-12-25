# AGENTS.md — sample_repo

## Rules
- Never modify `tests/acceptance/**`; those are sealed by QA_Pre.
- Keep diffs under 50 lines.
- Run `pytest` before finishing.

## Architecture
- `src/sample/pager.py` — pagination helpers. Pure functions, no I/O.
