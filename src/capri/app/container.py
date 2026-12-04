"""Wires CAPRI's services together. Qt-free, so the whole engine runs headless in tests."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from capri import __version__
from capri.app.paths import AppPaths
from capri.app.settings import Settings, SettingsStore
from capri.core.agent.assistant import Assistant, AssistantDeps
from capri.core.audit import AuditLog
from capri.core.cancellation import TaskRegistry
from capri.core.conversation import ConversationStore
from capri.core.counters import CounterService
from capri.core.events import EventBus
from capri.core.memory import MemoryService
from capri.core.models.http import HttpTransport, RequestsTransport
from capri.core.models.manager import ModelManager
from capri.core.overlay import OverlayController
from capri.core.permissions import ApprovalBroker, PermissionEngine
from capri.core.security.credentials import CredentialStore, KeyringCredentialStore
from capri.core.storage import Database
from capri.core.timers import TimerService
from capri.core.tools import ToolExecutor, ToolRegistry
from capri.core.tools.builtin import ToolDeps, build_builtin_tools

log = logging.getLogger(__name__)


@dataclass
class Container:
    paths: AppPaths
    settings_store: SettingsStore
    db: Database
    bus: EventBus
    counters: CounterService
    memory: MemoryService
    overlay: OverlayController
    timers: TimerService
    conversations: ConversationStore
    audit: AuditLog
    approvals: ApprovalBroker
    permissions: PermissionEngine
    registry: ToolRegistry
    executor: ToolExecutor
    tasks: TaskRegistry
    credentials: CredentialStore
    models: ModelManager
    assistant: Assistant
    safe_mode: bool = False
    version: str = __version__
    closed: bool = False

    @property
    def settings(self) -> Settings:
        return self.settings_store.current

    def shutdown(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.tasks.cancel_all("shutting down")
        self.executor.shutdown()
        self.db.close()


def build_container(
    paths: AppPaths,
    *,
    safe_mode: bool = False,
    credentials: CredentialStore | None = None,
    transport_factory: Callable[[], HttpTransport] | None = None,
    system_snapshot: Callable[[], dict[str, Any]] | None = None,
) -> Container:
    paths.ensure()
    settings_store = SettingsStore(paths.settings_file)
    db = Database(paths.database, backups_dir=paths.backups_dir)
    applied = db.migrate()
    if applied:
        log.info("Database migrated to schema %s", applied[-1])
    bus = EventBus()
    counters = CounterService(db, bus)
    memory = MemoryService(db, bus)
    memory.purge_expired()
    overlay = OverlayController(db, bus)
    timers = TimerService(db, bus)
    conversations = ConversationStore(db, enabled=lambda: settings_store.current.privacy.store_conversations)
    audit = AuditLog(db)
    audit.prune()
    approvals = ApprovalBroker(bus)
    permissions = PermissionEngine(lambda: settings_store.current.general.autonomy_mode)
    if system_snapshot is None:
        from capri.services.system_info import snapshot

        system_snapshot = snapshot
    registry = ToolRegistry()
    registry.register_all(build_builtin_tools(ToolDeps(counters, memory, overlay, timers, system_snapshot)))
    executor = ToolExecutor(registry, permissions, approvals, audit)
    tasks = TaskRegistry()
    credentials = credentials or KeyringCredentialStore()
    models = ModelManager(lambda: settings_store.current, transport_factory or RequestsTransport, credentials)
    assistant = Assistant(AssistantDeps(
        settings=lambda: settings_store.current, registry=registry, executor=executor, approvals=approvals,
        counters=counters, memory=memory, overlay=overlay, timers=timers, conversations=conversations,
        models=models, tasks=tasks,
    ))
    return Container(
        paths=paths, settings_store=settings_store, db=db, bus=bus, counters=counters, memory=memory,
        overlay=overlay, timers=timers, conversations=conversations, audit=audit, approvals=approvals,
        permissions=permissions, registry=registry, executor=executor, tasks=tasks, credentials=credentials,
        models=models, assistant=assistant, safe_mode=safe_mode,
    )
