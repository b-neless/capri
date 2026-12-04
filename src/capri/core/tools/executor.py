"""The trusted execution layer: validate → authorise → run with timeout → verify → audit."""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

from pydantic import BaseModel, ValidationError

from capri.core.audit import AuditLog
from capri.core.cancellation import CancelledError
from capri.core.permissions.approvals import ApprovalBroker, fingerprint
from capri.core.permissions.policy import PermissionEngine, Verdict
from capri.core.tools.base import ToolContext, ToolError, ToolResult, ToolTrust
from capri.core.tools.registry import ToolRegistry

log = logging.getLogger(__name__)

DUPLICATE_WINDOW_S = 3.0


class ToolExecutor:
    def __init__(
        self,
        registry: ToolRegistry,
        permissions: PermissionEngine,
        approvals: ApprovalBroker,
        audit: AuditLog | None = None,
        *,
        max_workers: int = 4,
    ) -> None:
        self._registry = registry
        self._permissions = permissions
        self._approvals = approvals
        self._audit = audit
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="capri-tool")
        self._recent: dict[tuple[str, str], tuple[float, ToolResult]] = {}
        self._recent_lock = threading.Lock()

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def execute(self, name: str, raw_args: dict[str, Any] | str | None, ctx: ToolContext) -> ToolResult:
        started = time.monotonic()
        spec = self._registry.get(name)
        if spec is None:
            available = ", ".join(self._registry.names())
            return ToolResult(name, False, error=f"No tool named '{name}'. Available: {available}.",
                              error_kind="unknown_tool")

        # 1. Parse and validate arguments against the declared schema.
        try:
            if raw_args is None or raw_args == "":
                raw_args = {}
            if isinstance(raw_args, str):
                raw_args = json.loads(raw_args)
            if not isinstance(raw_args, dict):
                raise ValueError("arguments must be a JSON object")
            args = spec.input_model.model_validate(raw_args)
        except (ValidationError, ValueError) as exc:
            return self._finish(spec.name, ctx, raw_args, "n/a",
                                ToolResult(spec.name, False, error=_validation_message(exc),
                                           error_kind="invalid_arguments"), started)
        args_dict: dict[str, Any] = args.model_dump(mode="json")
        summary = spec.describe(args)

        if ctx.cancel.cancelled:
            return ToolResult(spec.name, False, error="The task was cancelled.", error_kind="cancelled",
                              summary=summary)

        # 2. Authorise in code. The model has no say here.
        decision = self._permissions.evaluate(
            tool=spec.name, risk=spec.risk, origin=ctx.origin, tainted=ctx.tainted, capabilities=spec.capabilities
        )
        fp = fingerprint(spec.name, args_dict, ctx.task_id)
        if decision.verdict is Verdict.DENY:
            return self._finish(spec.name, ctx, args_dict, "deny",
                                ToolResult(spec.name, False, error=decision.reason, error_kind="denied",
                                           summary=summary), started)
        if decision.verdict is Verdict.REQUIRE_APPROVAL and not self._approvals.consume(fp):
            request = self._approvals.request(
                tool=spec.name, args=args_dict, task_id=ctx.task_id, origin=ctx.origin,
                summary=summary, reason=decision.reason, risk=spec.risk,
            )
            result = ToolResult(
                spec.name, False,
                error="This action needs the user's approval. They have been asked; do not retry it.",
                error_kind="approval_required", approval=request, summary=summary,
            )
            return self._finish(spec.name, ctx, args_dict, "approval_requested", result, started)

        # 3. Duplicate-action protection for non-idempotent tools within one task.
        if not spec.idempotent:
            key = (ctx.task_id, fp)
            with self._recent_lock:
                previous = self._recent.get(key)
                if previous is not None and time.monotonic() - previous[0] < DUPLICATE_WINDOW_S:
                    return ToolResult(
                        spec.name, False, summary=summary, error_kind="duplicate",
                        error="This identical action was just performed in this task, so it was not repeated. "
                              "If a repeat is really intended, use a single call with the combined amount.",
                    )

        # 4. Execute with a timeout and cancellation.
        child = ctx.cancel.child()
        run_ctx = ToolContext(task_id=ctx.task_id, origin=ctx.origin, cancel=child, tainted=ctx.tainted,
                              channel=ctx.channel)
        future = self._pool.submit(spec.handler, args, run_ctx)
        try:
            raw_output = future.result(timeout=spec.timeout_s)
        except FutureTimeout:
            child.cancel("timeout")
            result = ToolResult(spec.name, False, error=f"Timed out after {spec.timeout_s:g}s.",
                                error_kind="timeout", summary=summary)
            return self._finish(spec.name, ctx, args_dict, decision.verdict.value, result, started)
        except CancelledError:
            result = ToolResult(spec.name, False, error="The task was cancelled.", error_kind="cancelled",
                                summary=summary)
            return self._finish(spec.name, ctx, args_dict, decision.verdict.value, result, started)
        except ToolError as exc:
            result = ToolResult(spec.name, False, error=str(exc), error_kind="tool_error", summary=summary)
            return self._finish(spec.name, ctx, args_dict, decision.verdict.value, result, started)
        except Exception as exc:  # user-facing service errors carry readable messages
            known = type(exc).__module__.startswith("capri.")
            if not known:
                log.exception("Tool %s crashed", spec.name)
            message = str(exc) if known else f"Unexpected error in {spec.name}: {type(exc).__name__}"
            result = ToolResult(spec.name, False, error=message, error_kind="tool_error", summary=summary)
            return self._finish(spec.name, ctx, args_dict, decision.verdict.value, result, started)

        output = _normalise_output(raw_output)
        result = ToolResult(spec.name, True, output=output, untrusted=spec.output_trust is ToolTrust.UNTRUSTED,
                            summary=summary)
        if spec.verify is not None:
            try:
                result.verified = bool(spec.verify(args, raw_output, run_ctx))
            except Exception:
                log.exception("Verification for %s failed", spec.name)
                result.verified = False
        if not spec.idempotent:
            with self._recent_lock:
                self._recent[(ctx.task_id, fp)] = (time.monotonic(), result)
                cutoff = time.monotonic() - 60
                for key, (stamp, _) in list(self._recent.items()):
                    if stamp < cutoff:
                        del self._recent[key]
        return self._finish(spec.name, ctx, args_dict, decision.verdict.value, result, started)

    def _finish(self, tool: str, ctx: ToolContext, args: Any, decision: str, result: ToolResult,
                started: float) -> ToolResult:
        result.duration_ms = (time.monotonic() - started) * 1000
        if self._audit is not None:
            try:
                outcome = "ok" if result.ok else (result.error_kind or "error")
                self._audit.record(
                    actor=ctx.origin.value, action=tool, decision=decision, outcome=outcome,
                    args=args if isinstance(args, dict) else {"raw": str(args)},
                    detail=result.error or "", task_id=ctx.task_id,
                )
            except Exception:
                log.exception("Could not write audit record")
        return result


def _normalise_output(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if value is None or isinstance(value, (dict, list, int, float, bool)):
        return value
    if isinstance(value, str):
        return {"message": value}
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return to_dict()
    return {"value": str(value)}


def _validation_message(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = []
        for err in exc.errors()[:5]:
            location = ".".join(str(p) for p in err.get("loc", ())) or "arguments"
            parts.append(f"{location}: {err.get('msg')}")
        return "Invalid arguments — " + "; ".join(parts)
    return f"Invalid arguments — {exc}"
