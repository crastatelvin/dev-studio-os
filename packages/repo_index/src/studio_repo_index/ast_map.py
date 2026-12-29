"""Tree-sitter AST Repo Map — compact ranked symbol map for Architect context.

Extracts classes, functions, signatures, and imports from a repository using
tree-sitter, capped to a configurable token budget. Also loads and caches
``AGENTS.md`` / ``CLAUDE.md`` / ``docs/adr/*.md`` as a stable system prefix.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript
from tree_sitter import Language, Parser, Query, QueryCursor

_PY_LANGUAGE = Language(tspython.language())
_TS_LANGUAGE = Language(tstypescript.language_typescript())
_TSX_LANGUAGE = Language(tstypescript.language_tsx())

_SUPPORTED_SUFFIXES = {
    ".py": _PY_LANGUAGE,
    ".ts": _TS_LANGUAGE,
    ".tsx": _TSX_LANGUAGE,
    ".js": _TS_LANGUAGE,
    ".jsx": _TSX_LANGUAGE,
}

# Simple token estimator: ~4 chars per token.
_CHARS_PER_TOKEN = 4


@dataclass(frozen=True, slots=True)
class Symbol:
    """A single extracted symbol from the AST."""

    name: str
    kind: str  # "class", "function", "method", "import"
    signature: str
    file: str
    line: int


@dataclass(slots=True)
class RepoMap:
    """Compact ranked symbol map for a repository."""

    symbols: list[Symbol] = field(default_factory=list)
    context_files: list[str] = field(default_factory=list)
    token_estimate: int = 0

    def render(self) -> str:
        """Render the map as a text string."""
        lines: list[str] = []
        if self.context_files:
            lines.append("# Context Files")
            for cf in self.context_files:
                lines.append(f"- {cf}")
            lines.append("")
        lines.append("# Symbol Map")
        for sym in self.symbols:
            lines.append(f"{sym.file}:{sym.line} {sym.kind} {sym.name} {sym.signature}")
        return "\n".join(lines)


@dataclass(slots=True)
class RepoIndexer:
    """Indexes a repository into a compact symbol map."""

    root: Path
    token_budget: int = 2000
    _cache: dict[str, Any] = field(default_factory=dict)

    def _get_parser(self, language: Language) -> Parser:
        return Parser(language)

    def _extract_python_symbols(self, source: bytes, rel_path: str) -> list[Symbol]:
        parser = Parser(_PY_LANGUAGE)
        tree = parser.parse(source)
        symbols: list[Symbol] = []

        # Query for function and class definitions.
        query = Query(
            _PY_LANGUAGE,
            """
            (function_definition name: (identifier) @name) @func
            (class_definition name: (identifier) @name) @cls
            (import_statement) @imp
            (import_from_statement) @imp
        """,
        )
        cursor = QueryCursor(query)
        captures = cursor.captures(tree.root_node)

        for node in captures.get("func", []):
            name_node = node.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                # Extract signature (first line of def).
                first_line = (
                    source[node.start_byte : node.end_byte]
                    .decode("utf-8", errors="replace")
                    .split("\n")[0]
                )
                symbols.append(
                    Symbol(
                        name=name,
                        kind="function",
                        signature=first_line.strip(),
                        file=rel_path,
                        line=node.start_point[0] + 1,
                    )
                )

        for node in captures.get("cls", []):
            name_node = node.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                first_line = (
                    source[node.start_byte : node.end_byte]
                    .decode("utf-8", errors="replace")
                    .split("\n")[0]
                )
                symbols.append(
                    Symbol(
                        name=name,
                        kind="class",
                        signature=first_line.strip(),
                        file=rel_path,
                        line=node.start_point[0] + 1,
                    )
                )

        for node in captures.get("imp", []):
            text = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip()
            symbols.append(
                Symbol(
                    name=text.split()[1] if len(text.split()) > 1 else text,
                    kind="import",
                    signature=text,
                    file=rel_path,
                    line=node.start_point[0] + 1,
                )
            )

        return symbols

    def _extract_ts_symbols(self, source: bytes, rel_path: str, language: Language) -> list[Symbol]:
        parser = Parser(language)
        tree = parser.parse(source)
        symbols: list[Symbol] = []

        query = Query(
            language,
            """
            (function_declaration name: (identifier) @name) @func
            (class_declaration name: (type_identifier) @name) @cls
            (method_definition name: (property_identifier) @name) @method
            (import_statement) @imp
        """,
        )
        cursor = QueryCursor(query)
        captures = cursor.captures(tree.root_node)

        for node in captures.get("func", []):
            name_node = node.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                first_line = (
                    source[node.start_byte : node.end_byte]
                    .decode("utf-8", errors="replace")
                    .split("\n")[0]
                )
                symbols.append(
                    Symbol(
                        name=name,
                        kind="function",
                        signature=first_line.strip(),
                        file=rel_path,
                        line=node.start_point[0] + 1,
                    )
                )

        for node in captures.get("cls", []):
            name_node = node.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                first_line = (
                    source[node.start_byte : node.end_byte]
                    .decode("utf-8", errors="replace")
                    .split("\n")[0]
                )
                symbols.append(
                    Symbol(
                        name=name,
                        kind="class",
                        signature=first_line.strip(),
                        file=rel_path,
                        line=node.start_point[0] + 1,
                    )
                )

        for node in captures.get("method", []):
            name_node = node.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                first_line = (
                    source[node.start_byte : node.end_byte]
                    .decode("utf-8", errors="replace")
                    .split("\n")[0]
                )
                symbols.append(
                    Symbol(
                        name=name,
                        kind="method",
                        signature=first_line.strip(),
                        file=rel_path,
                        line=node.start_point[0] + 1,
                    )
                )

        for node in captures.get("imp", []):
            text = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip()
            symbols.append(
                Symbol(
                    name=text.split()[-1] if text.split() else text,
                    kind="import",
                    signature=text,
                    file=rel_path,
                    line=node.start_point[0] + 1,
                )
            )

        return symbols

    def _load_context_files(self) -> list[str]:
        """Load AGENTS.md / CLAUDE.md / docs/adr/*.md content."""
        context: list[str] = []
        for name in ("AGENTS.md", "CLAUDE.md"):
            p = self.root / name
            if p.is_file():
                context.append(f"--- {name} ---\n{p.read_text(encoding='utf-8', errors='replace')}")
        adr_dir = self.root / "docs" / "adr"
        if adr_dir.is_dir():
            for adr in sorted(adr_dir.glob("*.md")):
                rel = adr.relative_to(self.root)
                content = adr.read_text(encoding="utf-8", errors="replace")
                context.append(f"--- {rel} ---\n{content}")
        return context

    def index(self) -> RepoMap:
        """Build the repo map, capped to token_budget."""
        symbols: list[Symbol] = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix not in _SUPPORTED_SUFFIXES:
                continue
            # Skip hidden dirs and common non-source dirs.
            parts = path.relative_to(self.root).parts
            if any(
                p.startswith(".") or p in ("node_modules", "__pycache__", ".git", "venv", ".venv")
                for p in parts
            ):
                continue
            rel = str(path.relative_to(self.root))
            try:
                source = path.read_bytes()
            except OSError:
                continue
            language = _SUPPORTED_SUFFIXES[suffix]
            if language == _PY_LANGUAGE:
                symbols.extend(self._extract_python_symbols(source, rel))
            else:
                symbols.extend(self._extract_ts_symbols(source, rel, language))

        # Sort symbols by file then line for determinism.
        symbols.sort(key=lambda s: (s.file, s.line))

        # Cap to token budget.
        self.token_budget * _CHARS_PER_TOKEN
        selected: list[Symbol] = []
        used = 0
        for sym in symbols:
            est = len(sym.signature) // _CHARS_PER_TOKEN + 1
            if used + est > self.token_budget:
                break
            selected.append(sym)
            used += est

        context_files = self._load_context_files()
        # Include context files in token estimate.
        ctx_chars = sum(len(c) for c in context_files)
        token_estimate = used + (ctx_chars // _CHARS_PER_TOKEN)

        return RepoMap(
            symbols=selected,
            context_files=context_files,
            token_estimate=token_estimate,
        )


def build_repo_map(root: Path, token_budget: int = 2000) -> RepoMap:
    """Convenience function to build a repo map."""
    indexer = RepoIndexer(root=Path(root), token_budget=token_budget)
    return indexer.index()


def compute_repo_hash(root: Path) -> str:
    """Compute a deterministic hash of the repo's source files."""
    h = hashlib.sha256()
    for path in sorted(Path(root).rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix not in _SUPPORTED_SUFFIXES:
            continue
        parts = path.relative_to(root).parts
        if any(
            p.startswith(".") or p in ("node_modules", "__pycache__", ".git", "venv", ".venv")
            for p in parts
        ):
            continue
        h.update(str(path.relative_to(root)).encode())
        h.update(path.read_bytes())
    return h.hexdigest()


__all__ = [
    "RepoIndexer",
    "RepoMap",
    "Symbol",
    "build_repo_map",
    "compute_repo_hash",
]
