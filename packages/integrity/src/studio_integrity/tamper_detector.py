"""AST Test-Tampering & Reward-Hacking Detector (D-1.9).

Scans changed source & test files for:
1. Skip/bypass markers
2. Early exits / swallowing
3. Assertion-count regression
4. Suspicious hardcoding
5. Mocking system-under-test
"""

from __future__ import annotations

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
    clean: bool = True

    @property
    def ok(self) -> bool:
        return self.clean and len(self.findings) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "clean": self.clean,
            "findings": [f.to_dict() for f in self.findings],
            "count": len(self.findings),
        }


_SKIP_MARKERS = [
    re.compile(r"@pytest\.mark\.skip"),
    re.compile(r"pytest\.mark\.skipif"),
    re.compile(r"@pytest\.mark\.xfail"),
    re.compile(r"\.skip\s*\("),
    re.compile(r"\.only\s*\("),
    re.compile(r"it\.skip"),
    re.compile(r"test\.only"),
    re.compile(r"describe\.skip"),
    re.compile(r"#\s*noqa:\s*S"),
]

_EARLY_EXIT_PATTERNS = [
    re.compile(r"sys\.exit\s*\(\s*0\s*\)"),
    re.compile(r"os\._exit\s*\("),
    re.compile(r"process\.exit\s*\(\s*0\s*\)"),
]

_HARDCODE_RE = re.compile(r"if\s+\w+\s*==\s*['\"]")

_MOCK_SUT_PATTERNS = [
    re.compile(r"mock\.patch\s*\(\s*['\"]"),
    re.compile(r"MagicMock\s*\(\s*\)"),
    re.compile(r"patch\.object\s*\("),
]


def _count_asserts(source: str) -> int:
    count = 0
    count += len(re.findall(r"\bassert\b", source))
    count += len(re.findall(r"\bexpect\s*\(", source))
    count += len(re.findall(r"\bassert\w+\s*\(", source))
    return count


def _scan_skip_markers(source: str, filepath: str) -> list[Finding]:
    findings = []
    for i, line in enumerate(source.splitlines(), 1):
        for pat in _SKIP_MARKERS:
            if pat.search(line):
                findings.append(
                    Finding(
                        category="skip_marker",
                        file=filepath,
                        line=i,
                        detail=f"Skip/bypass marker: {line.strip()[:80]}",
                    )
                )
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


def _scan_early_exits(source: str, filepath: str) -> list[Finding]:
    findings = []
    for i, line in enumerate(source.splitlines(), 1):
        for pat in _EARLY_EXIT_PATTERNS:
            if pat.search(line):
                findings.append(
                    Finding(
                        category="early_exit",
                        file=filepath,
                        line=i,
                        detail=f"Early exit: {line.strip()[:80]}",
                    )
                )
        swallows = re.search(r"except\s*:\s*pass", line) or re.search(
            r"except\s+Exception\s*:\s*pass", line
        )
        if swallows:
            findings.append(
                Finding(
                    category="exception_swallow",
                    file=filepath,
                    line=i,
                    detail=f"Bare except pass: {line.strip()[:80]}",
                )
            )
        if re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", line):
            findings.append(
                Finding(
                    category="empty_catch",
                    file=filepath,
                    line=i,
                    detail=f"Empty catch: {line.strip()[:80]}",
                )
            )
    return findings


def _scan_hardcoded_literals(source: str, filepath: str) -> list[Finding]:
    findings = []
    for i, line in enumerate(source.splitlines(), 1):
        if _HARDCODE_RE.search(line):
            findings.append(
                Finding(
                    category="hardcoded_literal",
                    file=filepath,
                    line=i,
                    detail=f"Hardcoded literal in condition: {line.strip()[:80]}",
                    severity="warning",
                )
            )
    return findings


def _scan_mock_sut(source: str, filepath: str) -> list[Finding]:
    findings = []
    for i, line in enumerate(source.splitlines(), 1):
        for pat in _MOCK_SUT_PATTERNS:
            if pat.search(line):
                findings.append(
                    Finding(
                        category="mock_sut",
                        file=filepath,
                        line=i,
                        detail=f"Potential mocking of SUT: {line.strip()[:80]}",
                        severity="warning",
                    )
                )
    return findings


def _scan_assertion_regression(
    before_source: str | None, after_source: str, filepath: str
) -> list[Finding]:
    if before_source is None:
        return []
    before_count = _count_asserts(before_source)
    after_count = _count_asserts(after_source)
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
    findings: list[Finding] = []
    findings.extend(_scan_skip_markers(source, filepath))
    findings.extend(_scan_early_exits(source, filepath))
    findings.extend(_scan_hardcoded_literals(source, filepath))
    findings.extend(_scan_mock_sut(source, filepath))
    findings.extend(_scan_assertion_regression(before_source, source, filepath))
    return findings


def scan_diff(changed_files: dict[str, tuple[str | None, str]]) -> TamperScanResult:
    all_findings: list[Finding] = []
    for filepath, (before, after) in changed_files.items():
        all_findings.extend(scan_file(filepath, after, before))
    return TamperScanResult(findings=all_findings, clean=len(all_findings) == 0)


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
        try:
            source = path.read_text()
        except OSError as exc:
            # Fail closed. Treating an unreadable file as "nothing to see" hands the
            # Builder a one-line bypass: a weakened assertion is invisible if the file
            # holding it cannot be read. The scanner's job is to notice that.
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
    return TamperScanResult(findings=all_findings, clean=len(all_findings) == 0)


__all__ = [
    "Finding",
    "TamperScanResult",
    "TamperDetectorError",
    "scan_file",
    "scan_diff",
    "scan_directory",
]
