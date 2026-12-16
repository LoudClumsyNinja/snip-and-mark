from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetricsF,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QShortcut,
    QTextBlockFormat,
    QTextCursor,
    QTextOption,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsView,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QWidget,
)

from snip_and_mark.canvas.commands import ModifyGeometryCommand, ModifyTextCommand
from snip_and_mark.canvas.items import BaseMarkupItem, CalloutItem, SequencePinItem, TextBoxItem
from snip_and_mark.canvas.items.base import (
    TEXT_PAD_X,
    TEXT_PAD_Y,
    build_qfont,
    qt_alignment_from_style,
)
from snip_and_mark.canvas.scene import MarkupScene
from snip_and_mark.config.style import TOOL_DISPLAY_NAMES, TOOL_SHORTCUTS, ToolType


class _InlinePlainTextEdit(QPlainTextEdit):
    commit_requested = Signal()
    cancel_requested = Signal()
    autosize_requested = Signal()

    def event(self, ev: QEvent) -> bool:
        if (
            ev.type() == QEvent.Type.ShortcutOverride
            and isinstance(ev, QKeyEvent)
            and ev.key() == Qt.Key.Key_F2
            and ev.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Z and (event.modifiers() & Qt.KeyboardModifier.AltModifier):
            self.autosize_requested.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape or (
            event.key() == Qt.Key.Key_F2 and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            self.cancel_requested.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.commit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if event.reason() == Qt.FocusReason.PopupFocusReason:
            return
        self.commit_requested.emit()


class _InlineLineEdit(QLineEdit):
    commit_requested = Signal()
    cancel_requested = Signal()

    def event(self, ev: QEvent) -> bool:
        if (
            ev.type() == QEvent.Type.ShortcutOverride
            and isinstance(ev, QKeyEvent)
            and ev.key() == Qt.Key.Key_F2
            and ev.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape or (
            event.key() == Qt.Key.Key_F2 and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            self.cancel_requested.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if event.reason() == Qt.FocusReason.PopupFocusReason:
            return
        self.commit_requested.emit()


class MarkupView(QGraphicsView):
    zoom_changed = Signal(float)
    set_default_from_item_requested = Signal(object)
    editing_text_changed = Signal(bool)

    def __init__(self, scene: MarkupScene, parent: QWidget | None = None) -> None:
        super().__init__(scene, parent)
        self._zoom: float = 1.0
        self._panning: bool = False
        self._space_down: bool = False
        self._pan_last: QPoint = QPoint()

        self._editing_item: BaseMarkupItem | None = None
        self._editing_widget: QWidget | None = None
        self._editing_old_text: str = ""
        self._editing_old_geom: dict = {}
        self._committing_text: bool = False

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._autosize_shortcut = QShortcut(QKeySequence("Alt+Z"), self)
        self._autosize_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._autosize_shortcut.activated.connect(self.autosize_selected_text_boxes)

        self._f2_edit_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F2), self)
        self._f2_edit_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._f2_edit_shortcut.activated.connect(self.toggle_text_edit_for_selection)

        scene.request_text_edit.connect(self.start_text_edit)

    def set_overlay_transparent(self, enabled: bool) -> None:
        if enabled:
            self.setStyleSheet("QGraphicsView { background: transparent; border: none; }")
            self.viewport().setAutoFillBackground(False)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        else:
            self.setStyleSheet("")
            self.viewport().setAutoFillBackground(True)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def markup_scene(self) -> MarkupScene:
        sc = self.scene()
        assert isinstance(sc, MarkupScene)
        return sc

    def is_editing_text(self) -> bool:
        return self._editing_item is not None

    def toggle_text_edit_for_selection(self) -> bool:
        if self.is_editing_text():
            self.commit_text_edit(clear_selection=False)
            return True
        sc = self.markup_scene()
        if sc._pending_phase is not None or sc._drag_mode is not None:
            return False
        selected = sc.selected_markup_items()
        if len(selected) == 1 and selected[0].supports_text():
            self.start_text_edit(selected[0])
            return True
        return False

    # ------------------------------------------------------------------
    # Zoom & Pan
    # ------------------------------------------------------------------
    def zoom_factor(self) -> float:
        return self._zoom

    def set_zoom(self, factor: float) -> None:
        clamped = max(0.15, min(8.0, float(factor)))
        self.resetTransform()
        self.scale(clamped, clamped)
        self._zoom = clamped
        self.zoom_changed.emit(self._zoom)
        self._apply_inline_editor_style()
        self._reposition_inline_editor()

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom * 1.18)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom / 1.18)

    def zoom_100(self) -> None:
        self.set_zoom(1.0)
        self.centerOn(self.markup_scene().base_rect().center())

    def fit_to_window(self) -> None:
        sc = self.markup_scene()
        target = sc.base_rect()
        exp_rect, expanded = sc.current_export_rect()
        if expanded:
            target = target.united(exp_rect)
        padded = target.adjusted(-40.0, -40.0, 40.0, 40.0)
        vp = self.viewport().rect()
        if vp.width() <= 10 or vp.height() <= 10 or padded.width() <= 1 or padded.height() <= 1:
            return
        scale_x = vp.width() / padded.width()
        scale_y = vp.height() / padded.height()
        factor = min(scale_x, scale_y, 1.5)
        self.set_zoom(factor)
        self.centerOn(target.center())

    def wheelEvent(self, event: QWheelEvent) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0:
                self.set_zoom(self._zoom * 1.15)
            elif delta < 0:
                self.set_zoom(self._zoom / 1.15)
            event.accept()
            return
        super().wheelEvent(event)
        self._reposition_inline_editor()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_down
        ):
            self._panning = True
            self._pan_last = event.pos()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not self.is_editing_text()
            and not self.hasFocus()
        ):
            self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            delta = event.pos() - self._pan_last
            self._pan_last = event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            self._reposition_inline_editor()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() in (
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.LeftButton,
        ):
            self._panning = False
            self.viewport().setCursor(
                Qt.CursorShape.OpenHandCursor if self._space_down else Qt.CursorShape.ArrowCursor
            )
            event.accept()
            return
        super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------
    # Inline Text Editing
    # ------------------------------------------------------------------
    def start_text_edit(self, item: BaseMarkupItem) -> None:
        if not item.supports_text():
            return
        if self._editing_item is item:
            return
        if self._editing_item is not None:
            self.commit_text_edit()

        self._editing_item = item
        self._editing_old_text = item.get_text()
        self._editing_old_geom = item.snapshot_geometry()
        item.set_editing_text(True)

        if isinstance(item, SequencePinItem):
            editor = _InlineLineEdit(self.viewport())
            editor.setText(self._editing_old_text)
            editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            editor.selectAll()
            editor.commit_requested.connect(self.commit_text_edit)
            editor.cancel_requested.connect(self.commit_text_edit)
            self._editing_widget = editor
        else:
            editor = _InlinePlainTextEdit(self.viewport())
            editor.setPlainText(self._editing_old_text)
            editor.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            editor.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            editor.setFrameShape(QFrame.Shape.NoFrame)
            editor.setViewportMargins(0, 0, 0, 0)
            editor.document().setDocumentMargin(0.0)
            editor.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            editor.textChanged.connect(self._on_inline_text_changed)
            editor.commit_requested.connect(self.commit_text_edit)
            editor.cancel_requested.connect(self.commit_text_edit)
            editor.autosize_requested.connect(self.autosize_selected_text_boxes)
            self._editing_widget = editor

        self._apply_inline_editor_style()
        self._reposition_inline_editor()
        self._editing_widget.show()
        self._reposition_inline_editor()
        self._editing_widget.setFocus(Qt.FocusReason.MouseFocusReason)
        self.editing_text_changed.emit(True)
        if isinstance(self._editing_widget, _InlinePlainTextEdit):
            cursor = self._editing_widget.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self._editing_widget.setTextCursor(cursor)
            self._editing_widget.verticalScrollBar().setValue(0)

    def _apply_inline_editor_style(self) -> None:
        item = self._editing_item
        widget = self._editing_widget
        if item is None or widget is None:
            return

        if isinstance(widget, _InlineLineEdit):
            scaled_pt = max(6.0, float(item.style.font_size) * self._zoom)
            font = build_qfont(item.style)
            font.setPointSizeF(scaled_pt)
            widget.setFont(font)
            widget.setStyleSheet(
                f"QLineEdit {{"
                f" background: {item.style.fill_color};"
                f" color: {item.style.text_color};"
                f" border: 2px solid #3B82F6;"
                f" border-radius: 12px;"
                f" font-size: {scaled_pt:.2f}pt;"
                f" font-weight: 700;"
                f"}}"
            )
            return

        if isinstance(widget, _InlinePlainTextEdit):
            font = build_qfont(item.style)
            scaled_pt = max(4.0, float(item.style.font_size) * self._zoom)
            font.setPointSizeF(scaled_pt)
            widget.setFont(font)

            bg_col = QColor("#FFFFFF") if (not item.style.show_fill or item.style.highlight_fill) else QColor(item.style.fill_color)
            txt_col = QColor(item.style.text_color)
            border_col = QColor(item.style.border_color if item.style.show_border else "#3B82F6")
            weight = "700" if item.style.font_bold else "400"
            fstyle = "italic" if item.style.font_italic else "normal"
            family = item.style.font_family.replace('"', '\\"')
            border_px = 1
            pad_x = max(1, round(TEXT_PAD_X * self._zoom) - border_px)
            pad_y = max(0, round(TEXT_PAD_Y * self._zoom) - border_px)
            widget.setStyleSheet(
                f"QPlainTextEdit {{"
                f' font-family: "{family}", "Segoe UI", sans-serif;'
                f" font-size: {scaled_pt:.2f}pt;"
                f" font-weight: {weight};"
                f" font-style: {fstyle};"
                f" background: {bg_col.name()};"
                f" color: {txt_col.name()};"
                f" border: {border_px}px solid {border_col.name()};"
                f" border-radius: 3px;"
                f" padding: {pad_y}px {pad_x}px;"
                f"}}"
            )
            align = qt_alignment_from_style(item.style)
            doc = widget.document()
            opt = doc.defaultTextOption()
            opt.setAlignment(align)
            opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            doc.setDefaultTextOption(opt)
            widget.blockSignals(True)
            try:
                cur = QTextCursor(doc)
                cur.select(QTextCursor.SelectionType.Document)
                fmt = QTextBlockFormat()
                fmt.setAlignment(align)
                cur.mergeBlockFormat(fmt)
            finally:
                widget.blockSignals(False)

    def _on_inline_text_changed(self) -> None:
        if self._editing_item is None or not isinstance(self._editing_widget, _InlinePlainTextEdit):
            return
        self._editing_item.set_text(self._editing_widget.toPlainText())
        self.markup_scene().refresh_handles()
        self._reposition_inline_editor()

    def _reposition_inline_editor(self) -> None:
        if self._editing_item is None or self._editing_widget is None:
            return
        scene_rect = self._editing_item.get_text_edit_scene_rect()
        if scene_rect.isNull():
            return
        tl = self.mapFromScene(scene_rect.topLeft())
        br = self.mapFromScene(scene_rect.bottomRight())
        vp_rect = QRectF(QPointF(tl), QPointF(br)).normalized().toRect()
        vp_rect.setWidth(max(40, vp_rect.width()))
        vp_rect.setHeight(max(20, vp_rect.height()))
        self._editing_widget.setGeometry(vp_rect)

        if isinstance(self._editing_widget, _InlinePlainTextEdit):
            editor = self._editing_widget
            doc = editor.document()
            border_px = 1
            pad_y = max(0, round(TEXT_PAD_Y * self._zoom) - border_px)
            layout = doc.documentLayout()
            total_h = 0.0
            fm = QFontMetricsF(editor.font())
            block = doc.begin()
            while block.isValid():
                bh = layout.blockBoundingRect(block).height()
                if bh <= 1.0:
                    line_cnt = max(1, block.layout().lineCount()) if block.layout() else 1
                    bh = fm.lineSpacing() * line_cnt
                total_h += bh
                block = block.next()
            needed_h = math.ceil(total_h) + 2 * (border_px + pad_y) + 4
            if vp_rect.height() < needed_h:
                vp_rect.setHeight(needed_h)
                editor.setGeometry(vp_rect)
            editor.verticalScrollBar().setValue(0)

    def autosize_selected_text_boxes(self) -> bool:
        if self.is_editing_text():
            editing_target = self._editing_item
            self.commit_text_edit()
            if editing_target is not None:
                editing_target.setSelected(True)

        sc = self.markup_scene()
        selected = sc.selected_markup_items()
        snapshots = []
        for it in selected:
            old_g = it.snapshot_geometry()
            if it.autosize_to_text():
                new_g = it.snapshot_geometry()
                if new_g != old_g:
                    snapshots.append((it, old_g, new_g))
        if snapshots:
            sc.undo_stack.push(ModifyGeometryCommand(sc, snapshots, "Fit Box to Text"))
            return True
        return False

    def commit_text_edit(self, clear_selection: bool = False) -> None:
        if self._editing_item is None or self._committing_text:
            return
        self._committing_text = True
        try:
            item = self._editing_item
            widget = self._editing_widget
            if isinstance(widget, _InlineLineEdit):
                new_text = widget.text()
            elif isinstance(widget, _InlinePlainTextEdit):
                new_text = widget.toPlainText()
            else:
                new_text = item.get_text()

            item.set_text(new_text)
            item.set_editing_text(False)
            new_geom = item.snapshot_geometry()

            self._editing_item = None
            self._editing_widget = None
            if widget is not None:
                widget.hide()
                widget.deleteLater()

            sc = self.markup_scene()
            if new_text != self._editing_old_text or new_geom != self._editing_old_geom:
                sc.undo_stack.push(
                    ModifyTextCommand(
                        sc,
                        item,
                        self._editing_old_text,
                        new_text,
                        self._editing_old_geom,
                        new_geom,
                    )
                )
            else:
                sc.on_scene_mutated()
            if clear_selection:
                sc.clearSelection()
            else:
                if not item.isSelected():
                    sc.clearSelection()
                    item.setSelected(True)
                sc.refresh_handles()
            self.setFocus()
            self.editing_text_changed.emit(False)
        finally:
            self._committing_text = False

    def cancel_text_edit(self) -> None:
        if self._editing_item is None or self._committing_text:
            return
        self._committing_text = True
        try:
            item = self._editing_item
            widget = self._editing_widget
            item.set_text(self._editing_old_text)
            item.restore_geometry(self._editing_old_geom)
            item.set_editing_text(False)

            self._editing_item = None
            self._editing_widget = None
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            self.markup_scene().on_scene_mutated()
            self.setFocus()
            self.editing_text_changed.emit(False)
        finally:
            self._committing_text = False

    # ------------------------------------------------------------------
    # Context Menu & Keyboard Shortcuts
    # ------------------------------------------------------------------
    def contextMenuEvent(self, event) -> None:
        if self.is_editing_text():
            super().contextMenuEvent(event)
            return

        sc = self.markup_scene()
        scene_pos = self.mapToScene(event.pos())
        selected = sc.selected_markup_items()
        if not selected:
            super().contextMenuEvent(event)
            return

        primary = selected[0]
        menu = QMenu(self)

        if len(selected) == 1 and primary.supports_text():
            act_edit = menu.addAction("Edit Text\tF2")
            act_edit.triggered.connect(lambda: self.start_text_edit(primary))

        if any(it.supports_text() and not isinstance(it, SequencePinItem) for it in selected):
            act_fit = menu.addAction("Fit Box to Text\tAlt+Z")
            act_fit.triggered.connect(self.autosize_selected_text_boxes)

        if len(selected) == 1 and isinstance(primary, TextBoxItem):
            def _rotate_to(new_angle: float, label: str) -> None:
                old_g = primary.snapshot_geometry()
                primary.set_angle(new_angle)
                new_g = primary.snapshot_geometry()
                if new_g != old_g:
                    sc.undo_stack.push(
                        ModifyGeometryCommand(sc, [(primary, old_g, new_g)], label)
                    )

            menu.addAction("Rotate 90° CW").triggered.connect(
                lambda: _rotate_to(primary.angle + 90.0, "Rotate Text Box 90° CW")
            )
            menu.addAction("Rotate 90° CCW").triggered.connect(
                lambda: _rotate_to(primary.angle - 90.0, "Rotate Text Box 90° CCW")
            )
            if abs(primary.angle) >= 1e-6:
                menu.addAction("Reset Rotation (0°)").triggered.connect(
                    lambda: _rotate_to(0.0, "Reset Text Box Rotation")
                )

        if len(selected) == 1 and isinstance(primary, (CalloutItem, TextBoxItem)):
            act_add_leader = menu.addAction("Add Leader Arrow")
            act_add_leader.triggered.connect(
                lambda: sc.start_add_leader(primary, initial_tip=scene_pos)
            )

            if primary.can_remove_leader():
                hit_idx = primary.leader_index_at(scene_pos)
                if hit_idx is not None:
                    menu.addAction("Delete This Leader").triggered.connect(
                        lambda _=False, idx=hit_idx: sc.remove_selected_leader(idx)
                    )
                else:
                    menu.addAction("Remove Last Leader").triggered.connect(
                        lambda: sc.remove_selected_leader(-1)
                    )

        menu.addSeparator()

        if len(selected) == 1:
            tname = TOOL_DISPLAY_NAMES.get(primary.tool_type, primary.tool_type.value)
            act_default = menu.addAction(f"Set as Default for {tname}")
            act_default.triggered.connect(
                lambda: self.set_default_from_item_requested.emit(primary)
            )

        act_dup = menu.addAction("Duplicate\tCtrl+D")
        act_dup.triggered.connect(lambda: sc.duplicate_selected())

        if len(selected) == 1:
            act_front = menu.addAction("Bring to Front")
            act_front.triggered.connect(lambda: sc.bring_to_front(primary))
            act_back = menu.addAction("Send to Back")
            act_back.triggered.connect(lambda: sc.send_to_back(primary))

        menu.addSeparator()
        act_del = menu.addAction("Delete\tDel")
        act_del.triggered.connect(sc.delete_selected)

        menu.exec(event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.is_editing_text():
            super().keyPressEvent(event)
            return

        sc = self.markup_scene()
        key = event.key()
        mods = event.modifiers()

        if key == Qt.Key.Key_Shift and not event.isAutoRepeat():
            if sc.update_drag_modifiers(mods | Qt.KeyboardModifier.ShiftModifier):
                event.accept()
                return

        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down = True
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return

        if key == Qt.Key.Key_F2 and mods == Qt.KeyboardModifier.NoModifier:
            if self.toggle_text_edit_for_selection():
                event.accept()
                return

        if key == Qt.Key.Key_Escape:
            if sc.handle_escape():
                event.accept()
                return

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if sc.finish_polyline_if_active():
                event.accept()
                return

        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if sc.selected_markup_items():
                sc.delete_selected()
                event.accept()
                return

        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_D:
            sc.duplicate_selected()
            event.accept()
            return

        if (mods & Qt.KeyboardModifier.AltModifier) and key == Qt.Key.Key_Z:
            if self.autosize_selected_text_boxes():
                event.accept()
                return

        if mods == Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_A:
            for it in sc.markup_items():
                it.setSelected(True)
            event.accept()
            return

        # Nudge selected items with arrow keys
        step = 10.0 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
        if key == Qt.Key.Key_Left and sc.selected_markup_items():
            sc.nudge_selected(-step, 0.0)
            event.accept()
            return
        if key == Qt.Key.Key_Right and sc.selected_markup_items():
            sc.nudge_selected(step, 0.0)
            event.accept()
            return
        if key == Qt.Key.Key_Up and sc.selected_markup_items():
            sc.nudge_selected(0.0, -step)
            event.accept()
            return
        if key == Qt.Key.Key_Down and sc.selected_markup_items():
            sc.nudge_selected(0.0, step)
            event.accept()
            return

        # Single-letter tool shortcuts (when no Ctrl/Alt modifiers)
        if mods in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
            text_key = event.text().upper()
            for tool, shortcut in TOOL_SHORTCUTS.items():
                if text_key == shortcut:
                    sc.set_active_tool(tool)
                    event.accept()
                    return

        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Shift and not event.isAutoRepeat():
            eff_mods = event.modifiers() & ~Qt.KeyboardModifier.ShiftModifier
            if self.markup_scene().update_drag_modifiers(eff_mods):
                event.accept()
                return
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down = False
            if not self._panning:
                self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def event(self, ev: QEvent) -> bool:
        if (
            ev.type() == QEvent.Type.ShortcutOverride
            and isinstance(ev, QKeyEvent)
            and ev.key() == Qt.Key.Key_F2
            and ev.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            ev.accept()
            return True
        if ev.type() == QEvent.Type.Resize:
            self._reposition_inline_editor()
        return super().event(ev)
