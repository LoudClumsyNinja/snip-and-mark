from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from snip_and_mark.config.style import (
    TOOL_CAPABILITIES,
    TOOL_DISPLAY_NAMES,
    MarkupStyle,
    ToolType,
)
from snip_and_mark.ui.icons import make_tool_icon

MARKUP_PALETTE = [
    "#EF4444",  # Red
    "#F97316",  # Orange
    "#FACC15",  # Amber/Yellow
    "#FDE047",  # Highlighter Yellow
    "#22C55E",  # Green
    "#06B6D4",  # Cyan
    "#3B82F6",  # Blue
    "#6366F1",  # Indigo
    "#A855F7",  # Purple
    "#EC4899",  # Magenta
    "#111827",  # Charcoal Black
    "#FFFFFF",  # White
]


class ColorPickerPopup(QFrame):
    color_selected = Signal(str)

    def __init__(self, current_hex: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self._current_hex = current_hex
        self.setStyleSheet(
            "ColorPickerPopup { background-color: #252830; border: 1px solid #4B5563; border-radius: 6px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        grid = QGridLayout()
        grid.setSpacing(4)
        for idx, hex_col in enumerate(MARKUP_PALETTE):
            btn = QPushButton()
            btn.setFixedSize(24, 24)
            border = "#60A5FA" if hex_col.upper() == current_hex.upper() else "#4B5563"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; border: 2px solid {border}; border-radius: 4px; padding: 0; }}"
                f"QPushButton:hover {{ border-color: #FFFFFF; }}"
            )
            btn.clicked.connect(lambda _=False, c=hex_col: self._pick(c))
            grid.addWidget(btn, idx // 6, idx % 6)
        layout.addLayout(grid)

        custom_btn = QPushButton("Custom Color...")
        custom_btn.clicked.connect(self._open_custom)
        layout.addWidget(custom_btn)

    def _pick(self, hex_col: str) -> None:
        self.color_selected.emit(hex_col)
        self.close()

    def _open_custom(self) -> None:
        self.close()
        col = QColorDialog.getColor(QColor(self._current_hex), self.parentWidget(), "Select Color")
        if col.isValid():
            self.color_selected.emit(col.name().upper())


class ColorSwatchButton(QToolButton):
    color_changed = Signal(str)

    def __init__(self, initial_hex: str = "#EF4444", tooltip: str = "Color", parent=None) -> None:
        super().__init__(parent)
        self._color_hex = initial_hex
        self.setFixedSize(26, 24)
        self.setToolTip(tooltip)
        self.clicked.connect(self._show_popup)
        self._refresh_swatch()

    def color_hex(self) -> str:
        return self._color_hex

    def set_color_hex(self, hex_col: str) -> None:
        self._color_hex = hex_col
        self._refresh_swatch()

    def _refresh_swatch(self) -> None:
        pix = QPixmap(16, 16)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QColor("#6B7280"))
        p.setBrush(QColor(self._color_hex))
        p.drawRoundedRect(1, 1, 14, 14, 3, 3)
        p.end()
        self.setIcon(pix)

    def _show_popup(self) -> None:
        popup = ColorPickerPopup(self._color_hex, self)
        popup.color_selected.connect(self._on_picked)
        pos = self.mapToGlobal(self.rect().bottomLeft())
        popup.move(pos)
        popup.show()

    def _on_picked(self, hex_col: str) -> None:
        self.set_color_hex(hex_col)
        self.color_changed.emit(hex_col)


def _make_sep() -> QFrame:
    sep = QFrame()
    sep.setObjectName("PropsSep")
    sep.setFrameShape(QFrame.Shape.VLine)
    return sep


class _HorizontalWheelScrollArea(QScrollArea):
    """Scroll area that maps wheel events horizontally when overflowing."""

    def wheelEvent(self, event: QWheelEvent) -> None:
        hbar = self.horizontalScrollBar()
        if hbar is not None and hbar.maximum() > 0:
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta != 0:
                hbar.setValue(hbar.value() - delta // 2)
                event.accept()
                return
        super().wheelEvent(event)


class PropertiesBar(QFrame):
    """Dynamic context properties bar with persistent per-tool defaults."""

    style_edited = Signal(MarkupStyle)
    set_default_requested = Signal(object, MarkupStyle)
    reset_default_requested = Signal(object)
    sequence_next_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PropertiesBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(44)

        self._current_tool: ToolType = ToolType.CALLOUT
        self._current_style: MarkupStyle = MarkupStyle()
        self._updating: bool = False

        outer_layout = QHBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self._scroll = _HorizontalWheelScrollArea(self)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.viewport().setAutoFillBackground(False)
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:horizontal { height: 4px; background: transparent; margin: 0px; }"
            "QScrollBar::handle:horizontal { background: #4B5563; border-radius: 2px; min-width: 24px; }"
            "QScrollBar::handle:horizontal:hover { background: #6B7280; }"
            "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }"
            "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }"
        )

        self._content = QWidget(self._scroll)
        self._content.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(self._content)
        layout.setContentsMargins(10, 3, 10, 3)
        layout.setSpacing(8)

        self.tool_badge = QLabel("Callout")
        self.tool_badge.setStyleSheet(
            "font-weight: 600; color: #93C5FD; padding: 2px 6px; background: #1E3A8A; border-radius: 4px;"
        )
        layout.addWidget(self.tool_badge)

        self.empty_hint = QLabel("Select a markup to edit its properties, or pick a drawing tool.")
        self.empty_hint.setStyleSheet("color: #9CA3AF;")
        layout.addWidget(self.empty_hint)

        # --- Border Group ---
        self.border_group = QWidget()
        bg_lay = QHBoxLayout(self.border_group)
        bg_lay.setContentsMargins(0, 0, 0, 0)
        bg_lay.setSpacing(5)
        self.chk_border = QCheckBox("Border")
        self.chk_border.toggled.connect(self._emit_style)
        self.btn_border_color = ColorSwatchButton("#EF4444", "Stroke / Border Color")
        self.btn_border_color.color_changed.connect(self._emit_style)
        self.spin_border_width = QDoubleSpinBox()
        self.spin_border_width.setRange(0.5, 40.0)
        self.spin_border_width.setSingleStep(0.5)
        self.spin_border_width.setDecimals(1)
        self.spin_border_width.setSuffix(" px")
        self.spin_border_width.setFixedWidth(70)
        self.spin_border_width.valueChanged.connect(self._emit_style)
        self.combo_border_style = QComboBox()
        self.combo_border_style.addItem("Solid", "solid")
        self.combo_border_style.addItem("Dashed", "dashed")
        self.combo_border_style.addItem("Dotted", "dotted")
        self.combo_border_style.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo_border_style.setMinimumWidth(72)
        self.combo_border_style.currentIndexChanged.connect(self._emit_style)
        self.lbl_stroke_opacity = QLabel("Opacity:")
        self.spin_stroke_opacity = QSpinBox()
        self.spin_stroke_opacity.setRange(10, 100)
        self.spin_stroke_opacity.setSingleStep(5)
        self.spin_stroke_opacity.setSuffix("%")
        self.spin_stroke_opacity.setFixedWidth(62)
        self.spin_stroke_opacity.valueChanged.connect(self._emit_style)
        bg_lay.addWidget(self.chk_border)
        bg_lay.addWidget(self.btn_border_color)
        bg_lay.addWidget(self.spin_border_width)
        bg_lay.addWidget(self.combo_border_style)
        bg_lay.addWidget(self.lbl_stroke_opacity)
        bg_lay.addWidget(self.spin_stroke_opacity)
        bg_lay.addWidget(_make_sep())
        layout.addWidget(self.border_group)

        # --- Fill & Highlight Group ---
        self.fill_group = QWidget()
        fg_lay = QHBoxLayout(self.fill_group)
        fg_lay.setContentsMargins(0, 0, 0, 0)
        fg_lay.setSpacing(5)
        self.chk_fill = QCheckBox("Fill")
        self.chk_fill.toggled.connect(self._emit_style)
        self.btn_fill_color = ColorSwatchButton("#FDE047", "Fill Color")
        self.btn_fill_color.color_changed.connect(self._emit_style)
        self.spin_fill_opacity = QSpinBox()
        self.spin_fill_opacity.setRange(5, 100)
        self.spin_fill_opacity.setSingleStep(5)
        self.spin_fill_opacity.setSuffix("%")
        self.spin_fill_opacity.setFixedWidth(62)
        self.spin_fill_opacity.valueChanged.connect(self._emit_style)
        fg_lay.addWidget(self.chk_fill)
        fg_lay.addWidget(self.btn_fill_color)
        fg_lay.addWidget(self.spin_fill_opacity)
        layout.addWidget(self.fill_group)

        self.chk_highlight = QCheckBox("Highlight")
        self.chk_highlight.setToolTip(
            "Multiply blend mode — highlights shapes & clouds while keeping dark text crisp.\n"
            "Uncheck Border for a borderless highlight box!"
        )
        self.chk_highlight.toggled.connect(self._emit_style)
        layout.addWidget(self.chk_highlight)

        self.fill_sep = _make_sep()
        layout.addWidget(self.fill_sep)

        # --- Text Group ---
        self.text_group = QWidget()
        tg_lay = QHBoxLayout(self.text_group)
        tg_lay.setContentsMargins(0, 0, 0, 0)
        tg_lay.setSpacing(5)
        tg_lay.addWidget(QLabel("Text:"))
        self.btn_text_color = ColorSwatchButton("#111827", "Text Color")
        self.btn_text_color.color_changed.connect(self._emit_style)
        self.spin_font_size = QSpinBox()
        self.spin_font_size.setRange(8, 72)
        self.spin_font_size.setSuffix(" pt")
        self.spin_font_size.setFixedWidth(62)
        self.spin_font_size.valueChanged.connect(self._emit_style)
        self.btn_bold = QToolButton()
        self.btn_bold.setText("B")
        self.btn_bold.setCheckable(True)
        self.btn_bold.setFixedSize(26, 24)
        self.btn_bold.setStyleSheet("QToolButton { font-weight: bold; }")
        self.btn_bold.toggled.connect(self._emit_style)
        tg_lay.addWidget(self.btn_text_color)
        tg_lay.addWidget(self.spin_font_size)
        tg_lay.addWidget(self.btn_bold)
        tg_lay.addWidget(_make_sep())
        layout.addWidget(self.text_group)

        # --- Arrow Group ---
        self.arrow_group = QWidget()
        ag_lay = QHBoxLayout(self.arrow_group)
        ag_lay.setContentsMargins(0, 0, 0, 0)
        ag_lay.setSpacing(5)
        self.chk_arrow_end = QCheckBox("Arrowhead")
        self.chk_arrow_end.toggled.connect(self._emit_style)
        self.lbl_arrow_sz = QLabel("Arrow:")
        self.spin_arrow_size = QSpinBox()
        self.spin_arrow_size.setRange(6, 36)
        self.spin_arrow_size.setSuffix(" px")
        self.spin_arrow_size.setFixedWidth(62)
        self.spin_arrow_size.valueChanged.connect(self._emit_style)
        ag_lay.addWidget(self.chk_arrow_end)
        ag_lay.addWidget(self.lbl_arrow_sz)
        ag_lay.addWidget(self.spin_arrow_size)
        ag_lay.addWidget(_make_sep())
        layout.addWidget(self.arrow_group)

        # --- Cloud Group ---
        self.cloud_group = QWidget()
        cg_lay = QHBoxLayout(self.cloud_group)
        cg_lay.setContentsMargins(0, 0, 0, 0)
        cg_lay.setSpacing(5)
        cg_lay.addWidget(QLabel("Arc:"))
        self.spin_arc_size = QSpinBox()
        self.spin_arc_size.setRange(8, 42)
        self.spin_arc_size.setSuffix(" px")
        self.spin_arc_size.setFixedWidth(62)
        self.spin_arc_size.valueChanged.connect(self._emit_style)
        cg_lay.addWidget(self.spin_arc_size)
        cg_lay.addWidget(_make_sep())
        layout.addWidget(self.cloud_group)

        # --- Sequence Group ---
        self.sequence_group = QWidget()
        sg_lay = QHBoxLayout(self.sequence_group)
        sg_lay.setContentsMargins(0, 0, 0, 0)
        sg_lay.setSpacing(5)
        sg_lay.addWidget(QLabel("Next #:"))
        self.spin_seq_next = QSpinBox()
        self.spin_seq_next.setRange(1, 999)
        self.spin_seq_next.setFixedWidth(56)
        self.spin_seq_next.valueChanged.connect(self._on_seq_changed)
        self.btn_seq_reset = QPushButton("Reset 1")
        self.btn_seq_reset.setFixedHeight(24)
        self.btn_seq_reset.clicked.connect(lambda: self.spin_seq_next.setValue(1))
        sg_lay.addWidget(self.spin_seq_next)
        sg_lay.addWidget(self.btn_seq_reset)
        sg_lay.addWidget(_make_sep())
        layout.addWidget(self.sequence_group)

        # --- Blur Group ---
        self.blur_group = QWidget()
        bl_lay = QHBoxLayout(self.blur_group)
        bl_lay.setContentsMargins(0, 0, 0, 0)
        bl_lay.setSpacing(5)
        bl_lay.addWidget(QLabel("Mode:"))
        self.combo_blur_mode = QComboBox()
        self.combo_blur_mode.addItem("Pixelate", "pixelate")
        self.combo_blur_mode.addItem("Gaussian Blur", "blur")
        self.combo_blur_mode.addItem("Solid Redact", "redact")
        self.combo_blur_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo_blur_mode.setMinimumWidth(116)
        self.combo_blur_mode.currentIndexChanged.connect(self._emit_style)
        self.lbl_blur_strength = QLabel("Strength:")
        self.spin_blur_strength = QSpinBox()
        self.spin_blur_strength.setRange(2, 30)
        self.spin_blur_strength.setFixedWidth(56)
        self.spin_blur_strength.valueChanged.connect(self._emit_style)
        self.btn_redact_color = ColorSwatchButton("#111827", "Redact Fill Color")
        self.btn_redact_color.color_changed.connect(self._on_redact_color_changed)
        bl_lay.addWidget(self.combo_blur_mode)
        bl_lay.addWidget(self.lbl_blur_strength)
        bl_lay.addWidget(self.spin_blur_strength)
        bl_lay.addWidget(self.btn_redact_color)
        bl_lay.addWidget(_make_sep())
        layout.addWidget(self.blur_group)

        layout.addStretch(1)

        # --- Defaults Group (always right-aligned) ---
        self.defaults_group = QWidget()
        df_lay = QHBoxLayout(self.defaults_group)
        df_lay.setContentsMargins(0, 0, 0, 0)
        df_lay.setSpacing(4)
        self.btn_set_default = QToolButton()
        self.btn_set_default.setIcon(make_tool_icon("default_star"))
        self.btn_set_default.setText("Set as Default")
        self.btn_set_default.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_set_default.setToolTip("Save current properties as the persistent default for this tool")
        self.btn_set_default.clicked.connect(self._on_set_default)

        self.btn_reset_default = QToolButton()
        self.btn_reset_default.setIcon(make_tool_icon("reset"))
        self.btn_reset_default.setToolTip("Reset tool default back to built-in style")
        self.btn_reset_default.clicked.connect(
            lambda: self.reset_default_requested.emit(self._current_tool)
        )
        df_lay.addWidget(self.btn_set_default)
        df_lay.addWidget(self.btn_reset_default)
        layout.addWidget(self.defaults_group)

        self._scroll.setWidget(self._content)
        outer_layout.addWidget(self._scroll)

        self.set_context(ToolType.CALLOUT, MarkupStyle(), selected_mode=False)

    def sizeHint(self) -> QSize:
        content_sz = self._content.sizeHint()
        return QSize(max(200, content_sz.width()), self.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(200, self.height())

    def set_sequence_next(self, val: int) -> None:
        self._updating = True
        try:
            self.spin_seq_next.setValue(max(1, int(val)))
        finally:
            self._updating = False
        self._content.adjustSize()
        self.updateGeometry()

    def _on_seq_changed(self, val: int) -> None:
        if not self._updating:
            self.sequence_next_changed.emit(val)

    def set_context(
        self,
        tool: ToolType,
        style: MarkupStyle,
        selected_mode: bool = False,
    ) -> None:
        self._updating = True
        try:
            self._current_tool = tool
            self._current_style = style.clone()

            name = TOOL_DISPLAY_NAMES.get(tool, tool.value).split(" (")[0]
            self.tool_badge.setText(f"{name} (Selected)" if selected_mode else name)

            caps = TOOL_CAPABILITIES.get(tool, set())
            is_select_empty = tool == ToolType.SELECT
            self.empty_hint.setVisible(is_select_empty)
            self.defaults_group.setVisible(not is_select_empty)

            self.border_group.setVisible("border" in caps)
            has_fill = "fill" in caps
            has_highlight = "highlight" in caps
            self.fill_group.setVisible(has_fill)
            self.chk_highlight.setVisible(has_highlight)
            self.fill_sep.setVisible(has_fill or has_highlight)
            self.text_group.setVisible("text" in caps)
            self.arrow_group.setVisible("arrow" in caps)
            self.chk_arrow_end.setVisible("arrow_toggle" in caps)
            self.cloud_group.setVisible("cloud" in caps)
            self.sequence_group.setVisible("sequence" in caps)
            self.blur_group.setVisible("blur" in caps)

            # For stroke-only tools like Highlighter / Pen / Arrow / Line, expose border opacity
            show_stroke_opacity = tool in (
                ToolType.HIGHLIGHTER,
                ToolType.PEN,
                ToolType.ARROW,
                ToolType.LINE,
                ToolType.POLYLINE,
            )
            self.lbl_stroke_opacity.setVisible(show_stroke_opacity)
            self.spin_stroke_opacity.setVisible(show_stroke_opacity)
            # Highlighter doesn't toggle border off or dashed
            self.chk_border.setVisible(tool != ToolType.HIGHLIGHTER)
            self.combo_border_style.setVisible(
                tool not in (ToolType.HIGHLIGHTER, ToolType.SEQUENCE, ToolType.BLUR)
            )

            # Populate widget values
            self.chk_border.setChecked(bool(style.show_border))
            self.btn_border_color.set_color_hex(style.border_color)
            self.spin_border_width.setValue(float(style.border_width))
            idx_st = self.combo_border_style.findData(style.border_style)
            self.combo_border_style.setCurrentIndex(max(0, idx_st))
            self.spin_stroke_opacity.setValue(round(style.border_opacity * 100))

            self.chk_fill.setChecked(bool(style.show_fill))
            self.btn_fill_color.set_color_hex(style.fill_color)
            self.spin_fill_opacity.setValue(round(style.fill_opacity * 100))
            self.chk_highlight.setChecked(bool(style.highlight_fill))

            self.btn_text_color.set_color_hex(style.text_color)
            self.spin_font_size.setValue(int(style.font_size))
            self.btn_bold.setChecked(bool(style.font_bold))

            self.chk_arrow_end.setChecked(bool(style.arrow_end))
            self.spin_arrow_size.setValue(round(style.arrow_size))

            self.spin_arc_size.setValue(round(style.cloud_arc_size))

            idx_bl = self.combo_blur_mode.findData(style.blur_mode)
            self.combo_blur_mode.setCurrentIndex(max(0, idx_bl))
            self.spin_blur_strength.setValue(int(style.blur_strength))
            self.btn_redact_color.set_color_hex(style.fill_color)
            is_redact = style.blur_mode == "redact"
            self.lbl_blur_strength.setVisible(not is_redact)
            self.spin_blur_strength.setVisible(not is_redact)
            self.btn_redact_color.setVisible(is_redact)
        finally:
            self._updating = False
        self._content.adjustSize()
        self.updateGeometry()

    def _on_redact_color_changed(self, hex_col: str) -> None:
        self.btn_fill_color.set_color_hex(hex_col)
        self._emit_style()

    def _read_style_from_controls(self) -> MarkupStyle:
        st = self._current_style.clone()
        st.show_border = self.chk_border.isChecked()
        st.border_color = self.btn_border_color.color_hex()
        st.border_width = float(self.spin_border_width.value())
        st.border_style = str(self.combo_border_style.currentData() or "solid")
        st.border_opacity = self.spin_stroke_opacity.value() / 100.0

        st.show_fill = self.chk_fill.isChecked()
        if self._current_tool == ToolType.BLUR:
            st.fill_color = self.btn_redact_color.color_hex()
        else:
            st.fill_color = self.btn_fill_color.color_hex()
        st.fill_opacity = self.spin_fill_opacity.value() / 100.0
        st.highlight_fill = self.chk_highlight.isChecked()

        st.text_color = self.btn_text_color.color_hex()
        st.font_size = int(self.spin_font_size.value())
        st.font_bold = self.btn_bold.isChecked()

        st.arrow_end = self.chk_arrow_end.isChecked()
        st.arrow_size = float(self.spin_arrow_size.value())

        st.cloud_arc_size = float(self.spin_arc_size.value())

        st.blur_mode = str(self.combo_blur_mode.currentData() or "pixelate")
        st.blur_strength = int(self.spin_blur_strength.value())
        return st

    def _emit_style(self, *_args) -> None:
        if self._updating:
            return
        st = self._read_style_from_controls()
        self._current_style = st.clone()
        if self._current_tool == ToolType.BLUR:
            is_redact = st.blur_mode == "redact"
            self.lbl_blur_strength.setVisible(not is_redact)
            self.spin_blur_strength.setVisible(not is_redact)
            self.btn_redact_color.setVisible(is_redact)
        self.style_edited.emit(st)

    def _on_set_default(self) -> None:
        if self._current_tool == ToolType.SELECT:
            return
        st = self._read_style_from_controls()
        self.set_default_requested.emit(self._current_tool, st)
