from __future__ import annotations

from typing import Any

from snip_and_mark.config.style import ToolType

from .base import BaseMarkupItem, HandleSpec
from .blur import BlurItem
from .callout import CalloutItem, CalloutLeader, CloudPlusItem
from .freehand import HighlighterItem, PenItem
from .lines import ArrowItem, LineItem, PolylineItem
from .shapes import CloudItem, EllipseItem, RectItem
from .text_items import SequencePinItem, TextBoxItem

ITEM_CLASSES: dict[str, type[BaseMarkupItem]] = {
    ToolType.CALLOUT.value: CalloutItem,
    ToolType.CLOUD.value: CloudItem,
    ToolType.CLOUD_PLUS.value: CloudPlusItem,
    ToolType.ARROW.value: ArrowItem,
    ToolType.LINE.value: LineItem,
    ToolType.POLYLINE.value: PolylineItem,
    ToolType.RECT.value: RectItem,
    ToolType.ELLIPSE.value: EllipseItem,
    ToolType.HIGHLIGHTER.value: HighlighterItem,
    ToolType.PEN.value: PenItem,
    ToolType.TEXTBOX.value: TextBoxItem,
    ToolType.SEQUENCE.value: SequencePinItem,
    ToolType.BLUR.value: BlurItem,
}


def deserialize_item(data: dict[str, Any]) -> BaseMarkupItem:
    tool_key = str(data.get("tool_type", ""))
    cls = ITEM_CLASSES.get(tool_key)
    if cls is None:
        raise ValueError(f"Unknown markup tool_type: {tool_key!r}")
    return cls.from_dict(data)


__all__ = [
    "ArrowItem",
    "BaseMarkupItem",
    "BlurItem",
    "CalloutItem",
    "CalloutLeader",
    "CloudItem",
    "CloudPlusItem",
    "EllipseItem",
    "HandleSpec",
    "HighlighterItem",
    "ITEM_CLASSES",
    "LineItem",
    "PenItem",
    "PolylineItem",
    "RectItem",
    "SequencePinItem",
    "TextBoxItem",
    "deserialize_item",
]
