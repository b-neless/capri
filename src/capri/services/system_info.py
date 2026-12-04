"""Measured system information via psutil. Reports only what is actually available."""

from __future__ import annotations

import os
import sys
import time
from typing import Any

_GB = 1024**3


def _system_drive() -> str:
    if sys.platform == "win32":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def snapshot(top_n: int = 5) -> dict[str, Any]:
    import psutil

    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(_system_drive())
    processes = []
    for proc in psutil.process_iter(["name", "memory_info"]):
        try:
            info = proc.info
            if info.get("memory_info") is None:
                continue
            processes.append((info.get("name") or "?", info["memory_info"].rss))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    processes.sort(key=lambda item: item[1], reverse=True)
    own = psutil.Process()
    data: dict[str, Any] = {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "cpu_count": psutil.cpu_count(logical=True),
        "memory_percent": memory.percent,
        "memory_used_gb": (memory.total - memory.available) / _GB,
        "memory_total_gb": memory.total / _GB,
        "disk_free_gb": disk.free / _GB,
        "disk_total_gb": disk.total / _GB,
        "uptime_hours": (time.time() - psutil.boot_time()) / 3600,
        "capri_memory_mb": own.memory_info().rss / 1024**2,
        "capri_cpu_percent": own.cpu_percent(interval=None),
        "top_memory": [{"name": name, "memory_mb": rss / 1024**2} for name, rss in processes[:top_n]],
        "unavailable": ["gpu_usage", "gpu_temperature", "cpu_temperature"],
    }
    battery = getattr(psutil, "sensors_battery", lambda: None)()
    if battery is not None:
        data["battery_percent"] = battery.percent
        data["battery_plugged_in"] = battery.power_plugged
    return data
