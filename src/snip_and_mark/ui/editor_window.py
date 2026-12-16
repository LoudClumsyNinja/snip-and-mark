from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from snip_and_mark.canvas.items import BaseMarkupItem, CalloutItem, TextBoxItem
from snip_and_mark.canvas.scene import MarkupScene
from snip_and_mark.canvas.view import MarkupView
from snip_and_mark.config.history import MAX_RECENT_SNIPS, SnipHistoryManager
from snip_and_mark.config.logger import copy_image_to_clipboard_with_retry
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.config.style import (
    TOOL_DISPLAY_NAMES,
    TOOL_SHORTCUTS,
    MarkupStyle,
    ToolType,
)
from snip_and_mark.platform.win_email import copy_and_email_snip, normalize_email_format
from snip_and_mark.ui.help_menu import HelpMenuButton
from snip_and_mark.ui.icons import make_app_icon, make_tool_icon
from snip_and_mark.ui.properties_bar import PropertiesBar


class ToastOverlay(QLabel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            "background-color: rgba(17, 24, 39, 232);"
            "color: #F9FAFB;"
            "border: 1px solid #3B82F6;"
            "border-radius: 8px;"
            "padding: 7px 16px;"
            "font-weight: 600;"
        )
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, duration_ms: int = 2200) -> None:
        self.setText(text)
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()
        self._timer.start(duration_ms)

    def _reposition(self) -> None:
        p = self.parentWidget()
        if p is None:
            return
        x = max(12, (p.width() - self.width()) // 2)
        y = max(12, p.height() - self.height() - 18)
        self.move(x, y)


TOOL_ORDER: list[ToolType] = [
    ToolType.SELECT,
    ToolType.CALLOUT,
    ToolType.CLOUD,
    ToolType.CLOUD_PLUS,
    ToolType.ARROW,
    ToolType.LINE,
    ToolType.POLYLINE,
    ToolType.RECT,
    ToolType.ELLIPSE,
    ToolType.HIGHLIGHTER,
    ToolType.PEN,
    ToolType.TEXTBOX,
    ToolType.SEQUENCE,
    ToolType.BLUR,
]


class EditorWindow(QMainWindow):
    new_snip_requested = Signal()
    pin_requested = Signal(QImage, dict)
    settings_requested = Signal()
    help_action_requested = Signal(str)

    def __init__(
        self,
        settings: SettingsManager,
        history: SnipHistoryManager | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.history = history
        self.force_quit: bool = False
        self._active_history_id: str | None = None
        self._loading_history: bool = False
        self._dirty_history: bool = False

        self.setWindowTitle("Snip & Mark")
        self.setWindowIcon(make_app_icon())
        self.resize(1380, 800)

        self.scene = MarkupScene(parent=self)
        self.scene.overflow_bg = settings.overflow_bg
        self.sync_defaults_from_settings()

        self.view = MarkupView(self.scene, self)

        # Central container: [Properties Bar] + [Left Tool Palette | Canvas | Right Recent Snips Panel]
        central = QWidget(self)
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        self.properties_bar = PropertiesBar(self)
        central_layout.addWidget(self.properties_bar)

        body = QWidget(self)
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        self.tool_palette = self._build_tool_palette()
        body_layout.addWidget(self.tool_palette)
        body_layout.addWidget(self.view, 1)
        self.recent_panel = self._build_recent_panel()
        body_layout.addWidget(self.recent_panel)
        self.recent_panel.setVisible(self.history is not None)

        central_layout.addWidget(body, 1)
        self.setCentralWidget(central)

        self.toast = ToastOverlay(self.view.viewport())

        self._build_main_toolbar()
        self._build_status_bar()
        self._wire_signals()
        self._setup_shortcuts()

        if self.history is not None:
            self.history.changed.connect(self.refresh_recent_snips)
            self.refresh_recent_snips()

        self.scene.set_active_tool(ToolType.CALLOUT)
        self._on_scene_tool_changed(self.scene.active_tool)
        self._update_status_bounds(*self.scene.current_export_rect())

    def _build_main_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        tb.setStyleSheet(
            "QToolBar { spacing: 2px; padding: 3px 6px; }"
            "QToolBar QToolButton { padding: 4px 6px; }"
            "QToolBar QToolButton#PrimaryActionBtn, QToolBar QToolButton#PinActionBtn { padding: 4px 9px; }"
        )
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)

        def add_btn(
            icon_name: str,
            text: str,
            tooltip: str,
            slot,
            obj_name: str = "",
            text_beside: bool = True,
        ) -> QToolButton:
            btn = QToolButton(self)
            btn.setIcon(make_tool_icon(icon_name))
            btn.setText(text)
            btn.setToolTip(tooltip)
            btn.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                if text_beside
                else Qt.ToolButtonStyle.ToolButtonIconOnly
            )
            if obj_name:
                btn.setObjectName(obj_name)
            btn.clicked.connect(slot)
            tb.addWidget(btn)
            return btn

        self.btn_snip = add_btn(
            "snip",
            "New Snip",
            f"Capture screen region ({self.settings.hotkey} or Ctrl+N)",
            self.new_snip_requested.emit,
            obj_name="PrimaryActionBtn",
        )
        add_btn("open", "Open", "Open image file (Ctrl+O)", self.open_image_file)
        add_btn("paste", "Paste", "Paste image from clipboard (Ctrl+V)", self.paste_from_clipboard)
        self.btn_recent_toggle = add_btn(
            "history",
            "Recent",
            "Show or hide your last 20 snips to re-edit markups",
            self._toggle_recent_panel,
        )
        self.btn_recent_toggle.setCheckable(True)
        self.btn_recent_toggle.setChecked(self.history is not None)

        tb.addSeparator()

        self.btn_undo = add_btn("undo", "", "Undo (Ctrl+Z)", self.scene.undo_stack.undo, text_beside=False)
        self.btn_redo = add_btn("redo", "", "Redo (Ctrl+Y)", self.scene.undo_stack.redo, text_beside=False)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)

        tb.addSeparator()

        btn_zout = QToolButton(self)
        btn_zout.setText("−")
        btn_zout.setToolTip("Zoom Out")
        btn_zout.clicked.connect(self.view.zoom_out)
        tb.addWidget(btn_zout)

        self.lbl_zoom_btn = QToolButton(self)
        self.lbl_zoom_btn.setText("100%")
        self.lbl_zoom_btn.setToolTip("Reset Zoom to 100%")
        self.lbl_zoom_btn.clicked.connect(self.view.zoom_100)
        tb.addWidget(self.lbl_zoom_btn)

        btn_zin = QToolButton(self)
        btn_zin.setText("+")
        btn_zin.setToolTip("Zoom In")
        btn_zin.clicked.connect(self.view.zoom_in)
        tb.addWidget(btn_zin)

        btn_fit = QToolButton(self)
        btn_fit.setText("Fit")
        btn_fit.setToolTip("Fit canvas to window")
        btn_fit.clicked.connect(self.view.fit_to_window)
        tb.addWidget(btn_fit)

        tb.addSeparator()

        bg_lbl = QLabel(" Margin: ")
        bg_lbl.setStyleSheet("color: #9CA3AF;")
        tb.addWidget(bg_lbl)

        self.combo_margin_bg = QComboBox(self)
        self.combo_margin_bg.addItem("White", "white")
        self.combo_margin_bg.addItem("Transparent", "transparent")
        self.combo_margin_bg.addItem("Dark", "dark")
        self.combo_margin_bg.setMaximumWidth(106)
        self.combo_margin_bg.setToolTip("Background color when Callouts extend outside the screenshot")
        idx = self.combo_margin_bg.findData(self.scene.overflow_bg)
        self.combo_margin_bg.setCurrentIndex(max(0, idx))
        self.combo_margin_bg.currentIndexChanged.connect(self._on_margin_bg_changed)
        tb.addWidget(self.combo_margin_bg)

        spacer = QWidget(self)
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        add_btn(
            "pin",
            "Pin to Screen",
            "Pin floating screenshot on top (Ctrl+P)",
            self.pin_to_screen,
            obj_name="PinActionBtn",
        )
        add_btn("copy", "Copy", "Copy annotated image to clipboard (Ctrl+C)", self.copy_to_clipboard)
        add_btn("save", "Save", "Save image to disk (Ctrl+S)", self.save_image)
        self.btn_email = add_btn(
            "email",
            "Email",
            "",
            lambda: self.email_snip(""),
        )
        self.btn_email.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.btn_email.customContextMenuRequested.connect(self._show_email_format_menu)
        self._update_email_button_tooltip()
        add_btn("settings", "", "Customize App", self.settings_requested.emit, text_beside=False)
        help_btn = HelpMenuButton(self, icon_size=18)
        help_btn.action_triggered.connect(self.help_action_requested.emit)
        tb.addWidget(help_btn)

    def _build_tool_palette(self) -> QWidget:
        panel = QWidget(self)
        panel.setObjectName("ToolPalette")
        panel.setFixedWidth(48)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(5, 8, 5, 8)
        lay.setSpacing(4)

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self._tool_buttons: dict[ToolType, QToolButton] = {}

        sep_after = {ToolType.SELECT, ToolType.CLOUD_PLUS, ToolType.POLYLINE, ToolType.ELLIPSE}
        for tool in TOOL_ORDER:
            btn = QToolButton(panel)
            btn.setCheckable(True)
            btn.setFixedSize(36, 34)
            btn.setIconSize(QSize(20, 20))
            btn.setIcon(make_tool_icon(tool.value))
            sc = TOOL_SHORTCUTS.get(tool, "")
            name = TOOL_DISPLAY_NAMES.get(tool, tool.value)
            btn.setToolTip(f"{name} ({sc})" if sc else name)
            btn.clicked.connect(lambda _=False, t=tool: self.scene.set_active_tool(t))
            self._tool_group.addButton(btn)
            self._tool_buttons[tool] = btn
            lay.addWidget(btn)

            if tool in sep_after:
                line = QFrame(panel)
                line.setFrameShape(QFrame.Shape.HLine)
                line.setStyleSheet("background-color: #343944; max-height: 1px; margin: 2px 3px;")
                lay.addWidget(line)

        lay.addStretch(1)
        return panel

    def _build_recent_panel(self) -> QWidget:
        panel = QFrame(self)
        panel.setObjectName("RecentSnipsPanel")
        panel.setFixedWidth(258)
        panel.setStyleSheet(
            "QFrame#RecentSnipsPanel {"
            " background-color: #181B21;"
            " border-left: 1px solid #343944;"
            "}"
        )
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(2, 0, 2, 0)
        self.lbl_recent_header = QLabel(f"Recent Snips (0/{MAX_RECENT_SNIPS})")
        self.lbl_recent_header.setStyleSheet("font-weight: 700; color: #93C5FD; font-size: 9.5pt;")
        hdr.addWidget(self.lbl_recent_header, 1)

        self.btn_clear_recent = QToolButton(panel)
        self.btn_clear_recent.setText("Clear")
        self.btn_clear_recent.setToolTip("Clear saved recent snips history")
        self.btn_clear_recent.setStyleSheet(
            "QToolButton { color: #9CA3AF; border: 1px solid #374151; border-radius: 3px; padding: 2px 6px; font-size: 8.5pt; }"
            "QToolButton:hover { color: #F9FAFB; background-color: #374151; }"
        )
        self.btn_clear_recent.clicked.connect(self._on_clear_recent)
        hdr.addWidget(self.btn_clear_recent)
        lay.addLayout(hdr)

        self.lbl_recent_empty = QLabel(
            "Your last 20 snips appear here automatically so you can reopen and modify or add markups anytime."
        )
        self.lbl_recent_empty.setWordWrap(True)
        self.lbl_recent_empty.setStyleSheet("color: #9CA3AF; font-size: 8.5pt; padding: 6px 2px;")
        lay.addWidget(self.lbl_recent_empty)

        self.recent_list = QListWidget(panel)
        self.recent_list.setIconSize(QSize(68, 44))
        self.recent_list.setSpacing(3)
        self.recent_list.setStyleSheet(
            "QListWidget { background-color: #14171C; border: 1px solid #2A2F3A; border-radius: 4px; outline: none; }"
            "QListWidget::item { color: #E5E7EB; padding: 5px 6px; border-radius: 3px; font-size: 8.5pt; }"
            "QListWidget::item:hover { background-color: #252A34; }"
            "QListWidget::item:selected { background-color: #1D4ED8; color: #FFFFFF; }"
        )
        self.recent_list.itemClicked.connect(self._on_recent_item_clicked)
        lay.addWidget(self.recent_list, 1)
        return panel

    def _toggle_recent_panel(self) -> None:
        show = self.btn_recent_toggle.isChecked()
        self.recent_panel.setVisible(show)
        if show:
            self.refresh_recent_snips()

    def refresh_recent_snips(self) -> None:
        if self.history is None:
            self.lbl_recent_header.setText(f"Recent Snips (0/{MAX_RECENT_SNIPS})")
            self.recent_list.clear()
            self.lbl_recent_empty.setVisible(True)
            self.btn_clear_recent.setEnabled(False)
            return

        entries = self.history.entries
        cap = self.history.max_entries
        self.lbl_recent_header.setText(f"Recent Snips ({len(entries)}/{cap})")
        self.lbl_recent_empty.setVisible(len(entries) == 0)
        self.btn_clear_recent.setEnabled(len(entries) > 0)

        self.recent_list.blockSignals(True)
        self.recent_list.clear()
        for idx, entry in enumerate(entries, start=1):
            label = f"#{idx} • {entry.formatted_time()}\n{entry.width}×{entry.height} • {entry.markup_label()}"
            item = QListWidgetItem(
                QIcon(self.history.get_thumbnail_pixmap(entry.entry_id, QSize(68, 44))),
                label,
            )
            item.setData(Qt.ItemDataRole.UserRole, entry.entry_id)
            item.setToolTip(entry.display_label(idx))
            self.recent_list.addItem(item)
            if entry.entry_id == self._active_history_id:
                self.recent_list.setCurrentItem(item)
        self.recent_list.blockSignals(False)

    def _on_recent_item_clicked(self, item: QListWidgetItem) -> None:
        entry_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if entry_id:
            self.load_history_entry(entry_id)

    def _on_clear_recent(self) -> None:
        if self.history is None:
            return
        self._active_history_id = None
        self._dirty_history = False
        self.history.clear()
        self.toast.show_message("Cleared recent snips history")

    def _sync_active_history_if_dirty(self) -> None:
        if (
            self.history is None
            or not self._dirty_history
            or not self._active_history_id
            or not self.history.has_entry(self._active_history_id)
        ):
            return
        if self.view.is_editing_text():
            self.view.commit_text_edit()
        doc = self.scene.serialize_document()
        img = self.scene.render_export_image()
        self._dirty_history = False
        self.history.update_snip(self._active_history_id, doc, preview_image=img)

    def _record_or_update_history(self, rendered_img: QImage, source_action: str = "editor") -> None:
        if self.history is None or self.scene.base_image.isNull():
            return
        doc = self.scene.serialize_document()
        self._dirty_history = False
        if self._active_history_id and self.history.has_entry(self._active_history_id):
            self.history.update_snip(self._active_history_id, doc, preview_image=rendered_img)
        else:
            self._active_history_id = self.history.record_snip(
                doc,
                preview_image=rendered_img,
                source_action=source_action,
            )

    def load_history_entry(self, entry_id: str) -> bool:
        if self.history is None:
            return False
        if entry_id != self._active_history_id:
            self._sync_active_history_if_dirty()
        doc = self.history.load_document(entry_id)
        if doc is None:
            self.toast.show_message("Could not open that recent snip")
            return False
        self._loading_history = True
        try:
            self._active_history_id = entry_id
            self._dirty_history = False
            self.load_document(doc, preserve_history_id=True)
            self.recent_panel.setVisible(True)
            self.btn_recent_toggle.setChecked(True)
            self.refresh_recent_snips()
        finally:
            self._loading_history = False
        return True

    def load_latest_from_history(self) -> bool:
        if self.history is None or not self.history.entries:
            return False
        return self.load_history_entry(self.history.entries[0].entry_id)

    def _build_status_bar(self) -> None:
        sb = self.statusBar()
        self.lbl_hint = QLabel("")
        sb.addWidget(self.lbl_hint, 1)

        self.lbl_base_size = QLabel("")
        self.lbl_export_size = QLabel("")
        self.lbl_zoom_status = QLabel("Zoom: 100%")
        for lbl in (self.lbl_base_size, self.lbl_export_size, self.lbl_zoom_status):
            lbl.setStyleSheet("padding: 0 8px;")
            sb.addPermanentWidget(lbl)

    def _wire_signals(self) -> None:
        self.scene.tool_changed.connect(self._on_scene_tool_changed)
        self.scene.selection_changed_items.connect(self._on_selection_changed)
        self.scene.export_bounds_changed.connect(self._update_status_bounds)
        self.scene.status_hint.connect(self.lbl_hint.setText)
        self.scene.sequence_number_changed.connect(self.properties_bar.set_sequence_next)

        self.scene.undo_stack.canUndoChanged.connect(self.btn_undo.setEnabled)
        self.scene.undo_stack.canRedoChanged.connect(self.btn_redo.setEnabled)
        self.scene.undo_stack.indexChanged.connect(self._on_undo_index_changed)

        self.view.zoom_changed.connect(self._on_zoom_changed)
        self.view.set_default_from_item_requested.connect(self._on_set_default_from_item)
        self.view.editing_text_changed.connect(self._on_editing_text_changed)

        self.properties_bar.style_edited.connect(self._on_properties_style_edited)
        self.properties_bar.set_default_requested.connect(self._on_set_default_requested)
        self.properties_bar.reset_default_requested.connect(self._on_reset_default_requested)
        self.properties_bar.sequence_next_changed.connect(self.scene.set_next_sequence_number)
        self.properties_bar.add_leader_requested.connect(self._on_add_leader_requested)
        self.properties_bar.remove_leader_requested.connect(self._on_remove_leader_requested)

    def _setup_shortcuts(self) -> None:
        # Global window shortcuts safe outside text editing
        sc_copy = QShortcut(QKeySequence("Ctrl+C"), self)
        sc_copy.activated.connect(self.copy_to_clipboard)
        sc_paste = QShortcut(QKeySequence("Ctrl+V"), self)
        sc_paste.activated.connect(self.paste_from_clipboard)
        sc_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        sc_undo.activated.connect(self.scene.undo_stack.undo)
        sc_redo = QShortcut(QKeySequence("Ctrl+Y"), self)
        sc_redo.activated.connect(self.scene.undo_stack.redo)
        sc_redo2 = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        sc_redo2.activated.connect(self.scene.undo_stack.redo)

        self._edit_safe_shortcuts = [sc_copy, sc_paste, sc_undo, sc_redo, sc_redo2]

        sc_save = QShortcut(QKeySequence("Ctrl+S"), self)
        sc_save.activated.connect(self.save_image)
        sc_email = QShortcut(QKeySequence("Ctrl+M"), self)
        sc_email.activated.connect(lambda: self.email_snip(""))
        sc_pin = QShortcut(QKeySequence("Ctrl+P"), self)
        sc_pin.activated.connect(self.pin_to_screen)
        sc_new = QShortcut(QKeySequence("Ctrl+N"), self)
        sc_new.activated.connect(self.new_snip_requested.emit)
        sc_open = QShortcut(QKeySequence("Ctrl+O"), self)
        sc_open.activated.connect(self.open_image_file)
        sc_fit = QShortcut(QKeySequence("Ctrl+0"), self)
        sc_fit.activated.connect(self.view.fit_to_window)

    def _on_editing_text_changed(self, editing: bool) -> None:
        for sc in self._edit_safe_shortcuts:
            sc.setEnabled(not editing)

    # ------------------------------------------------------------------
    # Properties & Defaults Sync
    # ------------------------------------------------------------------
    def sync_defaults_from_settings(self) -> None:
        for tool in ToolType:
            if tool == ToolType.SELECT:
                continue
            self.scene.set_tool_style(tool, self.settings.get_tool_default(tool))
        self.scene.overflow_bg = self.settings.overflow_bg
        if hasattr(self, "combo_margin_bg"):
            idx = self.combo_margin_bg.findData(self.scene.overflow_bg)
            self.combo_margin_bg.setCurrentIndex(max(0, idx))
        if hasattr(self, "btn_snip"):
            self.btn_snip.setToolTip(f"Capture screen region ({self.settings.hotkey} or Ctrl+N)")
        if hasattr(self, "btn_email"):
            self._update_email_button_tooltip()
        if hasattr(self, "properties_bar"):
            self._refresh_properties_bar()

    def _on_scene_tool_changed(self, tool: ToolType) -> None:
        btn = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)
        self._refresh_properties_bar()

    def _on_selection_changed(self, _items: list) -> None:
        self._refresh_properties_bar()

    def _on_undo_index_changed(self, _idx: int) -> None:
        if not self._loading_history and self._active_history_id is not None:
            self._dirty_history = True
        self._refresh_properties_bar()

    def _refresh_properties_bar(self) -> None:
        selected = self.scene.selected_markup_items()
        if selected:
            primary = selected[0]
            single = len(selected) == 1
            can_add_ld = single and isinstance(primary, (CalloutItem, TextBoxItem))
            can_rm_ld = can_add_ld and primary.can_remove_leader()
            has_ld = single and isinstance(primary, TextBoxItem) and len(primary.leaders) > 0
            self.properties_bar.set_context(
                primary.tool_type,
                primary.style,
                selected_mode=True,
                can_add_leader=can_add_ld,
                can_remove_leader=can_rm_ld,
                has_leaders=has_ld,
            )
        else:
            tool = self.scene.active_tool
            self.properties_bar.set_context(
                tool,
                self.scene.get_active_style(tool),
                selected_mode=False,
            )
        self.properties_bar.set_sequence_next(self.scene.next_sequence_number)

    def _on_add_leader_requested(self) -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit(clear_selection=False)
        vp_pt = self.view.viewport().mapFromGlobal(self.cursor().pos())
        init_tip = self.view.mapToScene(vp_pt) if self.view.viewport().rect().contains(vp_pt) else None
        if self.scene.start_add_leader(initial_tip=init_tip):
            self.view.setFocus()
            self._refresh_properties_bar()

    def _on_remove_leader_requested(self) -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit(clear_selection=False)
        if self.scene.remove_selected_leader():
            self.view.setFocus()
            self._refresh_properties_bar()

    def _on_properties_style_edited(self, new_style: MarkupStyle) -> None:
        self.scene.apply_style_to_selection_or_active(new_style)

    def _on_set_default_requested(self, tool: ToolType, style: MarkupStyle) -> None:
        self.settings.set_tool_default(tool, style)
        self.scene.set_tool_style(tool, style)
        name = TOOL_DISPLAY_NAMES.get(tool, tool.value).split(" (")[0]
        self.toast.show_message(f"Saved default style for {name}")

    def _on_reset_default_requested(self, tool: ToolType) -> None:
        style = self.settings.reset_tool_default(tool)
        self.scene.set_tool_style(tool, style)
        self._refresh_properties_bar()
        name = TOOL_DISPLAY_NAMES.get(tool, tool.value).split(" (")[0]
        self.toast.show_message(f"Reset default style for {name}")

    def _on_set_default_from_item(self, item: BaseMarkupItem) -> None:
        self._on_set_default_requested(item.tool_type, item.style)

    def _on_margin_bg_changed(self) -> None:
        bg = str(self.combo_margin_bg.currentData() or "white")
        self.scene.overflow_bg = bg
        self.settings.overflow_bg = bg
        self.settings.save()

    def _on_zoom_changed(self, factor: float) -> None:
        pct = f"{round(factor * 100)}%"
        self.lbl_zoom_btn.setText(pct)
        self.lbl_zoom_status.setText(f"Zoom: {pct}")

    def _update_status_bounds(self, exp_rect: QRectF, expanded: bool) -> None:
        base = self.scene.base_rect()
        self.lbl_base_size.setText(f"Snip: {round(base.width())} × {round(base.height())}")
        if expanded:
            self.lbl_export_size.setText(
                f"Export: {round(exp_rect.width())} × {round(exp_rect.height())} (+Margin)"
            )
            self.lbl_export_size.setStyleSheet("padding: 0 8px; color: #38BDF8; font-weight: 600;")
        else:
            self.lbl_export_size.setText(
                f"Export: {round(exp_rect.width())} × {round(exp_rect.height())}"
            )
            self.lbl_export_size.setStyleSheet("padding: 0 8px; color: #9CA3AF;")

    # ------------------------------------------------------------------
    # Document / Export Actions
    # ------------------------------------------------------------------
    def load_captured_image(self, image: QImage) -> None:
        if self.view.is_editing_text():
            self.view.cancel_text_edit()
        self._sync_active_history_if_dirty()
        self._active_history_id = None
        self._dirty_history = False
        self.scene.set_base_image(image, clear_markups=True)
        self.refresh_recent_snips()
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(0, self.view.fit_to_window)

    def load_document(self, doc_state: dict[str, Any], preserve_history_id: bool = False) -> None:
        if self.view.is_editing_text():
            self.view.cancel_text_edit()
        if not preserve_history_id:
            self._sync_active_history_if_dirty()
            self._active_history_id = None
            self._dirty_history = False
        self.scene.load_document(doc_state)
        self._refresh_properties_bar()
        self.show()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(0, self.view.fit_to_window)

    def open_image_file(self) -> None:
        start_dir = self.settings.last_save_dir or str(Path.home() / "Pictures")
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Image",
            start_dir,
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if not path:
            return
        img = QImage(path)
        if img.isNull():
            self.toast.show_message("Could not load image file")
            return
        self.settings.last_save_dir = str(Path(path).parent)
        self.settings.save()
        self.load_captured_image(img)

    def paste_from_clipboard(self) -> None:
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            self.toast.show_message("Clipboard does not contain an image")
            return
        self.load_captured_image(img)
        self.toast.show_message(f"Pasted image ({img.width()} × {img.height()})")

    def copy_to_clipboard(self) -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit()
        img = self.scene.render_export_image()
        self._record_or_update_history(img, source_action="copy")
        if copy_image_to_clipboard_with_retry(img):
            self.toast.show_message(f"Copied to clipboard ({img.width()} × {img.height()})")
        else:
            self.toast.show_message("Could not copy to clipboard — please try again")

    def save_image(self) -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit()
        img = self.scene.render_export_image()
        start_dir = self.settings.last_save_dir or str(Path.home() / "Pictures")
        default_name = f"Snip_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Annotated Snip",
            str(Path(start_dir) / default_name),
            "PNG Image (*.png);;JPEG Image (*.jpg *.jpeg)",
        )
        if not path:
            return
        if not img.save(path):
            logging.getLogger("snip_and_mark").warning("Editor failed to save image to %s", path)
            self.toast.show_message("Failed to save image")
            return
        self._record_or_update_history(img, source_action="save")
        self.settings.last_save_dir = str(Path(path).parent)
        self.settings.save()
        self.toast.show_message(f"Saved {Path(path).name}")

    def _update_email_button_tooltip(self) -> None:
        fmt = normalize_email_format(self.settings.email_format).upper()
        self.btn_email.setToolTip(
            f"Copy & Email Snip as {fmt} (Ctrl+M) - Right-click for PNG / JPG"
        )

    def _show_email_format_menu(self, pos: QPoint) -> None:
        cur = normalize_email_format(self.settings.email_format)
        menu = QMenu(self)
        act_png = menu.addAction("Email as PNG (.png)")
        act_png.setCheckable(True)
        act_png.setChecked(cur == "png")
        act_jpg = menu.addAction("Email as JPEG (.jpg)")
        act_jpg.setCheckable(True)
        act_jpg.setChecked(cur == "jpg")
        chosen = menu.exec(self.btn_email.mapToGlobal(pos))
        if chosen is act_png:
            self.email_snip("png")
        elif chosen is act_jpg:
            self.email_snip("jpg")

    def email_snip(self, fmt_override: str = "") -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit()
        fmt = normalize_email_format(fmt_override or self.settings.email_format)
        if fmt_override and fmt != self.settings.email_format:
            self.settings.email_format = fmt
            self.settings.save()
            self._update_email_button_tooltip()
        img = self.scene.render_export_image()
        self._record_or_update_history(img, source_action="email")
        outcome = copy_and_email_snip(img, fmt=fmt)
        self.toast.show_message(outcome.message, duration_ms=3200)

    def pin_to_screen(self) -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit()
        img = self.scene.render_export_image()
        self._record_or_update_history(img, source_action="pin")
        doc = self.scene.serialize_document()
        self.hide()
        self.pin_requested.emit(img, doc)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.toast._reposition()

    def closeEvent(self, event) -> None:
        if self.view.is_editing_text():
            self.view.commit_text_edit()
        self._sync_active_history_if_dirty()
        if not self.force_quit and self.settings.minimize_to_tray:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
