"""PyInstaller entry point for CAPRI.exe.

Windowed builds have no console, so an unexpected crash is written to a crash
log next to the normal logs instead of a blocking traceback dialog.
"""

import sys
import traceback


def _crash_log(exc: BaseException) -> None:
    try:
        from capri.app.paths import default_data_root

        logs = default_data_root() / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "crash.log").write_text("".join(traceback.format_exception(exc)), encoding="utf-8")
    except Exception:
        pass


if __name__ == "__main__":
    try:
        from capri.main import main

        code = main()
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - last-resort crash handler
        _crash_log(exc)
        code = 1
    sys.exit(code)
