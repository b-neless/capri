"""CAPRI entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path


def _run_velopack_hooks() -> None:
    """Must run before anything else: handles Velopack install/update/uninstall hooks (and may exit)."""
    try:
        import velopack  # type: ignore[import-not-found]
    except Exception:
        return
    velopack.App().run()


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="CAPRI", description="CAPRI personal assistant")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--data-dir", help="use a different data folder (portable use and testing)")
    parser.add_argument("--safe-mode", action="store_true", help="start without overlay, hotkeys or update installs")
    parser.add_argument("--minimized", action="store_true", help="start in the system tray")
    parser.add_argument("--self-test", metavar="REPORT", help="run the automated self-test and write a JSON report")
    args, _unknown = parser.parse_known_args(argv)  # Velopack may append its own arguments
    return args


def main(argv: list[str] | None = None) -> int:
    _run_velopack_hooks()
    args = _parse_args(argv)

    from capri import REPO_SLUG, __version__

    if args.version:
        if sys.stdout is not None:  # windowed builds have no console
            print(f"CAPRI {__version__}")
        return 0

    from capri.app.container import build_container
    from capri.app.logging_setup import configure_logging
    from capri.app.paths import resolve_paths
    from capri.app.startup_guard import StartupGuard
    from capri.core.storage import DatabaseTooNewError
    from capri.services.updates.service import UpdateService
    from capri.services.updates.trusted_key import UPDATE_PUBLIC_KEY

    paths = resolve_paths(Path(args.data_dir) if args.data_dir else None)
    configure_logging(paths.logs_dir, console=not getattr(sys, "frozen", False))
    log = logging.getLogger("capri")
    log.info("Starting CAPRI %s (data: %s)", __version__, paths.root)

    guard = StartupGuard(paths.startup_state_file)
    safe_mode = args.safe_mode or guard.begin()
    credentials = None
    if args.self_test:
        from capri.core.security.credentials import MemoryCredentialStore

        credentials = MemoryCredentialStore()
    try:
        container = build_container(paths, safe_mode=safe_mode, credentials=credentials)
    except DatabaseTooNewError as exc:
        from capri.ui.app import show_fatal_error

        show_fatal_error("CAPRI needs an update", str(exc))
        return 2
    except Exception as exc:
        log.exception("CAPRI could not start")
        from capri.ui.app import show_fatal_error

        show_fatal_error("CAPRI could not start", f"{exc}\n\nDetails are in {paths.logs_dir}.")
        return 1

    def channel() -> str:
        return container.settings.updates.channel

    update_service = UpdateService(current_version=__version__, repo=REPO_SLUG, staging_dir=paths.updates_dir,
                                   public_key=UPDATE_PUBLIC_KEY, channel=channel)

    if args.self_test:
        from capri.ui.app import run_self_test

        return run_self_test(container, guard, update_service, Path(args.self_test))

    from capri.ui.app import run_gui

    minimized = args.minimized or container.settings.general.start_minimized
    return run_gui(container, guard=guard, update_service=update_service, minimized=minimized)


if __name__ == "__main__":
    raise SystemExit(main())
