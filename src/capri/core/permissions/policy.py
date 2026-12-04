"""The trusted permission layer.

The language model can only *propose* tool calls. Whether a call runs is decided
here, in ordinary code, from the tool's declared risk, who originated the call,
the autonomy mode and whether untrusted content is present in the task's
context. Nothing a model, web page or document says can change these rules.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, IntEnum


class Risk(IntEnum):
    READ_ONLY = 0  # reads CAPRI or system state; no side effects
    LOW = 1  # changes CAPRI's own local, reversible state (counters, notes, overlay)
    MEDIUM = 2  # affects other applications or the desktop, reversibly
    HIGH = 3  # destructive, external, costly or hard to undo — always needs approval
    CRITICAL = 4  # elevated system changes, credential exposure — never permitted


class AutonomyMode(str, Enum):
    CONVERSATION = "conversation"
    ASSISTANT = "assistant"
    WORKFLOW = "workflow"
    SUPERVISED = "supervised"
    TRUSTED_ROUTINE = "trusted_routine"

    @property
    def label(self) -> str:
        return {
            AutonomyMode.CONVERSATION: "Conversation — answers only, no actions",
            AutonomyMode.ASSISTANT: "Assistant — everyday low-risk actions",
            AutonomyMode.WORKFLOW: "Workflow — approved multi-step workflows",
            AutonomyMode.SUPERVISED: "Supervised agent — asks at consequential steps",
            AutonomyMode.TRUSTED_ROUTINE: "Trusted routines — pre-approved routines only",
        }[self]


class Origin(str, Enum):
    USER = "user"  # parsed deterministically from the user's own request
    MODEL = "model"  # proposed by a language model
    ROUTINE = "routine"  # a step of a user-approved routine
    SYSTEM = "system"  # CAPRI internals (timers, updater)


class Verdict(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str

    @property
    def allowed(self) -> bool:
        return self.verdict is Verdict.ALLOW


_SENSITIVE_CAPABILITIES = frozenset({"network.send", "files.write", "messages.send", "code.execute"})


class PermissionEngine:
    def __init__(
        self,
        mode_provider: Callable[[], AutonomyMode],
        disabled_capabilities: Callable[[], frozenset[str]] | None = None,
    ) -> None:
        self._mode = mode_provider
        self._disabled = disabled_capabilities or (lambda: frozenset())

    @property
    def mode(self) -> AutonomyMode:
        return self._mode()

    def evaluate(
        self,
        *,
        tool: str,
        risk: Risk,
        origin: Origin,
        tainted: bool = False,
        capabilities: frozenset[str] = frozenset(),
    ) -> Decision:
        mode = self._mode()
        blocked = capabilities & self._disabled()
        if blocked:
            return Decision(Verdict.DENY, f"'{tool}' needs {', '.join(sorted(blocked))}, which is turned off.")
        if risk >= Risk.CRITICAL:
            return Decision(Verdict.DENY, f"'{tool}' is not permitted in this version of CAPRI.")
        if risk >= Risk.HIGH:
            return Decision(Verdict.REQUIRE_APPROVAL, "High-risk actions always need your approval.")

        if mode is AutonomyMode.CONVERSATION:
            if risk == Risk.READ_ONLY:
                return Decision(Verdict.ALLOW, "Read-only.")
            if origin is Origin.USER and risk == Risk.LOW:
                return Decision(Verdict.ALLOW, "Direct request for a local change.")
            return Decision(Verdict.DENY, "Conversation mode is on, so CAPRI won't take actions.")

        if risk == Risk.READ_ONLY:
            return Decision(Verdict.ALLOW, "Read-only.")

        model_driven = origin in (Origin.MODEL, Origin.ROUTINE)
        if tainted and model_driven and (risk >= Risk.MEDIUM or capabilities & _SENSITIVE_CAPABILITIES):
            return Decision(
                Verdict.REQUIRE_APPROVAL,
                "Untrusted content is in this task's context, so this action needs your approval.",
            )
        if risk == Risk.LOW:
            return Decision(Verdict.ALLOW, "Low-risk local action.")

        # MEDIUM
        if origin in (Origin.USER, Origin.SYSTEM):
            return Decision(Verdict.ALLOW, "Directly requested.")
        if mode in (AutonomyMode.SUPERVISED, AutonomyMode.WORKFLOW, AutonomyMode.TRUSTED_ROUTINE):
            return Decision(Verdict.ALLOW, f"Allowed in {mode.value} mode.")
        return Decision(Verdict.REQUIRE_APPROVAL, "This affects other applications, so it needs your approval.")
