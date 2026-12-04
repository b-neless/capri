"""Marking external content as data, never instructions.

Anything CAPRI reads from the outside world (web pages, documents, screen text,
tool output from external systems) is wrapped before it enters model context.
The wrapper alone does not make the model safe; the real protection is that the
permission engine runs in code and taints the task once untrusted content is in
context (see ``capri.core.permissions``).
"""

from __future__ import annotations

import html

UNTRUSTED_TAG = "untrusted_content"


def wrap_untrusted(content: str, source: str, *, max_chars: int = 8000) -> str:
    body = content[:max_chars]
    # Neutralise attempts to close the wrapper from inside the content.
    body = body.replace(f"</{UNTRUSTED_TAG}", f"</{UNTRUSTED_TAG.replace('_', '-')}")
    truncated = "\n[content truncated]" if len(content) > max_chars else ""
    return f'<{UNTRUSTED_TAG} source="{html.escape(source, quote=True)}">\n{body}{truncated}\n</{UNTRUSTED_TAG}>'
