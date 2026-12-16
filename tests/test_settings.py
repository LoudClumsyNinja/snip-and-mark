from __future__ import annotations

from pathlib import Path

from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.config.style import BUILTIN_TOOL_DEFAULTS, MarkupStyle, ToolType


def test_settings_save_reload_and_reset_tool_defaults(tmp_path: Path) -> None:
    cfg_path = tmp_path / "settings.json"
    mgr = SettingsManager(cfg_path)
    assert mgr.hotkey == "Ctrl+`"
    assert mgr.email_format == "png"
    assert mgr.launch_at_startup is True

    custom_rect = MarkupStyle(
        show_border=False,
        show_fill=True,
        fill_color="#22C55E",
        fill_opacity=0.65,
        highlight_fill=True,
    )
    mgr.set_tool_default(ToolType.RECT, custom_rect)
    mgr.hotkey = "Ctrl+Shift+S"
    mgr.overflow_bg = "transparent"
    mgr.email_format = "jpg"
    mgr.save()

    reloaded = SettingsManager(cfg_path)
    assert reloaded.hotkey == "Ctrl+Shift+S"
    assert reloaded.overflow_bg == "transparent"
    assert reloaded.email_format == "jpg"

    rect_style = reloaded.get_tool_default(ToolType.RECT)
    assert rect_style.show_border is False
    assert rect_style.show_fill is True
    assert rect_style.fill_color == "#22C55E"
    assert rect_style.fill_opacity == 0.65
    assert rect_style.highlight_fill is True

    # Reset single tool
    reset_style = reloaded.reset_tool_default(ToolType.RECT)
    assert reset_style == BUILTIN_TOOL_DEFAULTS[ToolType.RECT]

    reloaded2 = SettingsManager(cfg_path)
    assert reloaded2.get_tool_default(ToolType.RECT) == BUILTIN_TOOL_DEFAULTS[ToolType.RECT]


def test_settings_recovers_from_corrupt_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "settings.json"
    cfg_path.write_text("{corrupt json!!!", encoding="utf-8")
    mgr = SettingsManager(cfg_path)
    assert mgr.hotkey == "Ctrl+`"
    assert mgr.email_format == "png"
    assert mgr.launch_at_startup is True
    assert mgr.get_tool_default(ToolType.CALLOUT) == BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT]
