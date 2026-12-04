"""UI tests (run on CI with PySide6 + pytest-qt, offscreen)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt  # noqa: E402


def test_window_builds_and_every_page_opens(capri_app, qtbot):
    window = capri_app.window
    assert window.windowTitle() == "CAPRI"
    for key in ("command", "conversation", "gaming", "memory", "system", "settings"):
        window.show_page(key)
        qtbot.wait(10)
        assert window.current_page() == key


def test_chat_creates_counter_and_overlay_shows_it(capri_app, qtbot):
    page = capri_app.window.conversation
    page.send("create a counter called deaths")
    qtbot.waitUntil(lambda: "Created" in page.last_capri_text(), timeout=5000)
    page.send("add one death")
    qtbot.waitUntil(lambda: page.last_capri_text().startswith("**Deaths**: 1"), timeout=5000)
    qtbot.waitUntil(lambda: capri_app.window.gaming.table.rowCount() == 1, timeout=2000)
    assert capri_app.window.gaming.table.item(0, 1).text() == "1"
    qtbot.waitUntil(lambda: len(capri_app.overlay.windows()) == 1, timeout=2000)
    overlay = capri_app.overlay.windows()[0]
    image = overlay.grab().toImage()
    assert not image.isNull()
    assert overlay.widgets_here()


def test_overlay_edit_mode_and_hide(capri_app, qtbot):
    c = capri_app.c
    counter = c.counters.create("kills")
    c.overlay.show_counter(counter.id, True)
    qtbot.waitUntil(lambda: len(capri_app.overlay.windows()) == 1, timeout=2000)
    window = capri_app.overlay.windows()[0]
    assert window.windowFlags() & Qt.WindowType.WindowTransparentForInput
    capri_app.overlay.set_edit_mode(True)
    assert not (window.windowFlags() & Qt.WindowType.WindowTransparentForInput)
    capri_app.overlay.set_edit_mode(False)
    c.overlay.set_visible(False)
    qtbot.waitUntil(lambda: capri_app.overlay.windows() == [], timeout=2000)


def test_gaming_buttons_change_counter(capri_app, qtbot):
    c = capri_app.c
    counter = c.counters.create("wins")
    gaming = capri_app.window.gaming
    gaming.refresh()
    buttons = gaming.table.cellWidget(0, 7)
    plus = buttons.layout().itemAt(0).widget()
    qtbot.mouseClick(plus, Qt.MouseButton.LeftButton)
    assert c.counters.get(counter.id).value == 1


def test_approval_card_runs_only_the_approved_action(capri_app, qtbot):
    c = capri_app.c
    c.counters.create("temp")
    page = capri_app.window.conversation
    page.send("delete the temp counter")
    qtbot.waitUntil(lambda: bool(c.approvals.pending()), timeout=5000)
    from capri.ui.widgets import ApprovalCard

    cards = page.findChildren(ApprovalCard)
    assert len(cards) == 1
    qtbot.mouseClick(cards[0].approve_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: c.counters.find("temp") is None, timeout=5000)


def test_settings_saves_model_choice(capri_app, qtbot):
    settings = capri_app.window.settings
    settings.provider.setCurrentIndex(settings.provider.findData("ollama"))
    settings.model.setCurrentText("qwen3")
    settings._save_model()
    assert capri_app.c.settings.models.primary.model == "qwen3"
    assert "Ollama" in capri_app.c.models.describe()


def test_memory_page_lists_memories(capri_app, qtbot):
    capri_app.c.memory.remember("My base is at 120, 64, -300")
    page = capri_app.window.memory
    qtbot.waitUntil(lambda: page.table.rowCount() == 1, timeout=2000)
    page.search.setText("base")
    qtbot.waitUntil(lambda: page.table.rowCount() == 1, timeout=2000)


def test_self_test_mode_passes(make_container, update_service, tmp_path):
    from capri.app.startup_guard import StartupGuard
    from capri.ui.app import run_self_test

    report = tmp_path / "report.json"
    code = run_self_test(make_container(), StartupGuard(tmp_path / "s.json"), update_service, report)
    data = json.loads(report.read_text())
    failing = {k: v for k, v in data["checks"].items() if not v["ok"] and k not in ("velopack_present",
                                                                                   "keyring_present")}
    assert failing == {}
    assert code in (0, 1)
