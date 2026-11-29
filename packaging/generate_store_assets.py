from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

from snip_and_mark.canvas.geometry import build_arrowhead_polygon


def _fit_pixel_font(
    family: str,
    start_px: int,
    max_width: float,
    text: str,
    weight: QFont.Weight = QFont.Weight.Normal,
    min_px: int = 8,
) -> QFont:
    font = QFont(family)
    font.setWeight(weight)
    px = max(min_px, start_px)
    while px > min_px:
        font.setPixelSize(px)
        if QFontMetrics(font).horizontalAdvance(text) <= max_width:
            return font
        px -= 1
    font.setPixelSize(min_px)
    return font


def render_badge(
    width: int,
    height: int,
    wide: bool = False,
    transparent_bg: bool = False,
) -> QImage:
    img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent if transparent_bg else QColor("#1E2025"))
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)

    if transparent_bg and not wide:
        icon_sz = min(width, height) * 0.90
    else:
        icon_sz = min(width, height) * (0.72 if wide else 0.78)
    ox = (height - icon_sz) * 0.5 if wide else (width - icon_sz) * 0.5
    oy = (height - icon_sz) * 0.5

    p.save()
    p.translate(ox, oy)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1D4ED8"))
    p.drawRoundedRect(QRectF(0, 0, icon_sz, icon_sz), icon_sz * 0.22, icon_sz * 0.22)

    s = icon_sz / 24.0
    p.scale(s, s)
    p.setPen(QPen(QColor("#FFFFFF"), 1.8))
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(10.5, 4.5, 9.5, 7.0), 1.5, 1.5)
    p.setPen(QPen(QColor("#F87171"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(10.5, 8.0), QPointF(7.5, 8.0))
    p.drawLine(QPointF(7.5, 8.0), QPointF(4.8, 17.5))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#F87171"))
    p.drawPolygon(build_arrowhead_polygon(QPointF(7.5, 8.0), QPointF(4.2, 19.2), 6.0))
    p.restore()

    if wide:
        text_x = ox + icon_sz + height * 0.09
        right_pad = height * 0.09
        text_w = max(10.0, width - text_x - right_pad)

        title = "Snip & Mark"
        title_font = _fit_pixel_font(
            "Segoe UI",
            round(height * 0.19),
            text_w,
            title,
            weight=QFont.Weight.Bold,
        )
        p.setPen(QColor("#F9FAFB"))
        p.setFont(title_font)
        p.drawText(
            QRectF(text_x, height * 0.20, text_w, height * 0.30),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )

        subtitle = "Editable Vector Markups + Screen Pinning"
        sub_font = _fit_pixel_font(
            "Segoe UI",
            round(height * 0.105),
            text_w,
            subtitle,
            weight=QFont.Weight.Normal,
        )
        p.setPen(QColor("#93C5FD"))
        p.setFont(sub_font)
        # If single-line fit would be tiny, allow clean 2-line wrap at readable size
        if sub_font.pixelSize() < round(height * 0.085):
            wrap_font = QFont("Segoe UI")
            wrap_font.setPixelSize(max(10, round(height * 0.095)))
            p.setFont(wrap_font)
            p.drawText(
                QRectF(text_x, height * 0.50, text_w, height * 0.34),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                subtitle,
            )
        else:
            p.drawText(
                QRectF(text_x, height * 0.52, text_w, height * 0.26),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                subtitle,
            )

    p.end()
    return img


def _qimage_to_pil(img: QImage) -> Image.Image:
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = rgba.constBits()
    return Image.frombuffer(
        "RGBA",
        (rgba.width(), rgba.height()),
        bytes(ptr),
        "raw",
        "RGBA",
        rgba.bytesPerLine(),
        1,
    ).copy()


def main() -> int:
    app = QGuiApplication.instance() or QApplication([])
    _ = app
    out_dir = ROOT / "packaging" / "msix" / "Assets"
    out_dir.mkdir(parents=True, exist_ok=True)

    specs: list[tuple[str, int, int, bool, bool]] = [
        # Base manifest-referenced filenames
        ("StoreLogo.png", 50, 50, False, False),
        ("Square44x44Logo.png", 44, 44, False, False),
        ("Square150x150Logo.png", 150, 150, False, False),
        ("Wide310x150Logo.png", 310, 150, True, False),
        # Scale-qualified variants (100% and 200% DPI)
        ("StoreLogo.scale-100.png", 50, 50, False, False),
        ("StoreLogo.scale-200.png", 100, 100, False, False),
        ("Square44x44Logo.scale-100.png", 44, 44, False, False),
        ("Square44x44Logo.scale-200.png", 88, 88, False, False),
        ("Square150x150Logo.scale-100.png", 150, 150, False, False),
        ("Square150x150Logo.scale-200.png", 300, 300, False, False),
        ("Wide310x150Logo.scale-100.png", 310, 150, True, False),
        ("Wide310x150Logo.scale-200.png", 620, 300, True, False),
        # Unplated taskbar / Alt+Tab variants
        ("Square44x44Logo.targetsize-16_altform-unplated.png", 16, 16, False, True),
        ("Square44x44Logo.targetsize-24_altform-unplated.png", 24, 24, False, True),
        ("Square44x44Logo.targetsize-32_altform-unplated.png", 32, 32, False, True),
        ("Square44x44Logo.targetsize-48_altform-unplated.png", 48, 48, False, True),
        ("Square44x44Logo.targetsize-256_altform-unplated.png", 256, 256, False, True),
    ]
    for name, w, h, wide, transparent in specs:
        img = render_badge(w, h, wide=wide, transparent_bg=transparent)
        path = out_dir / name
        assert img.save(str(path)), f"Failed to save {path}"
        print(f"Generated {path} ({w}x{h})")

    # Multi-size Windows executable icon (16, 32, 48, 256)
    ico_sizes = [16, 32, 48, 256]
    ico_frames = [
        _qimage_to_pil(render_badge(sz, sz, wide=False, transparent_bg=True))
        for sz in ico_sizes
    ]
    ico_path = out_dir / "SnipAndMark.ico"
    ico_frames[-1].save(
        ico_path,
        format="ICO",
        sizes=[(sz, sz) for sz in ico_sizes],
        append_images=ico_frames[:-1],
    )
    print(f"Generated {ico_path} (sizes={ico_sizes})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
