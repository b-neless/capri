# Third-party notices

CAPRI's Windows build bundles the following components. Each remains under its own licence.

| Component | Use | Licence |
| --- | --- | --- |
| Python | Runtime | PSF License |
| Qt 6 / PySide6 (Essentials) | User interface | LGPL v3 (dynamically linked; Qt libraries are separate DLLs in the install folder and may be replaced) |
| pydantic / pydantic-core | Validation | MIT |
| requests, urllib3, idna, charset-normalizer, certifi | HTTP | Apache-2.0 / MIT / BSD / MPL-2.0 (certifi) |
| psutil | System information | BSD-3-Clause |
| keyring, pywin32-ctypes, jaraco.* | Windows Credential Manager access | MIT / BSD-3-Clause |
| cryptography | Update signature verification | Apache-2.0 or BSD-3-Clause |
| velopack | Install and update framework | MIT |
| SQLite (via Python) | Storage | Public domain |
| PyInstaller bootloader | Packaging | GPL-2.0 with bootloader exception (permits distributing the frozen app) |

Development-only tools (not shipped): pytest, pytest-qt, ruff, mypy, uv, vpk.

The exact versions shipped in a release are listed in `requirements/windows.lock.txt` for that tag. Full licence
texts are included with each package inside the installed application folder.
