from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from snip_and_mark.config.style import MarkupStyle, ToolType

TEXT_PAD_X = 4.0
TEXT_PAD_Y = 2.5


@dataclass
class HandleSpec:
    id: str
    scene_pos: QPointF
    kind: str  # "resize" | "vertex" | "knee"
    cursor: Qt.CursorShape


def build_qfont(style: MarkupStyle) -> QFont:
    font = QFont(style.font_family)
    font.setPointSize(max(6, int(style.font_size)))
    font.setBold(bool(style.font_bold))
    font.setItalic(bool(style.font_italic))
    return font


def qt_alignment_from_style(style: MarkupStyle) -> Qt.AlignmentFlag:
    if style.text_align == "center":
        return Qt.AlignmentFlag.AlignHCenter
    if style.text_align == "right":
        return Qt.AlignmentFlag.AlignRight
    return Qt.AlignmentFlag.AlignLeft


def min_text_box_width(text: str, font: QFont, pad_x: float = TEXT_PAD_X) -> float:
    fm = QFontMetricsF(font)
    max_char_w = max(
        (fm.horizontalAdvance(ch) for ch in text if ch not in "\r\n"),
        default=fm.horizontalAdvance("M"),
    )
    return max(22.0, math.ceil(max_char_w) + 2.0 + 2.0 * pad_x)


def compute_wrapped_text_size(
    text: str,
    font: QFont,
    max_auto_width: float = 280.0,
    pad_x: float = TEXT_PAD_X,
    pad_y: float = TEXT_PAD_Y,
    min_w: float = 28.0,
    min_h: float = 22.0,
    fixed_width: float | None = None,
) -> QSizeF:
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0.0)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    doc.setDefaultTextOption(opt)
    sample = text if text else " "
    doc.setPlainText(sample)

    min_char_w = min_text_box_width(sample, font, pad_x)
    if fixed_width is not None:
        eff_w = max(min_w, min_char_w, fixed_width)
        inner_w = max(8.0, eff_w - 2.0 * pad_x)
        doc.setTextWidth(inner_w)
        h = max(min_h, math.ceil(doc.size().height()) + 2.0 * pad_y)
        return QSizeF(eff_w, h)

    ideal_inner_w = doc.idealWidth()
    max_inner = max(24.0, max_auto_width - 2.0 * pad_x)
    if ideal_inner_w <= max_inner:
        inner_w = math.ceil(ideal_inner_w) + 2.0
        doc.setTextWidth(-1.0)
    else:
        inner_w = max_inner
        doc.setTextWidth(inner_w)

    w = max(min_w, min_char_w, inner_w + 2.0 * pad_x)
    h = max(min_h, math.ceil(doc.size().height()) + 2.0 * pad_y)
    return QSizeF(w, h)


def compute_tight_text_size(
    text: str,
    font: QFont,
    current_width: float,
    pad_x: float = TEXT_PAD_X,
    pad_y: float = TEXT_PAD_Y,
) -> QSizeF:
    """Compute tight Alt+Z box dimensions fitting current text cleanly."""
    doc = QTextDocument()
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0.0)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    doc.setDefaultTextOption(opt)
    sample = text if text else " "
    doc.setPlainText(sample)

    inner_limit = max(12.0, current_width - 2.0 * pad_x)
    doc.setTextWidth(inner_limit)
    tight_inner_w = math.ceil(doc.idealWidth()) + 2.0
    tight_h = math.ceil(doc.size().height()) + 2.0 * pad_y

    w = max(min_text_box_width(sample, font, pad_x), tight_inner_w + 2.0 * pad_x)
    h = max(20.0, tight_h)
    return QSizeF(w, h)


def resize_text_box_with_wrap_guard(
    base_rect: QRectF,
    handle_id: str,
    new_pos: QPointF,
    text: str,
    font: QFont,
    pad_x: float = TEXT_PAD_X,
    pad_y: float = TEXT_PAD_Y,
) -> QRectF:
    """Resize a text box while preventing text clipping and auto-expanding height when wrapped."""
    r = base_rect.normalized()
    code = handle_id.split("_")[-1] if "_" in handle_id else handle_id
    min_w = min_text_box_width(text, font, pad_x)

    if "w" in code:
        left = min(new_pos.x(), r.right() - min_w)
        right = r.right()
    elif "e" in code:
        left = r.left()
        right = max(new_pos.x(), r.left() + min_w)
    else:
        left, right = r.left(), r.right()

    if right - left < min_w:
        right = left + min_w

    new_width = right - left
    req_h = compute_wrapped_text_size(
        text,
        font,
        fixed_width=new_width,
        pad_x=pad_x,
        pad_y=pad_y,
        min_w=min_w,
        min_h=20.0,
    ).height()

    top, bottom = r.top(), r.bottom()
    if "n" in code:
        max_top = max(r.top(), bottom - req_h)
        top = min(new_pos.y(), max_top, bottom - 20.0)
        if bottom - top < req_h:
            bottom = top + req_h
    elif "s" in code:
        bottom = max(new_pos.y(), top + req_h)
    else:
        bottom = top + max(r.height(), req_h)

    return QRectF(QPointF(left, top), QPointF(right, bottom))


def make_rect_handles(rect: QRectF, prefix: str = "") -> list[HandleSpec]:
    r = rect.normalized()
    cx = r.center().x()
    cy = r.center().y()
    return [
        HandleSpec(f"{prefix}nw", r.topLeft(), "resize", Qt.CursorShape.SizeFDiagCursor),
        HandleSpec(f"{prefix}n", QPointF(cx, r.top()), "resize", Qt.CursorShape.SizeVerCursor),
        HandleSpec(f"{prefix}ne", r.topRight(), "resize", Qt.CursorShape.SizeBDiagCursor),
        HandleSpec(f"{prefix}e", QPointF(r.right(), cy), "resize", Qt.CursorShape.SizeHorCursor),
        HandleSpec(f"{prefix}se", r.bottomRight(), "resize", Qt.CursorShape.SizeFDiagCursor),
        HandleSpec(f"{prefix}s", QPointF(cx, r.bottom()), "resize", Qt.CursorShape.SizeVerCursor),
        HandleSpec(f"{prefix}sw", r.bottomLeft(), "resize", Qt.CursorShape.SizeBDiagCursor),
        HandleSpec(f"{prefix}w", QPointF(r.left(), cy), "resize", Qt.CursorShape.SizeHorCursor),
    ]


def apply_rect_handle_drag(
    rect: QRectF,
    handle_id: str,
    new_pos: QPointF,
    min_size: float = 16.0,
) -> QRectF:
    r = rect.normalized()
    left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
    code = handle_id.split("_")[-1] if "_" in handle_id else handle_id

    if "w" in code:
        left = min(new_pos.x(), right - min_size)
    if "e" in code:
        right = max(new_pos.x(), left + min_size)
    if "n" in code:
        top = min(new_pos.y(), bottom - min_size)
    if "s" in code:
        bottom = max(new_pos.y(), top + min_size)

    return QRectF(QPointF(left, top), QPointF(right, bottom))


def point_to_segment_distance(p: QPointF, a: QPointF, b: QPointF) -> float:
    dx = b.x() - a.x()
    dy = b.y() - a.y()
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-9:
        return ((p.x() - a.x()) ** 2 + (p.y() - a.y()) ** 2) ** 0.5
    t = ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / len_sq
    t = max(0.0, min(1.0, t))
    proj_x = a.x() + t * dx
    proj_y = a.y() + t * dy
    return ((p.x() - proj_x) ** 2 + (p.y() - proj_y) ** 2) ** 0.5


class BaseMarkupItem(QGraphicsItem):
    """Base vector markup item storing coordinates directly in scene space (pos == (0,0))."""

    tool_type: ToolType = ToolType.SELECT

    def __init__(self, style: MarkupStyle | None = None) -> None:
        super().__init__()
        self.style: MarkupStyle = (style or MarkupStyle()).clone()
        self._is_editing_text: bool = False
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def make_pen(
        self,
        color_hex: str | None = None,
        width: float | None = None,
        style_str: str | None = None,
        opacity: float | None = None,
        cap: Qt.PenCapStyle = Qt.PenCapStyle.RoundCap,
        join: Qt.PenJoinStyle = Qt.PenJoinStyle.RoundJoin,
    ) -> QPen:
        c = QColor(color_hex or self.style.border_color)
        op = self.style.border_opacity if opacity is None else opacity
        c.setAlphaF(max(0.0, min(1.0, float(op))))
        w = float(self.style.border_width if width is None else width)
        pen = QPen(c, w)
        pen.setCapStyle(cap)
        pen.setJoinStyle(join)
        st = style_str or self.style.border_style
        if st == "dashed":
            pen.setStyle(Qt.PenStyle.DashLine)
        elif st == "dotted":
            pen.setStyle(Qt.PenStyle.DotLine)
        else:
            pen.setStyle(Qt.PenStyle.SolidLine)
        return pen

    def paint_styled_path(
        self,
        painter: QPainter,
        path: QPainterPath,
        fill_override: bool | None = None,
    ) -> None:
        do_fill = self.style.show_fill if fill_override is None else fill_override
        if do_fill and self.style.fill_opacity > 0.0:
            painter.save()
            if self.style.highlight_fill:
                painter.setCompositionMode(
                    QPainter.CompositionMode.CompositionMode_Multiply
                )
            fill_col = QColor(self.style.fill_color)
            fill_col.setAlphaF(max(0.0, min(1.0, float(self.style.fill_opacity))))
            painter.fillPath(path, fill_col)
            painter.restore()

        if self.style.show_border and self.style.border_width > 0.0:
            painter.save()
            painter.setPen(self.make_pen())
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.restore()

    def stroke_hit_path(self, path: QPainterPath, min_width: float = 14.0) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(max(min_width, float(self.style.border_width) + 12.0))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return stroker.createStroke(path)

    def paint_selection_outline(self, painter: QPainter, rect: QRectF) -> None:
        if not self.isSelected():
            return
        painter.save()
        pen = QPen(QColor("#3B82F6"), 1.25, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        painter.restore()

    def draw_wrapped_text(
        self,
        painter: QPainter,
        rect: QRectF,
        text: str,
        pad_x: float = TEXT_PAD_X,
        pad_y: float = TEXT_PAD_Y,
        placeholder: str = "",
    ) -> None:
        if self._is_editing_text:
            return
        sc = self.scene()
        is_exporting = bool(getattr(sc, "is_exporting", False)) if sc else False
        display_text = text
        color = QColor(self.style.text_color)
        if not display_text:
            if is_exporting or not placeholder:
                return
            display_text = placeholder
            color = QColor("#9CA3AF")

        inner = rect.adjusted(pad_x, pad_y, -pad_x, -pad_y)
        if inner.width() <= 2.0 or inner.height() <= 2.0:
            return

        painter.save()
        painter.setClipRect(rect.adjusted(1.0, 1.0, -1.0, -1.0))
        font = build_qfont(self.style)
        painter.setFont(font)
        painter.setPen(color)
        opt = QTextOption(qt_alignment_from_style(self.style) | Qt.AlignmentFlag.AlignTop)
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        painter.drawText(inner, display_text, opt)
        painter.restore()

    def hit_test_region(self, scene_pos: QPointF) -> str:
        return "move"

    def begin_geometry_edit(self) -> None:
        """Optional hook called when starting a handle drag."""

    def end_geometry_edit(self) -> None:
        """Optional hook called when finishing a handle drag."""

    def get_handles(self) -> list[HandleSpec]:
        return []

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        raise NotImplementedError

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        raise NotImplementedError

    def snapshot_geometry(self) -> dict[str, Any]:
        raise NotImplementedError

    def restore_geometry(self, state: dict[str, Any]) -> None:
        raise NotImplementedError

    def apply_style(self, style: MarkupStyle) -> None:
        self.prepareGeometryChange()
        self.style = style.clone()
        self.update()

    def supports_text(self) -> bool:
        return False

    def autosize_to_text(self) -> bool:
        """Shrink/fit box tightly around current text (Alt+Z). Returns True if supported."""
        return False

    def get_text(self) -> str:
        return ""

    def set_text(self, text: str) -> None:
        pass

    def get_text_edit_scene_rect(self) -> QRectF:
        return QRectF()

    def set_editing_text(self, editing: bool) -> None:
        self._is_editing_text = editing
        self.update()

    def export_bounds(self) -> QRectF:
        """Tight visual bounds used to compute export canvas expansion."""
        return self.boundingRect()

    def to_dict(self) -> dict[str, Any]:
        raise NotImplementedError

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BaseMarkupItem:
        raise NotImplementedError

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        raise NotImplementedError
