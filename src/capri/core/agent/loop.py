"""Bounded observe → plan → act → verify loop.

The loop never runs unbounded: steps, wall time, tool calls and output tokens
are budgeted; cancellation is checked between every step; and once untrusted
content enters the context the task is *tainted*, which makes the permission
engine demand approval for anything consequential.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from capri.core.cancellation import CancellationToken
from capri.core.models.base import ChatMessage, ModelProvider, ProviderError, Usage
from capri.core.permissions.approvals import ApprovalRequest
from capri.core.permissions.policy import Origin
from capri.core.tools.base import ToolContext, ToolResult
from capri.core.tools.executor import ToolExecutor
from capri.core.tools.registry import ToolRegistry

log = logging.getLogger(__name__)

EventCallback = Callable[[str, Any], None]


@dataclass
class AgentBudget:
    max_steps: int = 8
    max_seconds: float = 120.0
    max_tool_calls: int = 16
    max_output_tokens: int = 1024
    temperature: float | None = 0.3


@dataclass
class AgentResult:
    text: str
    stop_reason: str  # done | approval | budget_steps | budget_time | cancelled | error
    tool_results: list[ToolResult] = field(default_factory=list)
    approvals: list[ApprovalRequest] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    error: ProviderError | None = None
    acted: bool = False  # at least one tool with side effects ran successfully


class AgentLoop:
    def __init__(self, registry: ToolRegistry, executor: ToolExecutor) -> None:
        self._registry = registry
        self._executor = executor

    def run(
        self,
        *,
        provider: ModelProvider,
        model: str,
        messages: list[ChatMessage],
        task_id: str,
        cancel: CancellationToken,
        budget: AgentBudget,
        on_text: Callable[[str], None] | None = None,
        on_event: EventCallback | None = None,
    ) -> AgentResult:
        emit = on_event or (lambda _kind, _data: None)
        started = time.monotonic()
        usage = Usage()
        results: list[ToolResult] = []
        approvals: list[ApprovalRequest] = []
        tainted = False
        tool_calls_made = 0
        tools: list[dict[str, Any]] | None = self._registry.schemas()
        if not provider.capabilities(model).tool_calling:
            tools = None

        for step in range(budget.max_steps):
            if cancel.cancelled:
                return AgentResult("Stopped.", "cancelled", results, approvals, usage, acted=_acted(results))
            if time.monotonic() - started > budget.max_seconds:
                return AgentResult("I ran out of time on that task, so I stopped. Here's where I got to.",
                                   "budget_time", results, approvals, usage, acted=_acted(results))
            emit("status", "thinking")
            try:
                response = provider.chat(messages, model=model, tools=tools, on_text=on_text, cancel=cancel,
                                         max_tokens=budget.max_output_tokens, temperature=budget.temperature)
            except ProviderError as exc:
                if tools and exc.kind == "bad_request" and "tool" in str(exc).lower():
                    log.info("Model %s rejected tools; retrying as conversation only", model)
                    tools = None
                    try:
                        response = provider.chat(messages, model=model, tools=None, on_text=on_text, cancel=cancel,
                                                 max_tokens=budget.max_output_tokens, temperature=budget.temperature)
                    except ProviderError as exc2:
                        return AgentResult(str(exc2), "error", results, approvals, usage, exc2, _acted(results))
                elif exc.kind == "cancelled" or cancel.cancelled:
                    return AgentResult("Stopped.", "cancelled", results, approvals, usage, acted=_acted(results))
                else:
                    return AgentResult(str(exc), "error", results, approvals, usage, exc, _acted(results))
            usage.add(response.usage)

            if not response.tool_calls:
                return AgentResult(response.content.strip(), "done", results, approvals, usage, acted=_acted(results))

            messages.append(ChatMessage("assistant", response.content, tool_calls=list(response.tool_calls)))
            for call in response.tool_calls:
                if cancel.cancelled:
                    break
                if tool_calls_made >= budget.max_tool_calls:
                    result = ToolResult(call.name, False, error="Tool-call budget for this task is used up.",
                                        error_kind="budget")
                else:
                    tool_calls_made += 1
                    emit("tool_start", call)
                    ctx = ToolContext(task_id=task_id, origin=Origin.MODEL, cancel=cancel, tainted=tainted)
                    result = self._executor.execute(call.name, call.arguments, ctx)
                    emit("tool_end", result)
                results.append(result)
                if result.untrusted:
                    tainted = True
                if result.approval is not None:
                    approvals.append(result.approval)
                messages.append(ChatMessage("tool", result.to_model_content(), tool_call_id=call.id, name=call.name))

            if approvals:
                intro = response.content.strip()
                waiting = "; ".join(a.summary for a in approvals)
                text = (intro + "\n\n" if intro else "") + f"This needs your approval: {waiting}."
                return AgentResult(text, "approval", results, approvals, usage, acted=_acted(results))
            log.debug("Agent step %s complete with %s tool call(s)", step + 1, len(response.tool_calls))

        return AgentResult(
            f"I stopped after {budget.max_steps} steps without finishing, to avoid running away with the task. "
            "Tell me if you want me to keep going.",
            "budget_steps", results, approvals, usage, acted=_acted(results),
        )


def _acted(results: list[ToolResult]) -> bool:
    return any(r.ok for r in results)
