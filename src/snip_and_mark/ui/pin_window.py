from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QFileDialog, QMenu, QWidget

from snip_and_mark.config.logger import copy_image_to_clipboard_with_retry
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.platform.win_email import copy_and_email_snip, normalize_email_format


class PinWindow(QWidget):
    """Always-on-top floating pin window retaining editable markup state."""

    edit_requested = Signal(object)
    closed = Signal(object)

    def __init__(
        self,
        image: QImage,
        document_state: dict[str, Any],
        settings: SettingsManager | None = None,
        initial_dpr: float = 1.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.image: QImage = image.copy()
        self.pixmap: QPixmap = QPixmap.fromImage(self.image)
        self.document_state: dict[str, Any] = document_state
        self.settings = settings
        self._initial_dpr: float = max(0.25, float(initial_dpr))
        self._base_w: float = max(40.0, self.image.width() / self._initial_dpr)
        self._base_h: float = max(40.0, self.image.height() / self._initial_dpr)

        self._scale_factor: float = 1.0
        self._opacity_val: float = 1.0
        self._dragging: bool = False
        self._drag_offset: QPoint = QPoint()
        self._hud_text: str = ""
        self._hud_timer = QTimer(self)
        self._hud_timer.setSingleShot(True)
        self._hud_timer.timeout.connect(self._clear_hud)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.resize(max(40, round(self._base_w)), max(40, round(self._base_h)))

    def _show_hud(self, text: str) -> None:
        self._hud_text = text
        self._hud_timer.start(900)
        self.update()

    def _clear_hud(self) -> None:
        self._hud_text = ""
        self.update()

    def _apply_scale(self, factor: float) -> None:
        old_center = self.frameGeometry().center()
        self._scale_factor = max(0.10, min(4.0, factor))
        w = max(24, round(self._base_w * self._scale_factor))
        h = max(24, round(self._base_h * self._scale_factor))
        self.resize(w, h)
        self.move(old_center.x() - w // 2, old_center.y() - h // 2)
        self._show_hud(f"{round(self._scale_factor * 100)}%")

    def _apply_opacity(self, opacity: float) -> None:
        self._opacity_val = max(0.2, min(1.0, opacity))
        self.setWindowOpacity(self._opacity_val)
        self._show_hud(f"Opacity: {round(self._opacity_val * 100)}%")

    def copy_image(self) -> None:
        if copy_image_to_clipboard_with_retry(self.image):
            self._show_hud("Copied!")
        else:
            self._show_hud("Copy failed")

    def save_image(self) -> None:
        start_dir = (
            self.settings.last_save_dir
            if self.settings and self.settings.last_save_dir
            else str(Path.home() / "Pictures")
        )
        default_name = f"Snip_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Pinned Snip",
            str(Path(start_dir) / default_name),
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg)",
        )
        if not path:
            return
        if not self.image.save(path):
            logging.getLogger("snip_and_mark").warning("Pin failed to save image to %s", path)
            self._show_hud("Save failed")
            return
        if self.settings is not None:
            self.settings.last_save_dir = str(Path(path).parent)
            self.settings.save()
        self._show_hud("Saved!")

    def email_image(self, fmt_override: str = "") -> None:
        raw_fmt = fmt_override or (self.settings.email_format if self.settings else "png")
        fmt = normalize_email_format(raw_fmt)
        if fmt_override and self.settings is not None and fmt != self.settings.email_format:
            self.settings.email_format = fmt
            self.settings.save()
        outcome = copy_and_email_snip(self.image, fmt=fmt)
        if outcome.draft_opened:
            self._show_hud(f"Copied & Emailed ({fmt.upper()})!")
        elif outcome.copied_to_clipboard:
            self._show_hud("Copied (email failed)")
        else:
            self._show_hud("Email failed")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.close()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = 0.08 if delta > 0 else -0.08
            self._apply_opacity(self._opacity_val + step)
        else:
            factor = self._scale_factor * (1.1 if delta > 0 else 1.0 / 1.1)
            self._apply_scale(factor)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_C:
            self.copy_image()
            event.accept()
            return
        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_S:
            self.save_image()
            event.accept()
            return
        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_M:
            self.email_image()
            event.accept()
            return
        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_E:
            self.edit_requested.emit(self)
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        act_edit = menu.addAction("Edit Markups in Editor\tCtrl+E")
        act_edit.triggered.connect(lambda: self.edit_requested.emit(self))

        menu.addSeparator()
        act_copy = menu.addAction("Copy Image\tCtrl+C")
        act_copy.triggered.connect(self.copy_image)
        act_save = menu.addAction("Save As...\tCtrl+S")
        act_save.triggered.connect(self.save_image)
        cur_fmt = normalize_email_format(self.settings.email_format if self.settings else "png").upper()
        act_email = menu.addAction(f"Copy && Email ({cur_fmt})\tCtrl+M")
        act_email.triggered.connect(lambda: self.email_image(""))

        menu.addSeparator()
        act_reset = menu.addAction("Reset Size (100%)")
        act_reset.triggered.connect(lambda: self._apply_scale(1.0))

        op_menu = menu.addMenu("Opacity")
        for pct in (100, 85, 70, 50, 30):
            act = op_menu.addAction(f"{pct}%")
            act.triggered.connect(lambda _=False, v=pct / 100.0: self._apply_opacity(v))

        menu.addSeparator()
        act_close = menu.addAction("Close Pin\tEsc")
        act_close.triggered.connect(self.close)

        menu.exec(event.globalPos())

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        painter.drawPixmap(self.rect(), self.pixmap)

        # Crisp framing border
        painter.setPen(QPen(QColor(59, 130, 246, 200), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))

        if self._hud_text:
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            fm = painter.fontMetrics()
            tw = fm.horizontalAdvance(self._hud_text) + 18
            th = fm.height() + 8
            hud = QRectF(8.0, 8.0, tw, th)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(17, 24, 39, 220))
            painter.drawRoundedRect(hud, 5.0, 5.0)
            painter.setPen(QColor("#F9FAFB"))
            painter.drawText(hud, Qt.AlignmentFlag.AlignCenter, self._hud_text)

        painter.end()

    def closeEvent(self, event) -> None:
        self.closed.emit(self)
        super().closeEvent(event)
