"""System tray icon, menu and notifications."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from capri.ui.theme import app_icon

STATE_TIPS = {"idle": "CAPRI — ready", "thinking": "CAPRI — thinking", "executing": "CAPRI — working",
              "waiting": "CAPRI — waiting for your approval", "error": "CAPRI — needs attention",
              "safe": "CAPRI — safe mode"}


class Tray:
    def __init__(self, window: Any, overlay_manager: Any, quit_app: Callable[[], None]) -> None:
        self._window = window
        self._quit_app = quit_app
        self.icon = QSystemTrayIcon(app_icon())
        self.icon.setToolTip("CAPRI")
        menu = QMenu()
        self._actions: list[QAction] = []

        def add(label: str, handler: Callable[[], None]) -> QAction:
            action = QAction(label, menu)
            action.triggered.connect(handler)
            menu.addAction(action)
            self._actions.append(action)
            return action

        add("Open CAPRI", window.bring_to_front)
        add("Show / hide overlay", overlay_manager.toggle)
        add("Edit overlay layout", lambda: overlay_manager.set_edit_mode(not overlay_manager.edit_mode))
        menu.addSeparator()
        add("Stop everything", window.emergency_stop)
        menu.addSeparator()
        add("Quit CAPRI", self.quit)
        self._menu = menu
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)

    def available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        if self.available():
            self.icon.show()

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._window.bring_to_front()

    def set_state(self, state: str) -> None:
        self.icon.setToolTip(STATE_TIPS.get(state, "CAPRI"))

    def notify(self, title: str, message: str) -> None:
        if self.icon.isVisible() and QSystemTrayIcon.supportsMessages():
            self.icon.showMessage(title, message, app_icon(), 6000)

    def quit(self) -> None:
        self._quit_app()

    def hide(self) -> None:
        self.icon.hide()
