"""Extract the CHANGELOG.md section for a version: python scripts/release_notes.py 0.2.0 [out.md]"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def notes_for(version: str) -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    pattern = re.compile(rf"^## \[?{re.escape(version)}\]?.*?$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
    match = pattern.search(text)
    if not match:
        return f"CAPRI {version}"
    return match.group(1).strip() or f"CAPRI {version}"


if __name__ == "__main__":
    text = notes_for(sys.argv[1].lstrip("v"))
    if len(sys.argv) > 2:
        target = Path(sys.argv[2])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))
