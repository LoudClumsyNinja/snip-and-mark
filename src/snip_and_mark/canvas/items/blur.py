from __future__ import annotations

from typing import Any, Callable

from PIL import Image, ImageFilter
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from snip_and_mark.canvas.items.base import (
    BaseMarkupItem,
    HandleSpec,
    apply_rect_handle_drag,
    make_rect_handles,
)
from snip_and_mark.config.style import MarkupStyle, ToolType


class BlurItem(BaseMarkupItem):
    tool_type = ToolType.BLUR

    def __init__(
        self,
        rect: QRectF,
        style: MarkupStyle | None = None,
        image_provider: Callable[[], QImage | None] | None = None,
    ) -> None:
        super().__init__(style)
        self.rect: QRectF = rect.normalized()
        self._image_provider = image_provider
        self._cache_key: tuple[Any, ...] | None = None
        self._cache_pixmap: QPixmap | None = None
        self._cache_draw_rect: QRectF = QRectF()

    def _base_image(self) -> QImage | None:
        if self._image_provider is not None:
            return self._image_provider()
        sc = self.scene()
        if sc is not None and hasattr(sc, "base_image"):
            return sc.base_image
        return None

    def invalidate_cache(self) -> None:
        self._cache_key = None
        self._cache_pixmap = None

    def boundingRect(self) -> QRectF:
        pad = max(4.0, self.style.border_width + 4.0)
        return self.rect.adjusted(-pad, -pad, pad, pad)

    def export_bounds(self) -> QRectF:
        pad = self.style.border_width * 0.5 + 1.0 if self.style.show_border else 0.0
        return self.rect.adjusted(-pad, -pad, pad, pad)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.rect)
        return path

    def get_handles(self) -> list[HandleSpec]:
        return make_rect_handles(self.rect)

    def drag_handle(
        self,
        handle_id: str,
        scene_pos: QPointF,
        modifiers: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
    ) -> None:
        self.prepareGeometryChange()
        self.rect = apply_rect_handle_drag(self.rect, handle_id, scene_pos, min_size=12.0)
        self.invalidate_cache()
        self.update()

    def translate_all(self, dx: float, dy: float, region: str = "move") -> None:
        self.prepareGeometryChange()
        self.rect.translate(dx, dy)
        self.invalidate_cache()
        self.update()

    def apply_style(self, style: MarkupStyle) -> None:
        self.invalidate_cache()
        super().apply_style(style)

    def snapshot_geometry(self) -> dict[str, Any]:
        return {
            "rect": [self.rect.x(), self.rect.y(), self.rect.width(), self.rect.height()]
        }

    def restore_geometry(self, state: dict[str, Any]) -> None:
        self.prepareGeometryChange()
        x, y, w, h = state["rect"]
        self.rect = QRectF(x, y, w, h).normalized()
        self.invalidate_cache()
        self.update()

    def _ensure_effect_pixmap(self, base: QImage) -> tuple[QPixmap | None, QRectF]:
        img_rect = QRect(0, 0, base.width(), base.height())
        target = self.rect.toAlignedRect().intersected(img_rect)
        if target.isEmpty():
            return None, QRectF()

        strength = max(2, int(self.style.blur_strength))
        key = (
            id(base),
            base.cacheKey(),
            target.x(),
            target.y(),
            target.width(),
            target.height(),
            self.style.blur_mode,
            strength,
        )
        if self._cache_key == key and self._cache_pixmap is not None:
            return self._cache_pixmap, self._cache_draw_rect

        if self.style.blur_mode == "blur":
            pad = strength * 2
            padded = target.adjusted(-pad, -pad, pad, pad).intersected(img_rect)
            crop = base.copy(padded).convertToFormat(QImage.Format.Format_RGBA8888)
            w, h = crop.width(), crop.height()
            bpl = crop.bytesPerLine()
            raw = bytes(crop.constBits())
            pil_img = Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA", bpl, 1)
            blurred = pil_img.filter(ImageFilter.GaussianBlur(radius=max(1, strength)))
            ix = target.x() - padded.x()
            iy = target.y() - padded.y()
            final_pil = blurred.crop((ix, iy, ix + target.width(), iy + target.height()))
            out_bytes = final_pil.tobytes("raw", "RGBA")
            out_qimg = QImage(
                out_bytes,
                target.width(),
                target.height(),
                target.width() * 4,
                QImage.Format.Format_RGBA8888,
            ).copy()
            pix = QPixmap.fromImage(out_qimg)
        else:
            # Default: crisp studio-grade averaging mosaic pixelation via Pillow BOX filter
            crop = base.copy(target).convertToFormat(QImage.Format.Format_RGBA8888)
            w, h = crop.width(), crop.height()
            bpl = crop.bytesPerLine()
            raw = bytes(crop.constBits())
            pil_img = Image.frombytes("RGBA", (w, h), raw, "raw", "RGBA", bpl, 1)
            block = max(2, strength)
            small_w = max(1, round(w / block))
            small_h = max(1, round(h / block))
            small = pil_img.resize((small_w, small_h), Image.Resampling.BOX)
            pixelated = small.resize((w, h), Image.Resampling.NEAREST)
            out_bytes = pixelated.tobytes("raw", "RGBA")
            out_qimg = QImage(
                out_bytes,
                w,
                h,
                w * 4,
                QImage.Format.Format_RGBA8888,
            ).copy()
            pix = QPixmap.fromImage(out_qimg)

        self._cache_key = key
        self._cache_pixmap = pix
        self._cache_draw_rect = QRectF(target)
        return pix, self._cache_draw_rect

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.save()
        if self.style.blur_mode == "redact":
            col = QColor(self.style.fill_color)
            col.setAlphaF(max(0.0, min(1.0, float(self.style.fill_opacity))))
            painter.fillRect(self.rect, col)
        else:
            base = self._base_image()
            if base is not None and not base.isNull():
                pix, draw_rect = self._ensure_effect_pixmap(base)
                if pix is not None:
                    painter.drawPixmap(draw_rect.topLeft(), pix)
            else:
                painter.fillRect(self.rect, QColor(30, 41, 59, 180))

        if self.style.show_border and self.style.border_width > 0.0:
            painter.setPen(self.make_pen())
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect)
        painter.restore()

        self.paint_selection_outline(painter, self.rect)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_type": self.tool_type.value,
            "z": float(self.zValue()),
            "style": self.style.to_dict(),
            "geometry": self.snapshot_geometry(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlurItem:
        style = MarkupStyle.from_dict(data.get("style"))
        geom = data.get("geometry", {})
        x, y, w, h = geom.get("rect", [0.0, 0.0, 80.0, 40.0])
        item = cls(QRectF(x, y, w, h), style)
        item.setZValue(float(data.get("z", 0.0)))
        return item
