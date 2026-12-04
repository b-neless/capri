"""Settings: intelligence, behaviour, appearance, overlay & hotkeys, privacy & data, updates."""

from __future__ import annotations

import shutil
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from capri.app.settings import ProviderConfig
from capri.core.models.manager import PRESETS, credential_name
from capri.core.permissions.policy import AutonomyMode
from capri.services.updates.service import UpdateState, UpdateStatus
from capri.ui.qt_bridge import run_in_background
from capri.ui.widgets import page_header

MODE_LABELS = {"local": "Local only — nothing leaves this PC", "hybrid": "Hybrid — local first, cloud allowed",
               "cloud": "Cloud — use cloud models freely"}
PERFORMANCE_LABELS = {"balanced": "Balanced", "gaming": "Gaming — minimal background work, short replies",
                      "max_intelligence": "Maximum intelligence", "battery": "Battery saver"}


def _recommendation() -> str:
    try:
        import psutil

        ram = psutil.virtual_memory().total / 1024**3
    except Exception:
        return ""
    if ram < 12:
        size = "a small (1–4B parameter) model"
    elif ram < 24:
        size = "a 4–8B parameter model"
    elif ram < 48:
        size = "an 8–14B parameter model"
    else:
        size = "a 14–32B parameter model"
    return (f"This PC has {ram:.0f} GB of RAM — {size} is a good fit. Pick one that lists “tools” support in "
            "the Ollama library so CAPRI can act, not just chat.")


class SettingsPage(QWidget):
    theme_changed = Signal(str)
    overlay_enabled_changed = Signal(bool)

    def __init__(self, container: Any, update_service: Any) -> None:
        super().__init__()
        self._c = container
        self._updates = update_service
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.addWidget(page_header("Settings", "Changes save immediately unless a Save button is shown."))
        self.tabs = QTabWidget()
        self.tabs.addTab(self._intelligence_tab(), "Intelligence")
        self.tabs.addTab(self._general_tab(), "Behaviour")
        self.tabs.addTab(self._overlay_tab(), "Overlay & hotkeys")
        self.tabs.addTab(self._privacy_tab(), "Privacy & data")
        self.tabs.addTab(self._updates_tab(), "Updates")
        root.addWidget(self.tabs, 1)

    # -- helpers --------------------------------------------------------------------------
    def _save(self, mutate: Any) -> None:
        self._c.settings_store.update(mutate)

    @staticmethod
    def _tab() -> tuple[QWidget, QFormLayout]:
        widget = QWidget()
        form = QFormLayout(widget)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(12)
        return widget, form

    # -- intelligence ---------------------------------------------------------------------
    def _intelligence_tab(self) -> QWidget:
        widget, form = self._tab()
        explainer = QLabel("CAPRI's everyday commands work without a model. Connect one for open conversation and "
                           "multi-step tasks. Claude Code builds CAPRI; the model you choose here is what CAPRI "
                           "thinks with at runtime. Chat subscriptions (Claude.ai, ChatGPT) don't include API keys.")
        explainer.setWordWrap(True)
        explainer.setObjectName("Subtle")
        form.addRow(explainer)
        primary = self._c.settings.models.primary or ProviderConfig()
        self.provider = QComboBox()
        for kind, preset in PRESETS.items():
            self.provider.addItem(preset.label, kind)
        self.provider.setCurrentIndex(max(0, self.provider.findData(primary.kind)))
        self.provider.currentIndexChanged.connect(self._provider_changed)
        form.addRow("Provider", self.provider)
        self.base_url = QLineEdit(primary.base_url)
        form.addRow("Server address", self.base_url)
        model_row = QHBoxLayout()
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setCurrentText(primary.model)
        refresh = QPushButton("List models")
        refresh.clicked.connect(self._list_models)
        model_row.addWidget(self.model, 1)
        model_row.addWidget(refresh)
        form.addRow("Model", model_row)
        key_row = QHBoxLayout()
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("Stored in Windows Credential Manager, never in files")
        clear_key = QPushButton("Remove key")
        clear_key.clicked.connect(self._remove_key)
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(clear_key)
        form.addRow("API key", key_row)
        self.mode = QComboBox()
        for value, label in MODE_LABELS.items():
            self.mode.addItem(label, value)
        self.mode.setCurrentIndex(self.mode.findData(self._c.settings.models.mode))
        form.addRow("Privacy mode", self.mode)
        self.preset_help = QLabel("")
        self.preset_help.setWordWrap(True)
        self.preset_help.setObjectName("Subtle")
        form.addRow(self.preset_help)
        buttons = QHBoxLayout()
        test = QPushButton("Test connection")
        test.clicked.connect(self._test)
        save = QPushButton("Save")
        save.setObjectName("Primary")
        save.clicked.connect(self._save_model)
        buttons.addWidget(test)
        buttons.addWidget(save)
        buttons.addStretch(1)
        form.addRow(buttons)
        self.model_status = QLabel(self._c.models.describe())
        self.model_status.setWordWrap(True)
        form.addRow("Status", self.model_status)
        rec = QLabel(_recommendation())
        rec.setWordWrap(True)
        rec.setObjectName("Subtle")
        form.addRow(rec)
        self._provider_changed()
        return widget

    def _config(self) -> ProviderConfig:
        return ProviderConfig(kind=self.provider.currentData(), base_url=self.base_url.text().strip(),
                              model=self.model.currentText().strip())

    def _provider_changed(self) -> None:
        preset = PRESETS[self.provider.currentData()]
        self.base_url.setPlaceholderText(preset.default_url)
        self.api_key.setEnabled(preset.needs_key or preset.kind == "openai_compatible")
        has_key = bool(self._c.credentials.get(credential_name(preset.kind)))
        key_note = " An API key is saved." if has_key else (" Needs an API key." if preset.needs_key else "")
        self.preset_help.setText(preset.help + key_note)

    def _store_key(self) -> bool:
        key = self.api_key.text().strip()
        if not key:
            return True
        try:
            self._c.credentials.set(credential_name(self.provider.currentData()), key)
        except Exception as exc:
            QMessageBox.warning(self, "Key not saved", f"The key couldn't be stored securely: {exc}")
            return False
        self.api_key.clear()
        return True

    def _remove_key(self) -> None:
        self._c.credentials.delete(credential_name(self.provider.currentData()))
        self._provider_changed()

    def _list_models(self) -> None:
        if not self._store_key():
            return
        config = self._config()
        self.model_status.setText("Looking for models…")

        def done(models: list[str]) -> None:
            current = self.model.currentText()
            self.model.clear()
            self.model.addItems(models)
            self.model.setCurrentText(current or (models[0] if models else ""))
            self.model_status.setText(f"Found {len(models)} model(s)." if models else "No models found.")

        run_in_background(lambda: self._c.models.list_models(config), done,
                          lambda msg: self.model_status.setText(f"Couldn't list models: {msg}"))

    def _test(self) -> None:
        if not self._store_key():
            return
        config = self._config()
        self.model_status.setText("Testing…")
        run_in_background(lambda: self._c.models.test(config),
                          lambda result: self.model_status.setText(("✓ " if result[0] else "✗ ") + result[1]),
                          lambda msg: self.model_status.setText(f"✗ {msg}"))

    def _save_model(self) -> None:
        if not self._store_key():
            return
        config = self._config()
        mode = self.mode.currentData()

        def mutate(settings: Any) -> None:
            settings.models.primary = config
            settings.models.mode = mode

        self._save(mutate)
        self._provider_changed()
        self.model_status.setText("Saved. " + self._c.models.describe())

    # -- behaviour ------------------------------------------------------------------------
    def _general_tab(self) -> QWidget:
        widget, form = self._tab()
        g = self._c.settings.general
        autonomy = QComboBox()
        for mode in AutonomyMode:
            autonomy.addItem(mode.label, mode.value)
        autonomy.setCurrentIndex(autonomy.findData(g.autonomy_mode.value))
        autonomy.currentIndexChanged.connect(
            lambda _i: self._save(lambda s: setattr(s.general, "autonomy_mode", autonomy.currentData())))
        form.addRow("Autonomy", autonomy)
        note = QLabel("Deleting data, sending messages, purchases and other consequential actions always ask first, "
                      "in every mode. There is no mode that turns safety checks off.")
        note.setWordWrap(True)
        note.setObjectName("Subtle")
        form.addRow(note)
        performance = QComboBox()
        for value, label in PERFORMANCE_LABELS.items():
            performance.addItem(label, value)
        performance.setCurrentIndex(performance.findData(g.performance_mode))
        performance.currentIndexChanged.connect(
            lambda _i: self._save(lambda s: setattr(s.general, "performance_mode", performance.currentData())))
        form.addRow("Performance mode", performance)
        concise = QCheckBox("Prefer short replies")
        concise.setChecked(g.concise_replies)
        concise.toggled.connect(lambda v: self._save(lambda s: setattr(s.general, "concise_replies", v)))
        form.addRow(concise)
        tray = QCheckBox("Closing the window keeps CAPRI running in the system tray")
        tray.setChecked(g.close_to_tray)
        tray.toggled.connect(lambda v: self._save(lambda s: setattr(s.general, "close_to_tray", v)))
        form.addRow(tray)
        minimized = QCheckBox("Start minimised to the tray")
        minimized.setChecked(g.start_minimized)
        minimized.toggled.connect(lambda v: self._save(lambda s: setattr(s.general, "start_minimized", v)))
        form.addRow(minimized)
        theme = QComboBox()
        theme.addItem("Dark", "dark")
        theme.addItem("Light", "light")
        theme.setCurrentIndex(theme.findData(self._c.settings.appearance.theme))

        def set_theme(_i: int) -> None:
            self._save(lambda s: setattr(s.appearance, "theme", theme.currentData()))
            self.theme_changed.emit(theme.currentData())

        theme.currentIndexChanged.connect(set_theme)
        form.addRow("Theme", theme)
        animations = QCheckBox("Animate CAPRI's presence orb (turn off for lowest GPU use)")
        animations.setChecked(self._c.settings.appearance.animations)
        animations.toggled.connect(lambda v: self._save(lambda s: setattr(s.appearance, "animations", v)))
        form.addRow(animations)
        return widget

    # -- overlay & hotkeys ----------------------------------------------------------------
    def _overlay_tab(self) -> QWidget:
        widget, form = self._tab()
        enabled = QCheckBox("Enable the on-screen overlay")
        enabled.setChecked(self._c.settings.overlay.enabled)

        def set_enabled(value: bool) -> None:
            self._save(lambda s: setattr(s.overlay, "enabled", value))
            self.overlay_enabled_changed.emit(value)

        enabled.toggled.connect(set_enabled)
        form.addRow(enabled)
        opacity = QSlider(Qt.Orientation.Horizontal)
        opacity.setRange(20, 100)
        opacity.setValue(int(self._c.overlay.layout.opacity * 100))
        opacity.valueChanged.connect(lambda v: self._c.overlay.set_opacity(v / 100))
        form.addRow("Overlay opacity", opacity)
        info = QLabel("The overlay shows over windowed and borderless-fullscreen games. Exclusive fullscreen and "
                      "some protected apps don't allow overlays — switch the game to borderless if it's hidden.")
        info.setWordWrap(True)
        info.setObjectName("Subtle")
        form.addRow(info)
        h = self._c.settings.hotkeys
        for label, value in (("Show / hide overlay", h.toggle_overlay), ("Open CAPRI", h.show_capri),
                             ("Emergency stop", h.emergency_stop)):
            form.addRow(label, QLabel(f"<b>{value}</b>"))
        hotkeys = QCheckBox("Enable global hotkeys (applies on next start)")
        hotkeys.setChecked(h.enabled)
        hotkeys.toggled.connect(lambda v: self._save(lambda s: setattr(s.hotkeys, "enabled", v)))
        form.addRow(hotkeys)
        return widget

    # -- privacy & data -------------------------------------------------------------------
    def _privacy_tab(self) -> QWidget:
        widget, form = self._tab()
        store = QCheckBox("Keep conversation history on this PC")
        store.setChecked(self._c.settings.privacy.store_conversations)
        store.toggled.connect(lambda v: self._save(lambda s: setattr(s.privacy, "store_conversations", v)))
        form.addRow(store)
        where = QLabel(f"Your data lives in <b>{self._c.paths.root}</b>. Updates and reinstalls never touch it. "
                       "Uninstalling CAPRI leaves it in place so nothing is lost by accident.")
        where.setWordWrap(True)
        form.addRow(where)
        row = QHBoxLayout()
        open_folder = QPushButton("Open data folder")
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._c.paths.root))))
        backup = QPushButton("Back up now")
        backup.clicked.connect(self._backup)
        clear_chats = QPushButton("Delete conversation history")
        clear_chats.setObjectName("Danger")
        clear_chats.clicked.connect(self._clear_conversations)
        for button in (open_folder, backup, clear_chats):
            row.addWidget(button)
        row.addStretch(1)
        form.addRow(row)
        telemetry = QLabel("CAPRI sends no telemetry. Network access happens only for update checks and the model "
                           "provider you configure.")
        telemetry.setWordWrap(True)
        telemetry.setObjectName("Subtle")
        form.addRow(telemetry)
        return widget

    def _backup(self) -> None:
        path = self._c.db.backup("manual")
        QMessageBox.information(self, "Backup", f"Saved a backup to {path}" if path else "Backup isn't available.")

    def _clear_conversations(self) -> None:
        if QMessageBox.question(self, "Delete history", "Delete all saved conversations?") == \
                QMessageBox.StandardButton.Yes:
            self._c.conversations.delete_all()

    # -- updates --------------------------------------------------------------------------
    def _updates_tab(self) -> QWidget:
        widget, form = self._tab()
        form.addRow("Installed version", QLabel(f"<b>CAPRI {self._c.version}</b>"))
        channel = QComboBox()
        channel.addItem("Stable", "stable")
        channel.addItem("Beta (early, less tested)", "beta")
        channel.setCurrentIndex(channel.findData(self._c.settings.updates.channel))
        channel.currentIndexChanged.connect(
            lambda _i: self._save(lambda s: setattr(s.updates, "channel", channel.currentData())))
        form.addRow("Channel", channel)
        auto = QCheckBox("Check and download updates automatically")
        auto.setChecked(self._c.settings.updates.auto_check)

        def set_auto(value: bool) -> None:
            def mutate(s: Any) -> None:
                s.updates.auto_check = value
                s.updates.auto_download = value
            self._save(mutate)

        auto.toggled.connect(set_auto)
        form.addRow(auto)
        self.update_status = QLabel(self._updates.status.message)
        self.update_status.setWordWrap(True)
        form.addRow("Status", self.update_status)
        self.update_progress = QProgressBar()
        self.update_progress.setVisible(False)
        form.addRow(self.update_progress)
        row = QHBoxLayout()
        self.check_button = QPushButton("Check for updates")
        self.check_button.clicked.connect(self.check_updates)
        self.restart_button = QPushButton("Restart to update")
        self.restart_button.setObjectName("Primary")
        self.restart_button.setEnabled(False)
        self.restart_button.clicked.connect(self._restart_to_update)
        row.addWidget(self.check_button)
        row.addWidget(self.restart_button)
        row.addStretch(1)
        form.addRow(row)
        how = QLabel("Updates are verified (signed feed + SHA-256) before installing, and install when CAPRI next "
                     "restarts — never in the middle of a game or task. Your data is kept.")
        how.setWordWrap(True)
        how.setObjectName("Subtle")
        form.addRow(how)
        free = shutil.disk_usage(self._c.paths.root).free / 1024**3
        form.addRow("Free space", QLabel(f"{free:.0f} GB"))
        return widget

    def show_update_status(self, status: UpdateStatus) -> None:
        self.update_status.setText(status.message)
        downloading = status.state is UpdateState.DOWNLOADING
        self.update_progress.setVisible(downloading)
        self.update_progress.setValue(status.progress)
        self.restart_button.setEnabled(status.state is UpdateState.READY)
        self.check_button.setEnabled(status.state not in (UpdateState.CHECKING, UpdateState.DOWNLOADING,
                                                          UpdateState.UNSUPPORTED))

    def check_updates(self) -> None:
        self.check_button.setEnabled(False)
        auto_download = self._c.settings.updates.auto_download

        def work() -> UpdateStatus:
            status = self._updates.check()
            if status.available is not None and auto_download:
                status = self._updates.download()
            return status

        run_in_background(work, self.show_update_status,
                          lambda msg: self.update_status.setText(f"Update check failed: {msg}"))

    def _restart_to_update(self) -> None:
        answer = QMessageBox.question(self, "Restart CAPRI", "Restart CAPRI now to install the update?")
        if answer == QMessageBox.StandardButton.Yes:
            window = self.window()
            prepare = getattr(window, "prepare_for_exit", None)
            if callable(prepare):
                prepare()
            self._updates.restart_now()
