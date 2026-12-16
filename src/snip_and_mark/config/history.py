"""Local offline rolling history for the last 20 editable vector snips."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import tempfile
from typing import Any

from PySide6.QtCore import QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap

MAX_RECENT_SNIPS = 20

_logger = logging.getLogger("snip_and_mark")


def default_history_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / "SnipAndMark" / "history"


@dataclass
class SnipHistoryEntry:
    entry_id: str
    created_at: str
    width: int
    height: int
    markup_count: int
    source_action: str = "copy"

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "created_at": self.created_at,
            "width": int(self.width),
            "height": int(self.height),
            "markup_count": int(self.markup_count),
            "source_action": str(self.source_action),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> SnipHistoryEntry | None:
        eid = str(raw.get("entry_id") or "").strip()
        if not eid:
            return None
        return cls(
            entry_id=eid,
            created_at=str(raw.get("created_at") or ""),
            width=max(1, int(raw.get("width", 1))),
            height=max(1, int(raw.get("height", 1))),
            markup_count=max(0, int(raw.get("markup_count", 0))),
            source_action=str(raw.get("source_action") or "copy"),
        )

    def formatted_time(self) -> str:
        try:
            dt = datetime.fromisoformat(self.created_at)
        except ValueError:
            return "Recent"
        now = datetime.now()
        hour = dt.hour % 12 or 12
        ampm = "AM" if dt.hour < 12 else "PM"
        t_str = f"{hour}:{dt.minute:02d} {ampm}"
        if dt.date() == now.date():
            return t_str
        return f"{dt.month}/{dt.day} {t_str}"

    def markup_label(self) -> str:
        if self.markup_count == 1:
            return "1 markup"
        return f"{self.markup_count} markups"

    def display_label(self, index_1based: int) -> str:
        return f"#{index_1based}  {self.formatted_time()}  ({self.markup_label()})  {self.width}×{self.height}"


class SnipHistoryManager(QObject):
    """Stores up to `max_entries` (default 20) recent snips with editable vector markups on local disk."""

    changed = Signal()

    def __init__(
        self,
        history_dir: Path | None = None,
        max_entries: int = MAX_RECENT_SNIPS,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.history_dir = history_dir or default_history_dir()
        self.max_entries = max(1, int(max_entries))
        self.entries: list[SnipHistoryEntry] = []
        self._load_index()

    def _index_path(self) -> Path:
        return self.history_dir / "index.json"

    def _base_path(self, entry_id: str) -> Path:
        return self.history_dir / f"{entry_id}_base.png"

    def _thumb_path(self, entry_id: str) -> Path:
        return self.history_dir / f"{entry_id}_thumb.png"

    def _doc_path(self, entry_id: str) -> Path:
        return self.history_dir / f"{entry_id}_doc.json"

    def _load_index(self) -> None:
        idx_path = self._index_path()
        if not idx_path.exists():
            self.entries = []
            return
        try:
            raw_list = json.loads(idx_path.read_text(encoding="utf-8"))
        except Exception:
            self.entries = []
            return
        if not isinstance(raw_list, list):
            self.entries = []
            return

        loaded: list[SnipHistoryEntry] = []
        for raw in raw_list:
            if not isinstance(raw, dict):
                continue
            entry = SnipHistoryEntry.from_dict(raw)
            if entry is None:
                continue
            if self._base_path(entry.entry_id).exists() and self._doc_path(entry.entry_id).exists():
                loaded.append(entry)
        self.entries = loaded[: self.max_entries]

    def _save_index(self) -> None:
        self.history_dir.mkdir(parents=True, exist_ok=True)
        payload = [e.to_dict() for e in self.entries]
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.history_dir),
            prefix=".index_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp_name, self._index_path())
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _delete_entry_files(self, entry_id: str) -> None:
        for path in (
            self._base_path(entry_id),
            self._thumb_path(entry_id),
            self._doc_path(entry_id),
        ):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _write_entry_files(
        self,
        entry_id: str,
        doc_state: dict[str, Any],
        preview_image: QImage | None = None,
    ) -> tuple[int, int, int]:
        base_img = doc_state.get("base_image")
        if not isinstance(base_img, QImage) or base_img.isNull():
            raise ValueError("Cannot store snip history without a valid base_image.")

        self.history_dir.mkdir(parents=True, exist_ok=True)
        if not base_img.save(str(self._base_path(entry_id)), "PNG"):
            raise OSError(f"Failed to save base image for history entry {entry_id}")

        thumb_src = (
            preview_image
            if isinstance(preview_image, QImage) and not preview_image.isNull()
            else base_img
        )
        thumb = thumb_src.scaled(
            240,
            150,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        thumb.save(str(self._thumb_path(entry_id)), "PNG")

        items = doc_state.get("items")
        items_list = list(items) if isinstance(items, list) else []
        doc_payload = {
            "overflow_bg": str(doc_state.get("overflow_bg") or "white"),
            "next_sequence_number": int(doc_state.get("next_sequence_number", 1)),
            "items": items_list,
        }
        self._doc_path(entry_id).write_text(
            json.dumps(doc_payload, indent=2),
            encoding="utf-8",
        )
        return thumb_src.width(), thumb_src.height(), len(items_list)

    def _new_entry_id(self) -> str:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        existing_ids = {e.entry_id for e in self.entries}
        candidate = stamp
        suffix = 2
        while candidate in existing_ids or self._base_path(candidate).exists():
            candidate = f"{stamp}_{suffix}"
            suffix += 1
        return candidate

    def has_entry(self, entry_id: str | None) -> bool:
        if not entry_id:
            return False
        return any(e.entry_id == entry_id for e in self.entries)

    def record_snip(
        self,
        doc_state: dict[str, Any],
        preview_image: QImage | None = None,
        source_action: str = "copy",
    ) -> str:
        """Persist a new editable vector snip at the top of history and prune beyond `max_entries`."""
        entry_id = self._new_entry_id()
        w, h, m_count = self._write_entry_files(entry_id, doc_state, preview_image)
        entry = SnipHistoryEntry(
            entry_id=entry_id,
            created_at=datetime.now().isoformat(timespec="seconds"),
            width=w,
            height=h,
            markup_count=m_count,
            source_action=source_action,
        )
        self.entries.insert(0, entry)

        if len(self.entries) > self.max_entries:
            pruned = self.entries[self.max_entries :]
            self.entries = self.entries[: self.max_entries]
            for old in pruned:
                self._delete_entry_files(old.entry_id)

        self._save_index()
        self.changed.emit()
        return entry_id

    def update_snip(
        self,
        entry_id: str,
        doc_state: dict[str, Any],
        preview_image: QImage | None = None,
    ) -> bool:
        """Update an existing history entry's editable markups and preview thumbnail in place."""
        target = next((e for e in self.entries if e.entry_id == entry_id), None)
        if target is None:
            return False
        try:
            w, h, m_count = self._write_entry_files(entry_id, doc_state, preview_image)
        except Exception as exc:
            _logger.warning("Failed to update snip history entry %s: %s", entry_id, exc)
            return False
        target.width = w
        target.height = h
        target.markup_count = m_count
        self._save_index()
        self.changed.emit()
        return True

    def load_document(self, entry_id: str) -> dict[str, Any] | None:
        base_path = self._base_path(entry_id)
        doc_path = self._doc_path(entry_id)
        if not base_path.exists() or not doc_path.exists():
            return None
        base_img = QImage(str(base_path))
        if base_img.isNull():
            return None
        try:
            raw_doc = json.loads(doc_path.read_text(encoding="utf-8"))
        except Exception as exc:
            _logger.warning("Could not parse history document %s: %s", entry_id, exc)
            return None
        if not isinstance(raw_doc, dict):
            return None
        return {
            "base_image": base_img,
            "overflow_bg": str(raw_doc.get("overflow_bg") or "white"),
            "next_sequence_number": int(raw_doc.get("next_sequence_number", 1)),
            "items": list(raw_doc.get("items") or []),
        }

    def get_thumbnail_pixmap(self, entry_id: str, size: QSize = QSize(68, 44)) -> QPixmap:
        pix = QPixmap(size)
        pix.fill(QColor("#16181D"))
        src_path = self._thumb_path(entry_id)
        if not src_path.exists():
            src_path = self._base_path(entry_id)
        if src_path.exists():
            src = QImage(str(src_path))
            if not src.isNull():
                scaled = src.scaled(
                    max(1, size.width() - 2),
                    max(1, size.height() - 2),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                p = QPainter(pix)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                ox = (size.width() - scaled.width()) // 2
                oy = (size.height() - scaled.height()) // 2
                p.drawImage(ox, oy, scaled)
                p.setPen(QPen(QColor("#3F4756"), 1.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(0.5, 0.5, size.width() - 1.0, size.height() - 1.0))
                p.end()
        return pix

    def clear(self) -> None:
        for entry in list(self.entries):
            self._delete_entry_files(entry.entry_id)
        if self.history_dir.exists():
            for path in self.history_dir.glob("*_*.*"):
                if path.name != "index.json":
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
        self.entries = []
        try:
            self._save_index()
        except Exception:
            pass
        self.changed.emit()
