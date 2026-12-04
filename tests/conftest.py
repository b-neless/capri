from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from capri.app.container import build_container  # noqa: E402
from capri.app.paths import AppPaths  # noqa: E402
from capri.core.events import EventBus  # noqa: E402
from capri.core.security.credentials import MemoryCredentialStore  # noqa: E402
from capri.core.storage import Database  # noqa: E402


class FakeClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


FAKE_SNAPSHOT = {
    "cpu_percent": 12.0, "cpu_count": 8, "memory_percent": 40.0, "memory_used_gb": 6.4, "memory_total_gb": 16.0,
    "disk_free_gb": 200.0, "disk_total_gb": 500.0, "uptime_hours": 5.0, "capri_memory_mb": 120.0,
    "capri_cpu_percent": 0.5, "top_memory": [{"name": "game.exe", "memory_mb": 4000.0}], "unavailable": [],
}


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def db() -> Database:
    database = Database(":memory:")
    database.migrate()
    yield database
    database.close()


@pytest.fixture
def bus() -> EventBus:
    return EventBus()


@pytest.fixture
def data_dir(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "capri-data")


@pytest.fixture
def make_container(data_dir: AppPaths):
    created = []

    def factory(**kwargs):
        kwargs.setdefault("credentials", MemoryCredentialStore())
        kwargs.setdefault("system_snapshot", lambda: dict(FAKE_SNAPSHOT))
        container = build_container(data_dir, **kwargs)
        created.append(container)
        return container

    yield factory
    for container in created:
        try:
            container.shutdown()
        except Exception:
            pass
