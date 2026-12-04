"""The assistant orchestrator.

Request flow (docs/ARCHITECTURE.md):
1. Approval answers and stop commands are handled first.
2. The deterministic parser handles everyday commands instantly, offline, with
   no model call (counters, overlay, timers, memory).
3. Anything else goes to the bounded agent loop with the configured model,
   falling back to a permitted secondary provider if the first is unreachable.
4. With no model configured CAPRI stays useful in offline basic mode.
Every action — deterministic or model-proposed — executes through the same
``ToolExecutor`` and permission checks.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from capri.core.agent.loop import AgentBudget, AgentLoop
from capri.core.agent.prompts import build_system_prompt
from capri.core.cancellation import CancellationToken, TaskRegistry
from capri.core.clock import format_duration, human_duration, utcnow
from capri.core.conversation import ConversationStore
from capri.core.counters import Counter, CounterService, format_number
from capri.core.counters.names import is_generic_reference, name_key
from capri.core.intents import commands as c
from capri.core.intents.parser import parse
from capri.core.memory import MemoryService
from capri.core.models.base import ChatMessage
from capri.core.models.manager import ModelManager
from capri.core.overlay import OverlayController, WidgetKind
from capri.core.permissions.approvals import ApprovalBroker, ApprovalRequest
from capri.core.permissions.policy import Origin
from capri.core.timers import TimerService
from capri.core.tools.base import ToolContext, ToolResult
from capri.core.tools.executor import ToolExecutor
from capri.core.tools.registry import ToolRegistry

log = logging.getLogger(__name__)

HISTORY_TURNS = 12

HELP_TEXT = """\
Here's what I can do right now — no internet or AI model needed:
• **Counters** — “create a counter called deaths”, “add one death”, “subtract two”, “what's my death count”, \
“show me the total and the hourly rate”, “undo that”, “reset my death counter”, “start another session”
• **Overlay** — “show my deaths at the top right”, “make it smaller”, “make it green”, “only show the number”, \
“hide the overlay” (Ctrl+Alt+O toggles it)
• **Timers** — “start a timer for twenty minutes”, “start a 25-minute focus session”, “how long is left”
• **Memory** — “remember that I prefer short answers when gaming”, “what do you remember about …”, \
“forget what I said about …”, “don't remember this conversation”
• **Control** — “stop” cancels whatever I'm doing; Ctrl+Alt+Shift+X is the emergency stop.
"""


@dataclass
class AssistantReply:
    text: str
    source: str  # command | model | offline | approval | system
    approvals: list[ApprovalRequest] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    error: bool = False


@dataclass
class AssistantDeps:
    settings: Callable[[], Any]
    registry: ToolRegistry
    executor: ToolExecutor
    approvals: ApprovalBroker
    counters: CounterService
    memory: MemoryService
    overlay: OverlayController
    timers: TimerService
    conversations: ConversationStore
    models: ModelManager
    tasks: TaskRegistry


class Assistant:
    def __init__(self, deps: AssistantDeps) -> None:
        self._d = deps
        self._loop = AgentLoop(deps.registry, deps.executor)
        self._turn_lock = threading.Lock()
        self._history: list[ChatMessage] = []
        self._last_counter_id: int | None = None
        self.conversation_id = deps.conversations.new()

    # -- public API ---------------------------------------------------------------------
    def new_conversation(self) -> None:
        self._history.clear()
        self.conversation_id = self._d.conversations.new()

    @staticmethod
    def is_stop_command(text: str) -> bool:
        return isinstance(parse(text), c.Stop)

    def stop_all(self) -> int:
        """Cancel every running task and decline every pending approval."""
        cancelled = self._d.tasks.cancel_all("stopped by user")
        denied = self._d.approvals.deny_all()
        return cancelled + denied

    def handle(
        self,
        text: str,
        *,
        channel: str = "text",
        on_text: Callable[[str], None] | None = None,
        on_event: Callable[[str, Any], None] | None = None,
    ) -> AssistantReply:
        text = text.strip()
        if not text:
            return AssistantReply("", "system")
        if self.is_stop_command(text):
            count = self.stop_all()
            reply = AssistantReply("Stopped." if count else "Okay — nothing was running.", "command")
            self._record(text, reply)
            return reply
        with self._turn_lock:
            task_id, cancel = self._d.tasks.start()
            try:
                reply = self._handle_turn(text, task_id, cancel, channel, on_text, on_event)
            except Exception:
                log.exception("Unhandled error while handling a request")
                reply = AssistantReply("Something went wrong on my side handling that. The details are in the log.",
                                       "system", error=True)
            finally:
                self._d.tasks.finish(task_id)
            self._record(text, reply)
            return reply

    def approve(self, request_id: str) -> AssistantReply:
        request = self._d.approvals.approve(request_id)
        if request is None:
            return AssistantReply("That approval has expired or was already handled, so I didn't do anything.",
                                  "approval", error=True)
        ctx = ToolContext(task_id=request.task_id, origin=request.origin)
        result = self._d.executor.execute(request.tool, request.args, ctx)
        if result.ok:
            reply = AssistantReply(f"Done — {request.summary[0].lower() + request.summary[1:]}.", "approval",
                                   actions=[request.summary])
        else:
            reply = AssistantReply(f"I couldn't do that: {result.error}", "approval", error=True)
        self._record(None, reply)
        return reply

    def deny(self, request_id: str) -> AssistantReply:
        request = self._d.approvals.deny(request_id)
        reply = AssistantReply("Okay, I won't do that." if request else "That request had already been handled.",
                               "approval")
        self._record(None, reply)
        return reply

    # -- turn handling ------------------------------------------------------------------
    def _handle_turn(self, text: str, task_id: str, cancel: CancellationToken, channel: str,
                     on_text: Callable[[str], None] | None,
                     on_event: Callable[[str, Any], None] | None) -> AssistantReply:
        command = parse(text, pending_approval=bool(self._d.approvals.pending()))
        if command is not None:
            reply = self._run_command(command, task_id, channel)
            if reply is not None:
                return reply
        if self._d.models.configured():
            return self._run_agent(text, task_id, cancel, on_text, on_event)
        return self._offline_reply(text)

    def _run_agent(self, text: str, task_id: str, cancel: CancellationToken,
                   on_text: Callable[[str], None] | None,
                   on_event: Callable[[str, Any], None] | None) -> AssistantReply:
        settings = self._d.settings()
        routes = self._d.models.routes()
        if not routes:
            return AssistantReply(
                "Your model is set up, but it can't be used right now — it may need an API key, or it's a cloud "
                "model while privacy mode is “Local only”. Check Settings → Intelligence. Offline commands still "
                "work; say “help” for examples.", "offline", error=True)
        system = self._system_prompt(text)
        budget = AgentBudget(
            max_steps=settings.models.max_steps,
            max_seconds=float(settings.models.max_task_seconds),
            max_output_tokens=settings.models.max_output_tokens,
            temperature=settings.models.temperature,
        )
        last_error = None
        for route in routes:
            messages = [ChatMessage("system", system), *self._history[-HISTORY_TURNS * 2:], ChatMessage("user", text)]
            result = self._loop.run(provider=route.provider, model=route.model, messages=messages, task_id=task_id,
                                    cancel=cancel, budget=budget, on_text=on_text, on_event=on_event)
            retryable = result.error is not None and result.error.kind in ("unavailable", "timeout", "server",
                                                                             "rate_limit")
            if retryable and not result.acted and route is not routes[-1]:
                log.info("Route %s failed (%s); trying fallback", route.label, result.error)
                last_error = result.error
                continue
            actions = [r.summary for r in result.tool_results if r.ok and r.summary]
            if result.error is not None:
                return AssistantReply(
                    f"I couldn't reach the model ({result.error}). Offline commands still work — say “help”.",
                    "model", actions=actions, error=True)
            return AssistantReply(result.text or "Done.", "model", approvals=result.approvals, actions=actions)
        return AssistantReply(f"I couldn't reach any configured model ({last_error}).", "model", error=True)

    def _system_prompt(self, text: str) -> str:
        settings = self._d.settings()
        counters = [(ctr.name, format_number(ctr.value)) for ctr in self._d.counters.list_counters()]
        now = utcnow()
        timers = [f"{t.title}: {format_duration(t.remaining_s(now))} left" for t in self._d.timers.active()]
        preferences = [m.content for m in self._d.memory.list_memories(category="preference", limit=5)]
        relevant = [h.memory.content for h in self._d.memory.search(text, limit=5)]
        concise = settings.general.concise_replies or settings.general.performance_mode == "gaming"
        return build_system_prompt(
            now=datetime.now().astimezone(),
            autonomy_label=settings.general.autonomy_mode.label,
            concise=concise,
            counters=counters,
            overlay_visible=self._d.overlay.layout.visible,
            timers=timers,
            preferences=preferences,
            relevant_memories=relevant,
        )

    def _offline_reply(self, text: str) -> AssistantReply:
        return AssistantReply(
            "I can't answer that without an intelligence model yet. Set one up in Settings → Intelligence — Ollama "
            "is free and runs on your PC. Meanwhile I can handle counters, the overlay, timers and memories; say "
            "“help” for examples.", "offline")

    def _record(self, user_text: str | None, reply: AssistantReply) -> None:
        conv = self._d.conversations
        if user_text is not None:
            conv.append(self.conversation_id, "user", user_text)
            self._history.append(ChatMessage("user", user_text))
        if reply.text:
            conv.append(self.conversation_id, "assistant", reply.text,
                        {"source": reply.source, "actions": reply.actions})
            self._history.append(ChatMessage("assistant", reply.text))
        if len(self._history) > HISTORY_TURNS * 4:
            del self._history[: len(self._history) - HISTORY_TURNS * 2]

    # -- deterministic commands ---------------------------------------------------------
    def _tool(self, name: str, args: dict[str, Any], task_id: str, channel: str) -> ToolResult:
        ctx = ToolContext(task_id=task_id, origin=Origin.USER, channel=channel)
        return self._d.executor.execute(name, args, ctx)

    def _target_counter(self, name: str | None) -> tuple[Counter | None, str | None]:
        """Resolve a counter reference. Returns (counter, problem-message)."""
        svc = self._d.counters
        if name is None or is_generic_reference(name):
            if self._last_counter_id is not None:
                try:
                    return svc.get(self._last_counter_id), None
                except Exception:
                    self._last_counter_id = None
            counters = svc.list_counters()
            if len(counters) == 1:
                return counters[0], None
            if not counters:
                return None, "You don't have any counters yet. Say “create a counter called …” to make one."
            return None, "Which counter? You have " + ", ".join(ctr.name for ctr in counters) + "."
        counter = svc.find(name)
        if counter is None:
            return None, None
        return counter, None

    def _run_command(self, cmd: c.Command, task_id: str, channel: str) -> AssistantReply | None:  # noqa: C901
        d = self._d
        if isinstance(cmd, c.Clarify | c.NotYetSupported):
            return AssistantReply(cmd.message, "command")
        if isinstance(cmd, c.Help):
            status = d.models.describe()
            return AssistantReply(HELP_TEXT + f"\nIntelligence: {status}", "command")
        if isinstance(cmd, c.ApprovalAnswer):
            pending = d.approvals.pending()
            if len(pending) != 1:
                return AssistantReply("There are several things waiting for approval — use the buttons so I know "
                                      "exactly which one you mean.", "command")
            return self.approve(pending[0].id) if cmd.approve else self.deny(pending[0].id)
        if isinstance(cmd, c.TimeNow):
            now = datetime.now()
            return AssistantReply(f"It's {now.strftime('%H:%M')} on {now.strftime('%A %d %B')}.", "command")
        if isinstance(cmd, c.SystemStatus):
            result = self._tool("system_status", {}, task_id, channel)
            return self._system_reply(result)

        # counters ------------------------------------------------------------------
        if isinstance(cmd, c.CreateCounter):
            result = self._tool("counter_create", {"name": cmd.name, "show_on_overlay": True}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "I couldn't create that counter.", "command", error=True)
            data = result.output["counter"]
            self._last_counter_id = data["id"]
            if not result.output["created"]:
                return AssistantReply(f"You already have **{data['name']}** — it's at {format_number(data['value'])}.",
                                      "command")
            return AssistantReply(
                f"Created **{data['name']}**, starting at 0. It's on your overlay — say “add one "
                f"{name_key(data['name'])}” to update it.", "command", actions=[result.summary])
        if isinstance(cmd, c.ListCounters):
            counters = d.counters.list_counters()
            if not counters:
                return AssistantReply("You don't have any counters yet.", "command")
            listing = ", ".join(f"{ctr.name} {format_number(ctr.value)}" for ctr in counters)
            return AssistantReply(f"Your counters: {listing}.", "command")
        if isinstance(cmd, c.AdjustCounter | c.SetCounter | c.ResetCounter | c.QueryCounter | c.UndoCounter
                      | c.PauseCounter | c.DeleteCounter):
            return self._counter_command(cmd, task_id, channel)
        if isinstance(cmd, c.NewSession):
            args: dict[str, Any] = {}
            if cmd.name is not None:
                counter, problem = self._target_counter(cmd.name)
                if counter is None:
                    return AssistantReply(problem or f"I couldn't find a counter called “{cmd.name}”.", "command")
                args["counter"] = counter.name
            result = self._tool("counter_new_session", args, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "I couldn't start a new session.", "command", error=True)
            scope = args.get("counter") or "all counters"
            return AssistantReply(f"Started a new session for {scope}. Lifetime totals are kept.", "command",
                                  actions=[result.summary])

        # memory --------------------------------------------------------------------
        if isinstance(cmd, c.Remember):
            result = self._tool("memory_remember", {"content": cmd.content}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "I couldn't save that.", "command", error=True)
            return AssistantReply("Got it — I'll remember that.", "command", actions=[result.summary])
        if isinstance(cmd, c.Recall):
            if cmd.query:
                result = self._tool("memory_search", {"query": cmd.query, "limit": 6}, task_id, channel)
            else:
                result = self._tool("memory_recent", {"limit": 8}, task_id, channel)
            memories = result.output.get("memories", []) if result.ok else []
            if not memories:
                about = f" about {cmd.query}" if cmd.query else ""
                return AssistantReply(f"I don't have anything saved{about} yet.", "command")
            lines = "\n".join(f"• {m['content']}" for m in memories)
            heading = f"Here's what I remember about {cmd.query}:" if cmd.query else "Here's what I remember:"
            return AssistantReply(f"{heading}\n{lines}", "command")
        if isinstance(cmd, c.Forget):
            hits = d.memory.search(cmd.query, limit=10)
            if not hits:
                return AssistantReply(f"I don't have anything saved about {cmd.query}.", "command")
            result = self._tool("memory_forget", {"memory_ids": [h.memory.id for h in hits]}, task_id, channel)
            if result.approval is not None:
                count = len(hits)
                noun = "memory" if count == 1 else f"{count} memories"
                return AssistantReply(f"I found {noun} about {cmd.query}. Forget permanently?", "command",
                                      approvals=[result.approval])
            return AssistantReply(result.error or "I couldn't forget that.", "command", error=not result.ok)
        if isinstance(cmd, c.PrivateConversation):
            d.conversations.make_private(self.conversation_id)
            return AssistantReply("Okay — this conversation won't be saved, and I've erased what was stored from it. "
                                  "Start a new chat to go back to normal.", "command")

        # timers --------------------------------------------------------------------
        if isinstance(cmd, c.StartTimer):
            result = self._tool("timer_start", {"seconds": cmd.seconds, "label": cmd.label}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "I couldn't start that timer.", "command", error=True)
            label = f" for {cmd.label}" if cmd.label else ""
            return AssistantReply(f"Timer set{label} — {human_duration(cmd.seconds)}.", "command",
                                  actions=[result.summary])
        if isinstance(cmd, c.TimerStatus):
            now = utcnow()
            active = d.timers.active()
            if not active:
                return AssistantReply("No timers are running.", "command")
            parts = [f"{t.title}: {format_duration(t.remaining_s(now))} left" for t in active]
            return AssistantReply("; ".join(parts) + ".", "command")
        if isinstance(cmd, c.CancelTimer):
            result = self._tool("timer_cancel", {}, task_id, channel)
            count = len(result.output.get("cancelled", [])) if result.ok else 0
            return AssistantReply("Cancelled your timer." if count == 1 else
                                  (f"Cancelled {count} timers." if count else "No timers were running."), "command")

        # overlay -------------------------------------------------------------------
        if isinstance(cmd, c.OverlayVisibility | c.OverlayShowCounter | c.OverlayStyle | c.OverlayFocus):
            return self._overlay_command(cmd, task_id, channel)
        return None

    def _counter_command(self, cmd: Any, task_id: str, channel: str) -> AssistantReply | None:
        counter, problem = self._target_counter(cmd.name)
        if counter is None:
            if problem:
                return AssistantReply(problem, "command")
            if getattr(cmd, "implicit", False) or self._d.models.configured():
                return None  # let the reasoning engine interpret it
            return AssistantReply(
                f"I don't have a counter called “{cmd.name}”. Say “create a counter called {cmd.name}” to make one.",
                "command")
        self._last_counter_id = counter.id
        name = counter.name
        if isinstance(cmd, c.AdjustCounter):
            amount = counter.step if cmd.amount is None else cmd.amount
            result = self._tool("counter_adjust", {"counter": name, "amount": amount}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            value = result.output["counter"]["value"]
            sign = "+" if amount >= 0 else "−"
            return AssistantReply(f"**{name}**: {format_number(value)} ({sign}{format_number(abs(amount))})",
                                  "command", actions=[result.summary])
        if isinstance(cmd, c.SetCounter):
            result = self._tool("counter_set", {"counter": name, "value": cmd.value}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            return AssistantReply(f"**{name}** is now {format_number(cmd.value)}.", "command", actions=[result.summary])
        if isinstance(cmd, c.ResetCounter):
            result = self._tool("counter_reset", {"counter": name}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            before = format_number(result.output["previous_value"])
            return AssistantReply(f"Reset **{name}** to 0 (it was {before}). History and lifetime total are kept — "
                                  "say “undo that” if it was a mistake.", "command", actions=[result.summary])
        if isinstance(cmd, c.UndoCounter):
            result = self._tool("counter_undo", {"counter": name}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            if not result.output["undone"]:
                return AssistantReply(f"There's nothing to undo on **{name}**.", "command")
            value = format_number(result.output["counter"]["value"])
            return AssistantReply(f"Undid the last change to **{name}** — it's back to {value}.", "command",
                                  actions=[result.summary])
        if isinstance(cmd, c.PauseCounter):
            tool = "counter_pause" if cmd.paused else "counter_resume"
            result = self._tool(tool, {"counter": name}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            if cmd.paused:
                return AssistantReply(f"Paused **{name}** at {format_number(counter.value)}. The results are kept.",
                                      "command")
            return AssistantReply(f"Counting **{name}** again.", "command")
        if isinstance(cmd, c.DeleteCounter):
            result = self._tool("counter_delete", {"counter": name}, task_id, channel)
            if result.approval is not None:
                return AssistantReply(f"Delete **{name}** and its whole history? This can't be undone.", "command",
                                      approvals=[result.approval])
            return AssistantReply(result.error or "That didn't work.", "command", error=not result.ok)
        if isinstance(cmd, c.QueryCounter):
            stats = self._d.counters.stats(counter.id)
            parts = [f"**{name}**: {format_number(stats.counter.value)}"]
            if stats.counter.paused:
                parts.append("paused")
            if cmd.detailed or stats.session_total != stats.counter.value:
                parts.append(f"this session {format_number(stats.session_total)}")
            if stats.rate_per_hour is not None and (cmd.detailed or stats.session_event_count >= 3):
                parts.append(f"{stats.rate_per_hour:.1f}/hour")
            if cmd.detailed:
                parts.append(f"lifetime {format_number(stats.lifetime_total)}")
                parts.append(f"session time {format_duration(stats.session_elapsed_s)}")
                if stats.average_interval_s is not None:
                    parts.append(f"one every {format_duration(stats.average_interval_s)}")
            if stats.counter.goal is not None:
                parts.append(f"goal {format_number(stats.counter.goal)}")
            return AssistantReply(" · ".join(parts), "command")
        return None

    def _overlay_command(self, cmd: Any, task_id: str, channel: str) -> AssistantReply:
        overlay = self._d.overlay
        if isinstance(cmd, c.OverlayVisibility):
            visible = (not overlay.layout.visible) if cmd.visible is None else cmd.visible
            result = self._tool("overlay_set_visible", {"visible": visible}, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            if visible and not overlay.layout.widgets:
                return AssistantReply("The overlay is on, but there's nothing on it yet — create a counter or a "
                                      "timer and it'll appear.", "command")
            return AssistantReply("Overlay shown." if visible else "Overlay hidden.", "command")

        if isinstance(cmd, c.OverlayShowCounter):
            counter, problem = self._target_counter(cmd.name)
            if counter is None and problem:
                return AssistantReply(problem, "command")
            if counter is None:
                if not cmd.visible or cmd.name is None:
                    return AssistantReply(f"I don't have a counter called “{cmd.name}”.", "command")
                created = self._tool("counter_create", {"name": cmd.name, "show_on_overlay": False}, task_id, channel)
                if not created.ok:
                    return AssistantReply(created.error or "I couldn't create that counter.", "command", error=True)
                counter = self._d.counters.get(created.output["counter"]["id"])
            self._last_counter_id = counter.id
            args: dict[str, Any] = {"counter": counter.name, "visible": cmd.visible}
            if cmd.anchor:
                args["anchor"] = cmd.anchor
            result = self._tool("overlay_show_counter", args, task_id, channel)
            if not result.ok:
                return AssistantReply(result.error or "That didn't work.", "command", error=True)
            if not cmd.visible:
                return AssistantReply(f"Took **{counter.name}** off the overlay.", "command")
            where = f" at the {cmd.anchor.replace('_', ' ')}" if cmd.anchor else ""
            return AssistantReply(f"**{counter.name}** is on your overlay{where}.", "command",
                                  actions=[result.summary])

        if isinstance(cmd, c.OverlayFocus):
            if cmd.name and cmd.name.lower().rstrip("s") == "timer":
                keep = {w.id for w in overlay.layout.widgets if w.kind is WidgetKind.TIMER}
                if not keep:
                    return AssistantReply("There's no timer on the overlay right now.", "command")
                overlay.hide_all_except(keep)
                return AssistantReply("Showing only the timer.", "command")
            counter, problem = self._target_counter(cmd.name)
            if counter is None:
                return AssistantReply(problem or f"I don't have a counter called “{cmd.name}”.", "command")
            result = self._tool("overlay_focus_counter", {"counter": counter.name}, task_id, channel)
            return AssistantReply(f"Showing only **{counter.name}**." if result.ok else (result.error or "Failed."),
                                  "command", error=not result.ok)

        # OverlayStyle
        style_args: dict[str, Any] = {}
        for key in ("anchor", "color", "scale", "show_label", "monitor"):
            value = getattr(cmd, key)
            if value is not None:
                style_args[key] = value
        target_name: str | None = None
        if cmd.name and cmd.name.lower().rstrip("s") == "timer":
            widgets = [w for w in overlay.layout.widgets if w.kind is WidgetKind.TIMER and w.visible]
            if not widgets:
                return AssistantReply("There's no timer on the overlay right now.", "command")
            for widget in widgets:
                overlay.configure(widget.id, **{k: v for k, v in style_args.items()})
            return AssistantReply("Updated the timer on your overlay.", "command")
        if cmd.name is not None and not is_generic_reference(cmd.name):
            counter, problem = self._target_counter(cmd.name)
            if counter is None:
                return AssistantReply(problem or f"I don't have a counter called “{cmd.name}”.", "command")
            target_name = counter.name
        elif self._last_counter_id is not None and overlay.layout.widget_for_counter(self._last_counter_id):
            try:
                target_name = self._d.counters.get(self._last_counter_id).name
            except Exception:
                target_name = None
        if target_name is not None:
            style_args["counter"] = target_name
        result = self._tool("overlay_style", style_args, task_id, channel)
        if not result.ok:
            return AssistantReply(result.error or "That didn't work.", "command", error=True)
        if not overlay.layout.visible:
            overlay.set_visible(True)
        return AssistantReply("Done.", "command", actions=[result.summary])

    @staticmethod
    def _system_reply(result: ToolResult) -> AssistantReply:
        if not result.ok:
            return AssistantReply(result.error or "I couldn't read system information.", "command", error=True)
        s = result.output
        lines = [
            f"CPU {s['cpu_percent']:.0f}% · RAM {s['memory_used_gb']:.1f}/{s['memory_total_gb']:.1f} GB "
            f"({s['memory_percent']:.0f}%) · Disk {s['disk_free_gb']:.0f} GB free of {s['disk_total_gb']:.0f} GB",
        ]
        top = s.get("top_memory") or []
        if top:
            lines.append("Using the most memory: " + ", ".join(f"{p['name']} ({p['memory_mb']:.0f} MB)"
                                                                for p in top[:4]))
        lines.append("GPU and temperature sensors aren't read yet, so I can't report those.")
        return AssistantReply("\n".join(lines), "command")


def strip_markup(text: str) -> str:
    """Plain-text version of a reply (for notifications and, later, speech)."""
    return text.replace("**", "") if text else text
