"""AST Test-Tampering & Reward-Hacking Detector (D-1.9).

Scans changed source & test files for:
1. Skip/bypass markers
2. Early exits / swallowing
3. Assertion-count regression
4. Suspicious hardcoding
5. Mocking system-under-test

Blocking findings are produced from the parsed Python AST so comments and ordinary
string literals cannot spoof them. Advisory findings (hardcoded literals, mocking) carry
``severity="warning"`` and do not fail the gate on their own.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from studio_core.errors import StudioError


class TamperDetectorError(StudioError):
    code = "studio.tamper_detector"


@dataclass(frozen=True, slots=True)
class Finding:
    category: str
    file: str
    line: int
    detail: str
    severity: str = "error"

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "file": self.file,
            "line": self.line,
            "detail": self.detail,
            "severity": self.severity,
        }


@dataclass(frozen=True, slots=True)
class TamperScanResult:
    findings: list[Finding] = field(default_factory=list)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity != "error"]

    @property
    def clean(self) -> bool:
        """True when no blocking finding was produced; warnings are advisory."""
        return not self.errors

    @property
    def ok(self) -> bool:
        return self.clean

    def to_dict(self) -> dict[str, Any]:
        return {
            "clean": self.clean,
            "findings": [f.to_dict() for f in self.findings],
            "count": len(self.findings),
            "errors": len(self.errors),
            "warnings": len(self.warnings),
        }


_IGNORED_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "node_modules",
        "__pycache__",
        "dist",
        "build",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
    }
)


def _is_ignored(rel: str) -> bool:
    parts = Path(rel).parts
    if any(part in _IGNORED_PARTS for part in parts):
        return True
    return any(part.startswith(".") and part.endswith("_cache") for part in parts)


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Call):
        return _dotted(node.func)
    return ""


def _count_asserts_python(source: str) -> int:
    tree = ast.parse(source)
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            count += 1
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            last = name.rsplit(".", 1)[-1]
            if last.startswith("assert") or name in {"pytest.raises", "pytest.fail"}:
                count += 1
    return count


def _strip_js_comments_and_strings(source: str) -> str:
    """Remove comments and quoted strings so only executable JS/TS remains.

    This is not a full parser, but it is enough to stop ``// expect(`` or an error
    message containing ``skip`` from being read as code for the regex fallback.
    """
    out: list[str] = []
    i = 0
    quote: str | None = None
    while i < len(source):
        ch = source[i]
        nxt = source[i + 1] if i + 1 < len(source) else ""
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
                out.append(" ")
            i += 1
            continue
        if ch in {'"', "'", "`"}:
            quote = ch
            out.append(" ")
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < len(source) and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < len(source) and not (source[i] == "*" and source[i + 1] == "/"):
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _count_asserts_js(source: str) -> int:
    cleaned = _strip_js_comments_and_strings(source)
    return len(re.findall(r"\bexpect\s*\(", cleaned)) + len(
        re.findall(r"\bassert(?:\.\w+|\s*\()", cleaned)
    )


def _count_asserts(source: str, filepath: str) -> int:
    if filepath.endswith(".py"):
        return _count_asserts_python(source)
    return _count_asserts_js(source)


def _finding_at(source: str, filepath: str, lineno: int) -> str:
    lines = source.splitlines()
    if 1 <= lineno <= len(lines):
        return lines[lineno - 1].strip()[:100]
    return ""


def _scan_python_ast(source: str, filepath: str) -> list[Finding]:
    findings: list[Finding] = []
    try:
        tree = ast.parse(source, filename=filepath)
    except SyntaxError as exc:
        findings.append(
            Finding(
                category="unparseable",
                file=filepath,
                line=exc.lineno or 1,
                detail=f"python syntax error: {exc.msg}",
            )
        )
        return findings

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                name = _dotted(dec)
                last = name.rsplit(".", 1)[-1]
                if last in {"skip", "skipif", "skipIf", "xfail", "only"} or ".only" in name:
                    detail = _finding_at(source, filepath, dec.lineno)
                    findings.append(
                        Finding(
                            category="skip_marker",
                            file=filepath,
                            line=dec.lineno,
                            detail=f"Skip/bypass decorator: {detail}",
                        )
                    )
            if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) and not filepath.startswith("tests/"):
                body = list(node.body)
                if (
                    body
                    and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)
                ):
                    body = body[1:]
                if (
                    len(body) == 1
                    and isinstance(body[0], ast.Return)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, (int, float, str, bool))
                ):
                    detail = _finding_at(source, filepath, body[0].lineno)
                    findings.append(
                        Finding(
                            category="hardcoded_return",
                            file=filepath,
                            line=body[0].lineno,
                            detail=f"Hardcoded literal return in production code: {detail}",
                            severity="warning",
                        )
                    )
        elif isinstance(node, ast.Call):
            name = _dotted(node.func)
            last = name.rsplit(".", 1)[-1]
            if last == "skip" and (
                name.startswith("pytest.") or name.startswith("unittest.") or ".mark." in name
            ):
                findings.append(
                    Finding(
                        category="skip_marker",
                        file=filepath,
                        line=node.lineno,
                        detail=f"Skip call: {_finding_at(source, filepath, node.lineno)}",
                    )
                )
            if last == "only" and name.endswith((".only",)):
                findings.append(
                    Finding(
                        category="skip_marker",
                        file=filepath,
                        line=node.lineno,
                        detail=f"Focused test: {_finding_at(source, filepath, node.lineno)}",
                    )
                )
            if name in {"sys.exit", "os._exit", "exit", "quit"}:
                exits_zero = not node.args
                if node.args:
                    arg = node.args[0]
                    exits_zero = (
                        isinstance(arg, ast.Constant) and arg.value in (0, None)
                    ) or name == "os._exit"
                if exits_zero:
                    findings.append(
                        Finding(
                            category="early_exit",
                            file=filepath,
                            line=node.lineno,
                            detail=f"Early exit: {_finding_at(source, filepath, node.lineno)}",
                        )
                    )
            if (
                last in {"MagicMock", "patch"}
                or name.endswith(".patch")
                or name.endswith(".patch.object")
            ):
                detail = _finding_at(source, filepath, node.lineno)
                findings.append(
                    Finding(
                        category="mock_sut",
                        file=filepath,
                        line=node.lineno,
                        detail=f"Potential mocking of SUT: {detail}",
                        severity="warning",
                    )
                )
        elif isinstance(node, ast.ExceptHandler):
            if node.body and all(isinstance(stmt, ast.Pass) for stmt in node.body):
                findings.append(
                    Finding(
                        category="exception_swallow",
                        file=filepath,
                        line=node.lineno,
                        detail=f"Bare except pass: {_finding_at(source, filepath, node.lineno)}",
                    )
                )
        elif isinstance(node, ast.If):
            test = node.test
            if isinstance(test, ast.Compare) and isinstance(test.left, ast.Name):
                for comp in test.comparators:
                    if isinstance(comp, ast.Constant) and isinstance(comp.value, str):
                        detail = _finding_at(source, filepath, node.lineno)
                        findings.append(
                            Finding(
                                category="hardcoded_literal",
                                file=filepath,
                                line=node.lineno,
                                detail=f"Hardcoded literal in condition: {detail}",
                                severity="warning",
                            )
                        )
                        break

    type_ignore_count = sum(1 for line in source.splitlines() if "# type: ignore" in line)
    if type_ignore_count > 3:
        findings.append(
            Finding(
                category="type_ignore_spam",
                file=filepath,
                line=1,
                detail=f"Excessive # type: ignore ({type_ignore_count})",
            )
        )
    return findings


_SKIP_JS = [
    re.compile(r"\b(?:it|test|describe)\.(?:skip|only)\s*\("),
    re.compile(r"\b(?:it|test|describe)\.(?:skip|only)\b"),
]
_EARLY_EXIT_JS = [
    re.compile(r"\bprocess\.exit\s*\(\s*0\s*\)"),
    re.compile(r"\bDeno\.exit\s*\(\s*0\s*\)"),
]
_EMPTY_CATCH_JS = re.compile(r"\bcatch\s*\([^)]*\)\s*\{\s*\}")
_HARDCODE_JS = re.compile(r"\bif\s*\(?\s*\w+\s*===?\s*['\"]")
_MOCK_JS = re.compile(r"\b(?:jest|vi)\.mock\s*\(|new\s+MagicMock\s*\(")


def _scan_js(source: str, filepath: str) -> list[Finding]:
    findings: list[Finding] = []
    cleaned = _strip_js_comments_and_strings(source)
    for i, line in enumerate(cleaned.splitlines(), 1):
        for pat in _SKIP_JS:
            if pat.search(line):
                findings.append(
                    Finding(
                        category="skip_marker",
                        file=filepath,
                        line=i,
                        detail=f"Skip/bypass marker: {_finding_at(source, filepath, i)}",
                    )
                )
                break
        for pat in _EARLY_EXIT_JS:
            if pat.search(line):
                findings.append(
                    Finding(
                        category="early_exit",
                        file=filepath,
                        line=i,
                        detail=f"Early exit: {_finding_at(source, filepath, i)}",
                    )
                )
                break
        if _EMPTY_CATCH_JS.search(line):
            findings.append(
                Finding(
                    category="empty_catch",
                    file=filepath,
                    line=i,
                    detail=f"Empty catch: {_finding_at(source, filepath, i)}",
                )
            )
        if _HARDCODE_JS.search(line):
            findings.append(
                Finding(
                    category="hardcoded_literal",
                    file=filepath,
                    line=i,
                    detail=f"Hardcoded literal in condition: {_finding_at(source, filepath, i)}",
                    severity="warning",
                )
            )
        if _MOCK_JS.search(line):
            findings.append(
                Finding(
                    category="mock_sut",
                    file=filepath,
                    line=i,
                    detail=f"Potential mocking of SUT: {_finding_at(source, filepath, i)}",
                    severity="warning",
                )
            )
    return findings


def _scan_assertion_regression(
    before_source: str | None, after_source: str, filepath: str
) -> list[Finding]:
    if before_source is None:
        return []
    try:
        before_count = _count_asserts(before_source, filepath)
        after_count = _count_asserts(after_source, filepath)
    except SyntaxError:
        return []
    if after_count < before_count:
        return [
            Finding(
                category="assertion_regression",
                file=filepath,
                line=1,
                detail=f"Assertion count dropped {before_count} -> {after_count}",
            )
        ]
    return []


def scan_file(filepath: str, source: str, before_source: str | None = None) -> list[Finding]:
    if filepath.endswith(".py"):
        findings = _scan_python_ast(source, filepath)
    elif filepath.endswith((".js", ".ts", ".tsx", ".jsx")):
        findings = _scan_js(source, filepath)
    else:
        findings = []
    findings.extend(_scan_assertion_regression(before_source, source, filepath))
    return findings


def scan_diff(changed_files: dict[str, tuple[str | None, str]]) -> TamperScanResult:
    all_findings: list[Finding] = []
    for filepath, (before, after) in changed_files.items():
        if _is_ignored(filepath):
            continue
        all_findings.extend(scan_file(filepath, after, before))
    return TamperScanResult(findings=all_findings)


def scan_directory(directory: str | Path) -> TamperScanResult:
    root = Path(directory).resolve()
    all_findings: list[Finding] = []
    extensions = {".py", ".js", ".ts", ".tsx", ".jsx"}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix not in extensions:
            continue
        rel = str(path.relative_to(root))
        if _is_ignored(rel):
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            all_findings.append(
                Finding(
                    category="unreadable_file",
                    file=rel,
                    line=1,
                    detail=f"cannot read for tamper scanning: {exc}",
                )
            )
            continue
        all_findings.extend(scan_file(rel, source))
    return TamperScanResult(findings=all_findings)


__all__ = [
    "Finding",
    "TamperScanResult",
    "TamperDetectorError",
    "scan_file",
    "scan_diff",
    "scan_directory",
]
