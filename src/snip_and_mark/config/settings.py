from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .style import BUILTIN_TOOL_DEFAULTS, MarkupStyle, ToolType


def default_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / "SnipAndMark" / "settings.json"


class SettingsManager:
    """Manages persistent app settings and per-tool default MarkupStyle overrides."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or default_config_path()
        self.hotkey: str = "Ctrl+Alt+A"
        self.overflow_bg: str = "white"  # "white" | "transparent" | "dark"
        self.email_format: str = "png"  # "png" | "jpg"
        self.last_save_dir: str = ""
        self.minimize_to_tray: bool = True
        self.first_run_completed: bool = False
        self.launch_at_startup: bool = False
        self.tool_defaults: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        if not self.config_path.exists():
            return
        try:
            raw = self.config_path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception:
            return
        if not isinstance(data, dict):
            return

        hotkey = data.get("hotkey")
        if isinstance(hotkey, str) and hotkey.strip():
            self.hotkey = hotkey.strip()

        overflow_bg = data.get("overflow_bg")
        if overflow_bg in ("white", "transparent", "dark"):
            self.overflow_bg = overflow_bg

        email_format = data.get("email_format")
        if email_format in ("png", "jpg"):
            self.email_format = email_format

        last_save_dir = data.get("last_save_dir")
        if isinstance(last_save_dir, str):
            self.last_save_dir = last_save_dir

        minimize_to_tray = data.get("minimize_to_tray")
        if isinstance(minimize_to_tray, bool):
            self.minimize_to_tray = minimize_to_tray

        first_run = data.get("first_run_completed")
        if isinstance(first_run, bool):
            self.first_run_completed = first_run

        launch_startup = data.get("launch_at_startup")
        if isinstance(launch_startup, bool):
            self.launch_at_startup = launch_startup

        raw_defaults = data.get("tool_defaults")
        if isinstance(raw_defaults, dict):
            self.tool_defaults = {
                str(k): dict(v)
                for k, v in raw_defaults.items()
                if isinstance(v, dict)
            }

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "hotkey": self.hotkey,
            "overflow_bg": self.overflow_bg,
            "email_format": self.email_format,
            "last_save_dir": self.last_save_dir,
            "minimize_to_tray": self.minimize_to_tray,
            "first_run_completed": self.first_run_completed,
            "launch_at_startup": self.launch_at_startup,
            "tool_defaults": self.tool_defaults,
        }
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.config_path.parent),
            prefix=".settings_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp_name, self.config_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def get_tool_default(self, tool: ToolType) -> MarkupStyle:
        override = self.tool_defaults.get(tool.value)
        if override is not None:
            base = BUILTIN_TOOL_DEFAULTS.get(tool, MarkupStyle()).to_dict()
            base.update(override)
            return MarkupStyle.from_dict(base)
        return BUILTIN_TOOL_DEFAULTS.get(tool, MarkupStyle()).clone()

    def set_tool_default(self, tool: ToolType, style: MarkupStyle) -> None:
        self.tool_defaults[tool.value] = style.to_dict()
        self.save()

    def reset_tool_default(self, tool: ToolType) -> MarkupStyle:
        self.tool_defaults.pop(tool.value, None)
        self.save()
        return BUILTIN_TOOL_DEFAULTS.get(tool, MarkupStyle()).clone()

    def reset_all_tool_defaults(self) -> None:
        self.tool_defaults.clear()
        self.save()
