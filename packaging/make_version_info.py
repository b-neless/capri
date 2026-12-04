"""Write build/version_info.txt (Windows file properties for CAPRI.exe) from capri.__version__."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from capri import __version__  # noqa: E402

TEMPLATE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'CAPRI'),
      StringStruct('FileDescription', 'CAPRI — personal AI assistant'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'CAPRI'),
      StringStruct('LegalCopyright', 'Copyright (c) b-neless'),
      StringStruct('OriginalFilename', 'CAPRI.exe'),
      StringStruct('ProductName', 'CAPRI'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main() -> None:
    version = sys.argv[1] if len(sys.argv) > 1 else __version__
    numbers = [int(n) for n in re.findall(r"\d+", version.split("-")[0])[:3]]
    numbers += [0] * (4 - len(numbers))
    target = ROOT / "build" / "version_info.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE.format(nums=tuple(numbers), version=version), encoding="utf-8")
    print(f"Wrote {target} for {version}")


if __name__ == "__main__":
    main()
