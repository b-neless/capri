import pytest

from capri.core.counters import (
    CounterError,
    CounterExistsError,
    CounterNotFoundError,
    CounterPausedError,
    CounterService,
)
from capri.core.counters.names import best_match, display_name, name_key
from capri.core.storage import Database


@pytest.fixture
def svc(db, bus, clock):
    return CounterService(db, bus, clock)


def test_names_normalise():
    assert name_key("my death counter") == "death"
    assert name_key("Deaths") == "death"
    assert name_key("the enemies") == "enemy"
    assert name_key("Boss") == "boss"
    assert name_key("matches won") == "matches won"
    assert display_name("  diamonds!! ") == "Diamonds"
    assert best_match("diamond", [(1, "diamond"), (2, "death")]) == 1
    assert best_match("d", [(1, "diamond"), (2, "death")]) is None


def test_create_adjust_and_lookup(svc):
    counter = svc.create("diamonds")
    assert counter.name == "Diamonds" and counter.value == 0
    with pytest.raises(CounterExistsError):
        svc.create("Diamond")
    svc.adjust(counter.id, 3)
    svc.adjust(counter.id, -1)
    assert svc.find("my diamonds").value == 2
    with pytest.raises(CounterNotFoundError):
        svc.resolve("emeralds")


def test_undo_reset_and_set(svc):
    c = svc.create("deaths")
    for _ in range(3):
        svc.increment(c.id)
    svc.reset(c.id)
    assert svc.get(c.id).value == 0
    svc.undo_last(c.id)  # undo the reset
    assert svc.get(c.id).value == 3
    svc.set_value(c.id, 10)
    assert svc.get(c.id).value == 10
    svc.undo_last(c.id)
    assert svc.get(c.id).value == 3
    history = svc.history(c.id)
    assert [e.kind for e in history][:2] == ["set", "reset"]
    assert all(e.undone_at is not None for e in history[:2])


def test_values_are_reconstructed_from_events(tmp_path, bus, clock):
    db = Database(tmp_path / "c.db")
    db.migrate()
    svc = CounterService(db, bus, clock)
    c = svc.create("kills")
    svc.adjust(c.id, 5)
    db.close()
    reopened = Database(tmp_path / "c.db")
    reopened.migrate()
    assert CounterService(reopened, bus, clock).find("kills").value == 5
    reopened.close()


def test_pause_blocks_changes(svc):
    c = svc.create("wins")
    svc.set_paused(c.id, True)
    with pytest.raises(CounterPausedError):
        svc.adjust(c.id, 1)
    svc.set_paused(c.id, False)
    assert svc.adjust(c.id, 1).value == 1


def test_sessions_rates_and_lifetime(svc, clock):
    c = svc.create("xp")
    svc.adjust(c.id, 100)
    clock.advance(minutes=30)
    svc.adjust(c.id, 200)
    stats = svc.stats(c.id)
    assert stats.session_total == 300
    assert stats.rate_per_hour == pytest.approx(600)
    assert stats.average_interval_s == pytest.approx(1800)
    svc.new_session(c.id)
    clock.advance(minutes=10)
    svc.adjust(c.id, 50)
    stats = svc.stats(c.id)
    assert stats.session_total == 50
    assert stats.lifetime_total == 350
    assert stats.counter.value == 350
    svc.reset(c.id)
    assert svc.stats(c.id).lifetime_total == 350  # resets don't erase lifetime totals


def test_goal_event(svc, bus):
    reached = []
    bus.subscribe("counter.goal_reached", lambda _t, counter: reached.append(counter.value))
    c = svc.create("diamonds", goal=3)
    svc.adjust(c.id, 2)
    assert reached == []
    svc.adjust(c.id, 2)
    assert reached == [4]
    svc.adjust(c.id, 1)
    assert reached == [4]


def test_rejects_bad_numbers(svc):
    c = svc.create("gold")
    with pytest.raises(CounterError):
        svc.adjust(c.id, float("inf"))
    with pytest.raises(CounterError):
        svc.create("   ")


def test_delete_removes_events(svc, db):
    c = svc.create("temp")
    svc.adjust(c.id, 1)
    svc.delete(c.id)
    assert db.scalar("SELECT COUNT(*) FROM counter_events") == 0
    assert svc.list_counters() == []


def test_export_contains_full_history(svc):
    c = svc.create("deaths")
    svc.adjust(c.id, 1)
    svc.adjust(c.id, 1)
    exported = svc.export(c.id)
    assert exported["counter"]["value"] == 2
    assert len(exported["events"]) == 2
    assert len(exported["sessions"]) == 1
