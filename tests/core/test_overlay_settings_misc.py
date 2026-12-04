import json

import pytest
from pydantic import ValidationError

from capri.app.settings import SettingsStore
from capri.app.startup_guard import StartupGuard
from capri.core.counters import CounterService
from capri.core.overlay import OverlayController, OverlayWidget, WidgetKind
from capri.core.overlay.controller import OverlayError
from capri.core.timers import TimerService


def test_overlay_widgets_follow_commands_and_persist(db, bus):
    counters = CounterService(db, bus)
    overlay = OverlayController(db, bus)
    changes = []
    bus.subscribe("overlay.changed", lambda _t, layout: changes.append(layout))
    c = counters.create("kills")
    widget = overlay.show_counter(c.id, anchor="top left")
    assert widget.anchor == "top_left"
    overlay.configure(widget.id, color="red", scale=2, show_label=False)
    with pytest.raises(OverlayError):
        overlay.configure(widget.id, color="sparkly")
    assert changes
    reloaded = OverlayController(db, bus).layout.widget_for_counter(c.id)
    assert reloaded.style.color == "#FF4D5E" and reloaded.style.font_size == 44 and not reloaded.style.show_label
    counters.delete(c.id)
    assert overlay.layout.widget_for_counter(c.id) is None


def test_overlay_schema_rejects_bad_specs():
    with pytest.raises(ValidationError):
        OverlayWidget(kind=WidgetKind.TEXT, anchor="somewhere")
    with pytest.raises(ValidationError):
        OverlayWidget(kind=WidgetKind.TEXT, text="x" * 500)


def test_timer_widget_removed_when_timer_finishes(db, bus):
    overlay = OverlayController(db, bus)
    timers = TimerService(db, bus)
    timer = timers.start(60, "tea")
    overlay.show_timer(timer.id, timer.title)
    assert len(overlay.layout.widgets) == 1
    timers.cancel(timer.id)
    assert overlay.layout.widgets == []


def test_settings_roundtrip_and_corruption(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    store.update(lambda s: setattr(s.appearance, "theme", "light"))
    data = json.loads(path.read_text())
    data["future_key"] = {"x": 1}
    path.write_text(json.dumps(data))
    assert SettingsStore(path).current.appearance.theme == "light"
    path.write_text("{not json")
    assert SettingsStore(path).current.appearance.theme == "dark"
    assert path.with_suffix(".corrupt.json").exists()
    with pytest.raises(ValidationError):
        store.update(lambda s: setattr(s.models, "max_steps", 999))


def test_startup_guard_enters_safe_mode_after_repeated_crashes(tmp_path):
    guard = StartupGuard(tmp_path / "state.json")
    assert guard.begin() is False
    assert guard.begin() is False  # previous start never became healthy
    assert guard.begin() is False
    assert guard.begin() is True
    guard.mark_healthy()
    assert guard.begin() is False
