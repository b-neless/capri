"""Tool contract.

Every capability CAPRI can perform is a ``ToolSpec`` with a validated input
schema, declared risk, side effects, capabilities, timeout and optional
verification. Models see only the schema; execution goes through
``ToolExecutor`` which enforces permissions in code.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict

from capri.core.cancellation import CancellationToken
from capri.core.permissions.approvals import ApprovalRequest
from capri.core.permissions.policy import Origin, Risk
from capri.core.security.untrusted import wrap_untrusted

TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ToolTrust(str, Enum):
    TRUSTED = "trusted"  # produced by CAPRI itself
    UNTRUSTED = "untrusted"  # contains outside content (web, files, screen text)


class ToolError(Exception):
    """An expected, user-presentable tool failure."""


@dataclass
class ToolContext:
    task_id: str
    origin: Origin
    cancel: CancellationToken = field(default_factory=CancellationToken)
    tainted: bool = False
    channel: str = "text"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any, ToolContext], Any]
    risk: Risk
    side_effects: str = "none"
    capabilities: frozenset[str] = frozenset()
    timeout_s: float = 10.0
    idempotent: bool = False
    output_trust: ToolTrust = ToolTrust.TRUSTED
    summarize: Callable[[Any], str] | None = None
    verify: Callable[[Any, Any, ToolContext], bool] | None = None

    def __post_init__(self) -> None:
        if not TOOL_NAME.match(self.name):
            raise ValueError(f"Invalid tool name {self.name!r}")

    def parameters_schema(self) -> dict[str, Any]:
        schema = _strip_titles(self.input_model.model_json_schema())
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        return schema

    def model_schema(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "parameters": self.parameters_schema()}

    def describe(self, args: Any) -> str:
        if self.summarize is not None:
            try:
                return self.summarize(args)
            except Exception:
                pass
        dumped = args.model_dump() if isinstance(args, BaseModel) else args
        return f"{self.name} {json.dumps(dumped, default=str)}"


@dataclass
class ToolResult:
    tool: str
    ok: bool
    output: Any = None
    error: str | None = None
    error_kind: str | None = None
    approval: ApprovalRequest | None = None
    verified: bool | None = None
    untrusted: bool = False
    duration_ms: float = 0.0
    summary: str = ""

    def to_model_content(self) -> str:
        if self.ok:
            payload = json.dumps({"ok": True, "result": self.output}, default=str, ensure_ascii=False)
            if self.untrusted:
                return wrap_untrusted(payload, source=self.tool)
            return payload
        body: dict[str, Any] = {"ok": False, "error": self.error, "kind": self.error_kind}
        if self.approval is not None:
            body["approval_request_id"] = self.approval.id
        return json.dumps(body, default=str, ensure_ascii=False)


def _strip_titles(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _strip_titles(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_strip_titles(v) for v in node]
    return node
