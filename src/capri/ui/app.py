"""GUI lifecycle: single instance, theme, windows, tray, hotkeys, timers, updates and clean shutdown."""

from __future__ import annotations

import getpass
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from capri.app.startup_guard import StartupGuard
from capri.core.agent.assistant import strip_markup
from capri.core.clock import utcnow
from capri.services.updates.service import UpdateState, UpdateStatus
from capri.ui.main_window import MainWindow
from capri.ui.overlay_window import OverlayManager
from capri.ui.qt_bridge import QtBus, run_in_background
from capri.ui.theme import app_icon, apply_theme
from capri.ui.tray import Tray

log = logging.getLogger(__name__)

HEALTHY_AFTER_MS = 20_000


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"CAPRI-{user}-instance"


def ask_existing_instance_to_show() -> bool:
    """Return True if another CAPRI is running (it is asked to come to the front)."""
    socket = QLocalSocket()
    socket.connectToServer(_server_name())
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return True
    return False


def ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("CAPRI")
    app.setApplicationDisplayName("CAPRI")
    app.setOrganizationName("CAPRI")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    return app  # type: ignore[return-value]


class CapriApp:
    def __init__(self, container: Any, guard: StartupGuard, update_service: Any) -> None:
        self.c = container
        self.guard = guard
        self.updates = update_service
        self.app = ensure_app()
        self.palette = apply_theme(self.app, container.settings.appearance.theme)
        self.bus = QtBus(container.bus)
        self.overlay = OverlayManager(container, self.bus)
        self.window = MainWindow(container, self.bus, self.overlay, update_service)
        self.window.quit_app = self.quit
        self.tray = Tray(self.window, self.overlay, self.quit)
        self.window.tray = self.tray
        self._server: QLocalServer | None = None
        self._shutting_down = False
        self._update_signals_connected = False

        self.bus.event.connect(self._on_event)
        self.window.settings.theme_changed.connect(lambda name: apply_theme(self.app, name))
        self.window.settings.overlay_enabled_changed.connect(self.overlay.set_enabled)
        self.app.aboutToQuit.connect(self.shutdown)

        self._timers = QTimer()
        self._timers.setInterval(1000)
        self._timers.timeout.connect(self._tick_timers)
        self._update_timer = QTimer()
        self._update_timer.timeout.connect(self._auto_update)

    # -- startup --------------------------------------------------------------------------
    def start(self, *, minimized: bool = False, listen: bool = True) -> None:
        if listen:
            self._listen_for_second_instance()
        self.tray.show()
        self.overlay.sync()
        failures = self.window.register_hotkeys(self.overlay)
        if failures:
            log.warning("Hotkeys unavailable: %s", failures)
        startup = utcnow()
        for timer in self.c.timers.tick():
            missed = (startup - timer.due_at).total_seconds() > 5
            self.tray.notify("Timer finished" + (" while CAPRI was closed" if missed else ""), timer.title)
        self._timers.start()
        self._schedule_updates()
        self.window.command_centre.set_update_text(self.updates.status.message)
        self.window.settings.show_update_status(self.updates.status)
        QTimer.singleShot(HEALTHY_AFTER_MS, self.guard.mark_healthy)
        if minimized and self.tray.available():
            self.window.hide()
        else:
            self.window.show()

    def _listen_for_second_instance(self) -> None:
        name = _server_name()
        QLocalServer.removeServer(name)
        server = QLocalServer()
        if not server.listen(name):
            log.warning("Single-instance listener unavailable: %s", server.errorString())
            return
        server.newConnection.connect(lambda: self._on_second_instance(server))
        self._server = server

    def _on_second_instance(self, server: QLocalServer) -> None:
        connection = server.nextPendingConnection()
        if connection is not None:
            connection.disconnected.connect(connection.deleteLater)
        self.window.bring_to_front()

    # -- events ---------------------------------------------------------------------------
    def _on_event(self, topic: str, payload: Any) -> None:
        if self._shutting_down:
            return
        if topic == "counter.goal_reached":
            self.tray.notify("Goal reached", f"{payload.name} reached {payload.goal:g}!")
        elif topic == "timer.fired":
            self.tray.notify("Timer finished", payload.title)
        elif topic == "approval.requested" and not self.window.isVisible():
            self.tray.notify("CAPRI needs your approval", strip_markup(payload.summary))

    def _tick_timers(self) -> None:
        if self.c.closed:
            return
        try:
            self.c.timers.tick()
        except Exception:
            log.exception("Timer tick failed")

    # -- updates --------------------------------------------------------------------------
    def _schedule_updates(self) -> None:
        settings = self.c.settings.updates
        if self.c.safe_mode or not settings.auto_check or self.updates.status.state is UpdateState.UNSUPPORTED:
            return
        QTimer.singleShot(15_000, self._auto_update)
        self._update_timer.start(settings.check_interval_hours * 3600 * 1000)

    def _auto_update(self) -> None:
        settings = self.c.settings.updates
        if not settings.auto_check:
            return

        def work() -> UpdateStatus:
            status = self.updates.check()
            if status.available is not None and settings.auto_download:
                status = self.updates.download()
            return status

        run_in_background(work, self._show_update_status, lambda msg: log.warning("Update failed: %s", msg))

    def _show_update_status(self, status: UpdateStatus) -> None:
        self.window.settings.show_update_status(status)
        self.window.command_centre.set_update_text(status.message)
        if status.state is UpdateState.READY:
            self.tray.notify("Update ready", status.message)

    # -- shutdown -------------------------------------------------------------------------
    def quit(self) -> None:
        self.window.prepare_for_exit()
        self.app.quit()

    def shutdown(self) -> None:
        """Stop everything and close the data store. Safe to call more than once."""
        if self._shutting_down:
            return
        self._shutting_down = True
        self._timers.stop()
        self._update_timer.stop()
        self.window.prepare_for_exit()
        self.window.close()
        self.overlay.close()
        self.tray.hide()
        if self.updates.status.state is UpdateState.READY and not self.c.safe_mode:
            self.updates.apply_on_exit()
        self.bus.close()
        if self._server is not None:
            self._server.close()
        self.guard.mark_clean_exit()
        self.c.shutdown()


def run_gui(container: Any, *, guard: StartupGuard, update_service: Any, minimized: bool = False) -> int:
    app = ensure_app()
    if ask_existing_instance_to_show():
        log.info("CAPRI is already running; brought it to the front")
        container.shutdown()
        guard.mark_clean_exit()
        return 0
    capri = CapriApp(container, guard, update_service)
    capri.start(minimized=minimized)
    return int(app.exec())


def show_fatal_error(title: str, message: str) -> None:
    ensure_app()
    QMessageBox.critical(None, title, message)


def run_self_test(container: Any, guard: StartupGuard, update_service: Any, report: Path) -> int:
    """Exercise the packaged app end-to-end without user interaction (used by CI on the built exe)."""
    checks: dict[str, Any] = {}
    started = time.monotonic()
    ok = True

    def check(name: str, condition: bool, detail: Any = None) -> None:
        nonlocal ok
        checks[name] = {"ok": bool(condition), "detail": detail}
        ok = ok and bool(condition)

    try:
        capri = CapriApp(container, guard, update_service)
        capri.start(listen=False)
        say = container.assistant.handle
        check("create_counter", "Created" in say("create a counter called deaths").text)
        check("increment_counter", say("add one death").text.startswith("**Deaths**: 1"))
        check("overlay_widget", container.overlay.layout.widget_for_counter(container.counters.find("deaths").id)
              is not None)
        capri.app.processEvents()
        check("overlay_window", len(capri.overlay.windows()) >= 1)
        check("remember", "remember" in say("remember that I prefer short answers when gaming").text)
        check("recall", "short answers" in say("what do you remember about gaming").text)
        check("secret_rejected", say("remember my password is hunter2").error)
        check("approval_required", bool(say("delete the deaths counter").approvals))
        check("offline_mode", say("what is the meaning of life").source == "offline")
        for key in ("command", "conversation", "gaming", "memory", "system", "settings"):
            capri.window.show_page(key)
            capri.app.processEvents()
        check("pages", capri.window.current_page() == "settings")
        check("version", bool(container.version))
        check("velopack_present", _module_available("velopack"))
        check("keyring_present", _module_available("keyring"))
        capri.shutdown()
    except Exception as exc:  # pragma: no cover - reported in the JSON
        log.exception("Self-test crashed")
        check("no_crash", False, repr(exc))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"ok": ok, "version": container.version, "seconds": time.monotonic() - started,
                                  "checks": checks}, indent=2), encoding="utf-8")
    return 0 if ok else 1


def _module_available(name: str) -> bool:
    try:
        __import__(name)
    except Exception:
        return False
    return True
