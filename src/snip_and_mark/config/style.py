from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from enum import Enum
from typing import Any


class ToolType(str, Enum):
    SELECT = "select"
    CALLOUT = "callout"
    CLOUD = "cloud"
    CLOUD_PLUS = "cloud_plus"
    ARROW = "arrow"
    LINE = "line"
    POLYLINE = "polyline"
    RECT = "rect"
    ELLIPSE = "ellipse"
    HIGHLIGHTER = "highlighter"
    PEN = "pen"
    TEXTBOX = "textbox"
    SEQUENCE = "sequence"
    BLUR = "blur"


TOOL_DISPLAY_NAMES: dict[ToolType, str] = {
    ToolType.SELECT: "Select / Edit",
    ToolType.CALLOUT: "Callout (Arrow + Comment)",
    ToolType.CLOUD: "Revision Cloud",
    ToolType.CLOUD_PLUS: "Cloud+ (Cloud + Comment)",
    ToolType.ARROW: "Arrow",
    ToolType.LINE: "Line",
    ToolType.POLYLINE: "Polyline",
    ToolType.RECT: "Rectangle",
    ToolType.ELLIPSE: "Ellipse",
    ToolType.HIGHLIGHTER: "Highlighter",
    ToolType.PEN: "Freehand Pen",
    ToolType.TEXTBOX: "Text Box",
    ToolType.SEQUENCE: "Sequence Pin (1, 2, 3...)",
    ToolType.BLUR: "Blur / Redact",
}

TOOL_SHORTCUTS: dict[ToolType, str] = {
    ToolType.SELECT: "V",
    ToolType.CALLOUT: "Q",
    ToolType.CLOUD: "C",
    ToolType.CLOUD_PLUS: "K",
    ToolType.ARROW: "A",
    ToolType.LINE: "L",
    ToolType.POLYLINE: "N",
    ToolType.RECT: "R",
    ToolType.ELLIPSE: "E",
    ToolType.HIGHLIGHTER: "H",
    ToolType.PEN: "P",
    ToolType.TEXTBOX: "T",
    ToolType.SEQUENCE: "S",
    ToolType.BLUR: "B",
}


@dataclass
class MarkupStyle:
    show_border: bool = True
    border_color: str = "#EF4444"
    border_width: float = 2.5
    border_style: str = "solid"  # "solid" | "dashed" | "dotted"
    border_opacity: float = 1.0
    show_fill: bool = False
    fill_color: str = "#FDE047"
    fill_opacity: float = 0.5
    highlight_fill: bool = False
    text_color: str = "#111827"
    font_family: str = "Segoe UI"
    font_size: int = 13
    font_bold: bool = False
    font_italic: bool = False
    text_align: str = "left"  # "left" | "center" | "right"
    arrow_size: float = 12.0
    arrow_end: bool = True
    arrow_start: bool = False
    cloud_arc_size: float = 16.0
    blur_mode: str = "pixelate"  # "pixelate" | "blur" | "redact"
    blur_strength: int = 12

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> MarkupStyle:
        if not isinstance(data, dict):
            return cls()
        valid_fields = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)

    def clone(self) -> MarkupStyle:
        return MarkupStyle(**asdict(self))


BUILTIN_TOOL_DEFAULTS: dict[ToolType, MarkupStyle] = {
    ToolType.CALLOUT: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.0,
        border_style="solid",
        border_opacity=1.0,
        show_fill=True,
        fill_color="#FFFFFF",
        fill_opacity=0.96,
        highlight_fill=False,
        text_color="#111827",
        font_family="Segoe UI",
        font_size=13,
        font_bold=False,
        font_italic=False,
        arrow_size=12.0,
        arrow_end=True,
    ),
    ToolType.CLOUD: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.5,
        border_style="solid",
        border_opacity=1.0,
        show_fill=False,
        fill_color="#FCA5A5",
        fill_opacity=0.45,
        highlight_fill=True,
        cloud_arc_size=16.0,
    ),
    ToolType.CLOUD_PLUS: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.0,
        border_style="solid",
        border_opacity=1.0,
        show_fill=False,
        fill_color="#FCA5A5",
        fill_opacity=0.45,
        highlight_fill=True,
        text_color="#111827",
        font_family="Segoe UI",
        font_size=13,
        arrow_size=11.0,
        cloud_arc_size=16.0,
    ),
    ToolType.ARROW: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.5,
        border_style="solid",
        border_opacity=1.0,
        arrow_size=12.0,
        arrow_end=True,
        arrow_start=False,
    ),
    ToolType.LINE: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.5,
        border_style="solid",
        border_opacity=1.0,
        arrow_size=12.0,
        arrow_end=False,
        arrow_start=False,
    ),
    ToolType.POLYLINE: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.5,
        border_style="solid",
        border_opacity=1.0,
        arrow_size=12.0,
        arrow_end=False,
        arrow_start=False,
    ),
    ToolType.RECT: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.5,
        border_style="solid",
        border_opacity=1.0,
        show_fill=False,
        fill_color="#FDE047",
        fill_opacity=0.55,
        highlight_fill=True,
    ),
    ToolType.ELLIPSE: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=2.5,
        border_style="solid",
        border_opacity=1.0,
        show_fill=False,
        fill_color="#FDE047",
        fill_opacity=0.55,
        highlight_fill=True,
    ),
    ToolType.HIGHLIGHTER: MarkupStyle(
        show_border=True,
        border_color="#FDE047",
        border_width=20.0,
        border_style="solid",
        border_opacity=0.65,
        highlight_fill=True,
    ),
    ToolType.PEN: MarkupStyle(
        show_border=True,
        border_color="#EF4444",
        border_width=3.0,
        border_style="solid",
        border_opacity=1.0,
    ),
    ToolType.TEXTBOX: MarkupStyle(
        show_border=True,
        border_color="#3B82F6",
        border_width=1.5,
        border_style="solid",
        border_opacity=1.0,
        show_fill=True,
        fill_color="#FFFFFF",
        fill_opacity=0.94,
        highlight_fill=False,
        text_color="#111827",
        font_family="Segoe UI",
        font_size=14,
    ),
    ToolType.SEQUENCE: MarkupStyle(
        show_border=True,
        border_color="#FFFFFF",
        border_width=2.0,
        border_style="solid",
        border_opacity=1.0,
        show_fill=True,
        fill_color="#EF4444",
        fill_opacity=1.0,
        highlight_fill=False,
        text_color="#FFFFFF",
        font_family="Segoe UI",
        font_size=13,
        font_bold=True,
    ),
    ToolType.BLUR: MarkupStyle(
        show_border=False,
        border_color="#64748B",
        border_width=1.0,
        border_style="solid",
        border_opacity=1.0,
        show_fill=True,
        fill_color="#111827",
        fill_opacity=1.0,
        blur_mode="pixelate",
        blur_strength=12,
    ),
}


TOOL_CAPABILITIES: dict[ToolType, set[str]] = {
    ToolType.SELECT: set(),
    ToolType.CALLOUT: {"border", "fill", "highlight", "text", "text_align", "arrow"},
    ToolType.CLOUD: {"border", "fill", "highlight", "cloud"},
    ToolType.CLOUD_PLUS: {"border", "fill", "highlight", "text", "text_align", "cloud"},
    ToolType.ARROW: {"border", "arrow"},
    ToolType.LINE: {"border"},
    ToolType.POLYLINE: {"border", "arrow", "arrow_toggle"},
    ToolType.RECT: {"border", "fill", "highlight"},
    ToolType.ELLIPSE: {"border", "fill", "highlight"},
    ToolType.HIGHLIGHTER: {"border", "highlight"},
    ToolType.PEN: {"border"},
    ToolType.TEXTBOX: {"border", "fill", "highlight", "text", "text_align"},
    ToolType.SEQUENCE: {"border", "fill", "text", "sequence"},
    ToolType.BLUR: {"border", "blur"},
}
