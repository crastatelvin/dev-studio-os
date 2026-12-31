"""Role-Scoped MCP Tool Registry (D-1.12)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from studio_core.errors import ForbiddenError, StudioError
from studio_core.tracing import span


class McpRegistryError(StudioError):
    code = "studio.mcp_registry"


@dataclass(frozen=True, slots=True)
class McpTool:
    name: str
    description: str = ""
    allowed_roles: frozenset[str] = field(default_factory=frozenset)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "allowed_roles": sorted(self.allowed_roles),
        }


_ROLE_TOOL_MATRIX: dict[str, set[str]] = {
    "architect": {"spec.read", "repo.read", "agents.md.read"},
    "qa_pre": {"tests.write_sealed_test", "repo.read", "spec.read"},
    "builder": {"code.write", "repo.read", "tests.run_unit", "diagnostics.run"},
    "gate": {"tests.run_sealed", "sast.run", "secrets.scan", "repo.read"},
    "qa_post": {"tests.run_sealed", "repo.read", "spec.read"},
    "reviewer": {"pr.review", "repo.read", "spec.read", "diff.read"},
    "scribe": {"pr.merge", "docs.write", "repo.read"},
}


class McpRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, McpTool] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        all_tools = {
            "spec.read",
            "repo.read",
            "agents.md.read",
            "tests.write_sealed_test",
            "code.write",
            "tests.run_unit",
            "diagnostics.run",
            "tests.run_sealed",
            "sast.run",
            "secrets.scan",
            "pr.review",
            "diff.read",
            "pr.merge",
            "docs.write",
        }
        for tool_name in all_tools:
            allowed = frozenset(
                role for role, tools in _ROLE_TOOL_MATRIX.items() if tool_name in tools
            )
            self._tools[tool_name] = McpTool(name=tool_name, allowed_roles=allowed)

    def register(self, tool: McpTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> McpTool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[McpTool]:
        return list(self._tools.values())

    def check_permission(self, role: str, tool_name: str) -> bool:
        tool = self._tools.get(tool_name)
        if tool is None:
            return False
        return role in tool.allowed_roles

    def invoke(self, role: str, tool_name: str, **kwargs: Any) -> Any:
        if not self.check_permission(role, tool_name):
            raise ForbiddenError(
                f"Role '{role}' is not authorized to invoke '{tool_name}'",
                role=role,
                tool=tool_name,
            )
        with span("mcp.tool", {"mcp.tool.name": tool_name, "studio.role": role}):
            return {"tool": tool_name, "role": role, "status": "invoked", "args": kwargs}

    def tools_for_role(self, role: str) -> list[McpTool]:
        return [t for t in self._tools.values() if role in t.allowed_roles]

    def matrix(self) -> dict[str, list[str]]:
        return {role: sorted(tools) for role, tools in _ROLE_TOOL_MATRIX.items()}


__all__ = ["McpTool", "McpRegistry", "McpRegistryError"]
