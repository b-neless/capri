"""Shared widgets: presence orb, cards, chat bubbles and approval cards."""

from __future__ import annotations

import html
import math
import re
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from capri.ui.theme import STATE_COLORS


def rich(text: str) -> str:
    """Escape text and render CAPRI's tiny markup (**bold**, bullets, newlines) as HTML."""
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    return escaped.replace("\n", "<br>")


class PresenceOrb(QWidget):
    """A small animated orb that shows CAPRI's state. Static in low-power mode."""

    def __init__(self, size: int = 46, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._state = "idle"
        self._phase = 0.0
        self._animated = True
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def set_animated(self, animated: bool) -> None:
        self._animated = animated
        self._sync_timer()
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state if state in STATE_COLORS else "idle"
        self._sync_timer()
        self.update()

    def state(self) -> str:
        return self._state

    def _sync_timer(self) -> None:
        active = self._animated and self._state in ("thinking", "executing", "listening", "waiting")
        if active and not self._timer.isActive():
            self._timer.start()
        elif not active and self._timer.isActive():
            self._timer.stop()
            self._phase = 0.0

    def _tick(self) -> None:
        self._phase = (self._phase + 0.12) % (2 * math.pi)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(STATE_COLORS.get(self._state, STATE_COLORS["idle"]))
        rect = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        pulse = 0.5 + 0.5 * math.sin(self._phase) if self._timer.isActive() else 0.6
        glow = QRadialGradient(rect.center(), rect.width() / 2)
        inner = QColor(color)
        inner.setAlphaF(0.85)
        outer = QColor(color)
        outer.setAlphaF(0.08 + 0.25 * pulse)
        glow.setColorAt(0.0, inner)
        glow.setColorAt(0.55, outer)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(rect)
        ring = QPen(color, 2)
        painter.setPen(ring)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect.adjusted(3, 3, -3, -3))
        painter.end()


def card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(8)
    if title:
        label = QLabel(title)
        label.setObjectName("CardTitle")
        layout.addWidget(label)
    return frame, layout


def page_header(title: str, subtitle: str = "") -> QWidget:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 8)
    heading = QLabel(title)
    heading.setObjectName("PageTitle")
    layout.addWidget(heading)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("Subtle")
        sub.setWordWrap(True)
        layout.addWidget(sub)
    return box


class Bubble(QFrame):
    def __init__(self, text: str, *, from_user: bool) -> None:
        super().__init__()
        self.setObjectName("UserBubble" if from_user else "CapriBubble")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setMaximumWidth(620)
        layout.addWidget(self.label)
        self._raw = ""
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self._raw = text
        self.label.setText(rich(text) if text else "<i>…</i>")

    def append(self, piece: str) -> None:
        self.set_text(self._raw + piece)

    def text(self) -> str:
        return self._raw


class ApprovalCard(QFrame):
    """Shows exactly what will happen and binds the decision to that request id."""

    def __init__(self, summary: str, reason: str, on_approve: Callable[[], None], on_deny: Callable[[], None]):
        super().__init__()
        self.setObjectName("ApprovalCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        title = QLabel("<b>Approval needed</b>")
        title.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(title)
        body = QLabel(html.escape(summary))
        body.setWordWrap(True)
        layout.addWidget(body)
        why = QLabel(html.escape(reason))
        why.setObjectName("Subtle")
        why.setWordWrap(True)
        layout.addWidget(why)
        row = QHBoxLayout()
        self.approve_button = QPushButton("Approve")
        self.approve_button.setObjectName("Primary")
        self.deny_button = QPushButton("Deny")
        row.addWidget(self.approve_button)
        row.addWidget(self.deny_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.status = QLabel("")
        self.status.setObjectName("Subtle")
        layout.addWidget(self.status)
        self.approve_button.clicked.connect(lambda: self._decide(on_approve, "Approved."))
        self.deny_button.clicked.connect(lambda: self._decide(on_deny, "Denied."))

    def _decide(self, action: Callable[[], None], label: str) -> None:
        self.approve_button.setEnabled(False)
        self.deny_button.setEnabled(False)
        self.status.setText(label)
        action()
