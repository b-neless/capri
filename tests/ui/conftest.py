import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def update_service(tmp_path):
    from capri.services.updates.service import UpdateService

    return UpdateService(current_version="0.1.0", repo="b-neless/capri", staging_dir=tmp_path / "updates",
                         public_key="", channel=lambda: "stable")


@pytest.fixture
def capri_app(make_container, update_service, tmp_path, qtbot):
    from capri.app.startup_guard import StartupGuard
    from capri.ui.app import CapriApp

    container = make_container()
    app = CapriApp(container, StartupGuard(tmp_path / "startup.json"), update_service)
    app.start(listen=False)
    qtbot.addWidget(app.window)
    yield app
    app.window.prepare_for_exit()
    app.overlay.close()
    app.bus.close()
