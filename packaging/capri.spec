# PyInstaller spec for CAPRI. Produces a *directory* build (dist/CAPRI/CAPRI.exe) because
# Velopack packages and delta-updates a folder of files; the user still downloads one CAPRI.exe.
# Build: pyinstaller packaging/capri.spec --noconfirm   (after: python packaging/make_version_info.py)
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent  # noqa: F821 - provided by PyInstaller
SRC = ROOT / "src"
ASSETS = SRC / "capri" / "assets"
VERSION_FILE = ROOT / "build" / "version_info.txt"

hidden = collect_submodules("capri") + collect_submodules("keyring.backends")
datas = [(str(ASSETS), "capri/assets")]
for dist in ("keyring", "capri"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(SRC)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CAPRI",
    icon=str(ASSETS / "capri.ico"),
    version=str(VERSION_FILE) if VERSION_FILE.exists() else None,
    console=False,
    disable_windowed_traceback=True,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CAPRI", upx=False)  # noqa: F821
