"""CAPRI's main window: sidebar navigation, pages, presence, tray behaviour and global hotkeys."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from capri.ui.hotkeys import GlobalHotkeys
from capri.ui.pages.command_centre import CommandCentrePage
from capri.ui.pages.conversation import ConversationPage
from capri.ui.pages.gaming import GamingPage
from capri.ui.pages.memory import MemoryPage
from capri.ui.pages.settings import SettingsPage
from capri.ui.pages.system import SystemPage
from capri.ui.theme import app_icon
from capri.ui.widgets import PresenceOrb

log = logging.getLogger(__name__)

PAGES = [("command", "Command Centre"), ("conversation", "Conversation"), ("gaming", "Gaming"),
         ("memory", "Memory"), ("system", "System"), ("settings", "Settings")]
STATE_TEXT = {"idle": "Ready", "thinking": "Thinking…", "executing": "Working…", "waiting": "Waiting for approval",
              "error": "Something needs attention", "paused": "Paused", "safe": "Safe mode"}


class MainWindow(QMainWindow):
    def __init__(self, container: Any, qt_bus: Any, overlay_manager: Any, update_service: Any) -> None:
        super().__init__()
        self._c = container
        self._quitting = False
        self.tray: Any = None
        self.quit_app: Any = None
        self.hotkeys = GlobalHotkeys()
        self.setWindowTitle("CAPRI")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(QSize(980, 640))
        self.resize(1180, 760)

        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(0, 22, 0, 16)
        brand = QLabel("CAPRI")
        brand.setObjectName("Brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(brand)
        side.addSpacing(18)
        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        for key, label in PAGES:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.nav.addItem(item)
        side.addWidget(self.nav, 1)
        presence = QHBoxLayout()
        presence.setContentsMargins(16, 0, 16, 0)
        self.orb = PresenceOrb()
        self.orb.set_animated(container.settings.appearance.animations)
        self.state_label = QLabel("Ready")
        self.state_label.setObjectName("Subtle")
        presence.addWidget(self.orb)
        presence.addWidget(self.state_label, 1)
        side.addLayout(presence)
        version = QLabel(f"v{container.version}")
        version.setObjectName("Subtle")
        version.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(version)
        layout.addWidget(sidebar)

        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        self.command_centre = CommandCentrePage(container, qt_bus, overlay_manager, self.emergency_stop)
        self.conversation = ConversationPage(container, self.set_presence)
        self.gaming = GamingPage(container, qt_bus, overlay_manager)
        self.memory = MemoryPage(container, qt_bus)
        self.system = SystemPage(container)
        self.settings = SettingsPage(container, update_service)
        for key, page in (("command", self.command_centre), ("conversation", self.conversation),
                          ("gaming", self.gaming), ("memory", self.memory), ("system", self.system),
                          ("settings", self.settings)):
            self.pages[key] = page
            self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.command_centre.navigate.connect(self.show_page)
        self.conversation.open_settings.connect(lambda: self.show_page("settings"))
        self.show_page("conversation" if not container.counters.list_counters() else "command")
        if container.safe_mode:
            self.set_presence("safe")

    # -- navigation & presence ------------------------------------------------------------
    def show_page(self, key: str) -> None:
        keys = [k for k, _ in PAGES]
        if key in keys:
            self.nav.setCurrentRow(keys.index(key))

    def current_page(self) -> str:
        return PAGES[self.stack.currentIndex()][0]

    def set_presence(self, state: str) -> None:
        self.orb.set_state(state)
        self.state_label.setText(STATE_TEXT.get(state, state.title()))
        if self.tray is not None:
            self.tray.set_state(state)

    def bring_to_front(self) -> None:
        self.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def emergency_stop(self) -> None:
        stopped = self._c.assistant.stop_all()
        overlay_manager = getattr(self.gaming, "_overlay_manager", None)
        if overlay_manager is not None and overlay_manager.edit_mode:
            overlay_manager.set_edit_mode(False)
        self._c.audit.record(actor="user", action="emergency_stop", decision="n/a", outcome="ok",
                             detail=f"{stopped} task(s)/approval(s) cancelled")
        self.set_presence("idle")
        if self.tray is not None:
            self.tray.notify("CAPRI stopped", "All running tasks were cancelled." if stopped else "Nothing was running.")

    # -- hotkeys --------------------------------------------------------------------------
    def register_hotkeys(self, overlay_manager: Any) -> list[str]:
        settings = self._c.settings.hotkeys
        if not settings.enabled or self._c.safe_mode or not GlobalHotkeys.supported():
            return []
        self.hotkeys.attach(int(self.winId()))
        self.hotkeys.register(settings.toggle_overlay, overlay_manager.toggle)
        self.hotkeys.register(settings.show_capri, self.bring_to_front)
        self.hotkeys.register(settings.emergency_stop, self.emergency_stop)
        return self.hotkeys.failures

    def nativeEvent(self, event_type: Any, message: Any) -> Any:  # noqa: N802
        try:
            if bytes(event_type) == b"windows_generic_MSG" and self.hotkeys.handle_native(int(message)):
                return True, 0
        except Exception:
            log.debug("nativeEvent handling failed", exc_info=True)
        return super().nativeEvent(event_type, message)

    # -- lifecycle ------------------------------------------------------------------------
    def prepare_for_exit(self) -> None:
        self._quitting = True
        self.hotkeys.unregister_all()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._quitting:
            event.accept()
            return
        tray_ok = self.tray is not None and self.tray.available()
        if self._c.settings.general.close_to_tray and tray_ok:
            event.ignore()
            self.hide()
            if not self._c.settings.general.tray_notice_shown:
                self.tray.notify("CAPRI is still running", "Counters, timers and the overlay keep working. "
                                 "Right-click the tray icon to quit.")
                self._c.settings_store.update(lambda s: setattr(s.general, "tray_notice_shown", True))
            return
        event.accept()
        if self.quit_app is not None:
            self.quit_app()
