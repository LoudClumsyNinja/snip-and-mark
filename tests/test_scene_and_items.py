from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from snip_and_mark.canvas.commands import (
    AddItemCommand,
    ModifyGeometryCommand,
    ModifyStyleCommand,
    ModifyTextCommand,
    RemoveItemsCommand,
)
from snip_and_mark.canvas.items import (
    ArrowItem,
    BlurItem,
    CalloutItem,
    CalloutLeader,
    CloudItem,
    CloudPlusItem,
    EllipseItem,
    HighlighterItem,
    LineItem,
    PenItem,
    PolylineItem,
    RectItem,
    SequencePinItem,
    TextBoxItem,
    deserialize_item,
)
from snip_and_mark.canvas.scene import MarkupScene
from snip_and_mark.canvas.view import MarkupView
from snip_and_mark.config.style import BUILTIN_TOOL_DEFAULTS, MarkupStyle, ToolType


@pytest.fixture(scope="session")
def qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def make_test_screenshot() -> QImage:
    """400x300 white background with a black horizontal text-like bar at y=100..120."""
    img = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.fillRect(0, 100, 400, 20, QColor("#000000"))
    p.end()
    return img


def test_all_tool_items_handles_move_style_and_roundtrip(qt_app) -> None:
    scene = MarkupScene(make_test_screenshot())

    items = [
        CalloutItem(
            QRectF(180, 40, 150, 38),
            [CalloutLeader(QPointF(80, 110), QPointF(156, 59), True)],
            text="Check dimension",
            style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
        ),
        CloudItem(QRectF(30, 40, 90, 60), style=BUILTIN_TOOL_DEFAULTS[ToolType.CLOUD]),
        CloudPlusItem(
            QRectF(40, 140, 100, 60),
            QRectF(180, 150, 140, 38),
            text="Rev 2",
            style=BUILTIN_TOOL_DEFAULTS[ToolType.CLOUD_PLUS],
        ),
        RectItem(QRectF(50, 50, 80, 40), style=BUILTIN_TOOL_DEFAULTS[ToolType.RECT]),
        EllipseItem(QRectF(70, 70, 80, 50), style=BUILTIN_TOOL_DEFAULTS[ToolType.ELLIPSE]),
        ArrowItem(QPointF(20, 20), QPointF(120, 80), style=BUILTIN_TOOL_DEFAULTS[ToolType.ARROW]),
        LineItem(QPointF(20, 40), QPointF(140, 40), style=BUILTIN_TOOL_DEFAULTS[ToolType.LINE]),
        PolylineItem(
            [QPointF(10, 10), QPointF(60, 40), QPointF(110, 20)],
            style=BUILTIN_TOOL_DEFAULTS[ToolType.POLYLINE],
        ),
        HighlighterItem(
            [QPointF(20, 110), QPointF(120, 110), QPointF(220, 110)],
            style=BUILTIN_TOOL_DEFAULTS[ToolType.HIGHLIGHTER],
        ),
        PenItem(
            [QPointF(20, 200), QPointF(50, 220), QPointF(90, 205)],
            style=BUILTIN_TOOL_DEFAULTS[ToolType.PEN],
        ),
        TextBoxItem(QRectF(100, 220, 140, 36), text="Note", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX]),
        SequencePinItem(QPointF(300, 240), label="1", radius=16.0, style=BUILTIN_TOOL_DEFAULTS[ToolType.SEQUENCE]),
        BlurItem(QRectF(220, 210, 80, 40), style=BUILTIN_TOOL_DEFAULTS[ToolType.BLUR]),
    ]

    for idx, item in enumerate(items):
        item.setZValue(float(idx + 1))
        scene.addItem(item)
        handles = item.get_handles()
        assert len(handles) > 0, f"{type(item).__name__} returned no handles"

        # Test handle drag
        before_snap = item.snapshot_geometry()
        item.begin_geometry_edit()
        first_h = handles[0]
        item.drag_handle(first_h.id, first_h.scene_pos + QPointF(8.0, 6.0))
        item.end_geometry_edit()
        assert item.snapshot_geometry() != before_snap

        # Test translate
        moved_snap = item.snapshot_geometry()
        item.translate_all(12.0, -5.0)
        assert item.snapshot_geometry() != moved_snap

        # Test style update & serialization round-trip
        new_style = item.style.clone()
        new_style.border_color = "#3B82F6"
        item.apply_style(new_style)

        payload = item.to_dict()
        restored = deserialize_item(payload)
        assert type(restored) is type(item)
        assert restored.to_dict() == payload


def test_highlight_fill_without_border_pixel_math(qt_app) -> None:
    scene = MarkupScene(make_test_screenshot())
    style = MarkupStyle(
        show_border=False,
        show_fill=True,
        fill_color="#FDE047",
        fill_opacity=0.7,
        highlight_fill=True,
    )
    rect = RectItem(QRectF(50, 80, 150, 70), style=style)
    scene.addItem(rect)

    out = scene.render_export_image()
    assert out.width() == 400
    assert out.height() == 300

    # White background under rect -> tinted yellow
    yellow_px = out.pixelColor(100, 85)
    assert yellow_px.red() > 240
    assert yellow_px.green() > 230
    assert yellow_px.blue() < 150

    # Black bar under rect -> remains pure black via Multiply blend
    black_px = out.pixelColor(100, 110)
    assert black_px.red() < 10
    assert black_px.green() < 10
    assert black_px.blue() < 10

    # 1px outside rect -> pure white (borderless)
    outside_left = out.pixelColor(48, 85)
    outside_right = out.pixelColor(202, 85)
    assert outside_left.red() >= 250 and outside_left.green() >= 250 and outside_left.blue() >= 250
    assert outside_right.red() >= 250 and outside_right.green() >= 250 and outside_right.blue() >= 250


def test_callout_independent_box_drag_and_multi_leader(qt_app) -> None:
    callout = CalloutItem(
        box_rect=QRectF(200.0, 80.0, 140.0, 40.0),
        leaders=[CalloutLeader(tip=QPointF(100.0, 100.0), knee=QPointF(176.0, 100.0), auto_knee=True)],
        text="Issue here",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    anchor_before, _ = callout._leader_anchor_and_knee(callout.leaders[0])
    assert anchor_before.x() == callout.box_rect.left()

    # Drag box horizontally to the left of the tip (tip stays pinned!)
    callout.translate_all(-200.0, 0.0, region="move_box")
    assert callout.leaders[0].tip == QPointF(100.0, 100.0)
    anchor_after, _ = callout._leader_anchor_and_knee(callout.leaders[0])
    assert anchor_after.x() == callout.box_rect.right()

    # Add a second leader
    callout.add_leader(QPointF(260.0, 200.0))
    assert len(callout.leaders) == 2
    restored = deserialize_item(callout.to_dict())
    assert isinstance(restored, CalloutItem)
    assert len(restored.leaders) == 2


def test_cloud_plus_perimeter_anchoring(qt_app) -> None:
    cp = CloudPlusItem(
        cloud_rect=QRectF(40.0, 60.0, 100.0, 80.0),
        box_rect=QRectF(220.0, 80.0, 140.0, 38.0),
        text="Cloud comment",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CLOUD_PLUS],
    )
    orig_box = QRectF(cp.box_rect)
    orig_bounds = cp.boundingRect()

    cp.translate_all(0.0, 80.0, region="move_cloud")
    assert cp.box_rect == orig_box
    assert cp.cloud_rect.top() == 140.0
    assert cp.boundingRect() != orig_bounds


def test_blur_item_modes_and_live_move(qt_app) -> None:
    # Draw crisp checkerboard in top-left (0..80, 0..80) so blur/pixelate changes pixels visibly
    img = make_test_screenshot()
    p = QPainter(img)
    for y in range(0, 80, 8):
        for x in range(0, 80, 8):
            p.fillRect(x, y, 4, 4, QColor("#000000"))
    p.end()

    scene = MarkupScene(img)
    style = BUILTIN_TOOL_DEFAULTS[ToolType.BLUR].clone()
    style.blur_mode = "pixelate"
    style.blur_strength = 16
    blur = BlurItem(QRectF(0, 0, 64, 64), style=style)
    scene.addItem(blur)

    out_pix = scene.render_export_image()
    # Original sharp pixel at (0,0) was pure black and (4,0) was pure white; pixelated should average them
    c0 = out_pix.pixelColor(0, 0)
    assert 10 < c0.red() < 245

    # Gaussian blur mode
    style_blur = style.clone()
    style_blur.blur_mode = "blur"
    style_blur.blur_strength = 6
    blur.apply_style(style_blur)
    out_g = scene.render_export_image()
    cg = out_g.pixelColor(10, 10)
    assert 10 < cg.red() < 245

    # Redact mode
    style_red = style.clone()
    style_red.blur_mode = "redact"
    style_red.fill_color = "#111827"
    blur.apply_style(style_red)
    out_r = scene.render_export_image()
    assert out_r.pixelColor(10, 10).name().upper() == "#111827"

    # Moving blur item restores original area to sharp unblurred pixels!
    blur.translate_all(200.0, 150.0)
    out_moved = scene.render_export_image()
    assert out_moved.pixelColor(1, 1) == QColor("#000000")
    assert out_moved.pixelColor(5, 1) == QColor("#FFFFFF")
    assert out_moved.pixelColor(210, 160).name().upper() == "#111827"


def test_overflow_export_bounds_expansion(qt_app) -> None:
    scene = MarkupScene(make_test_screenshot())  # 400x300
    callout = CalloutItem(
        box_rect=QRectF(410.0, 50.0, 140.0, 40.0),  # right = 550 (150px past right edge)
        leaders=[CalloutLeader(tip=QPointF(350.0, 70.0), knee=QPointF(386.0, 70.0), auto_knee=True)],
        text="Outside edge note",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    scene.addItem(callout)

    out = scene.render_export_image(overflow_bg="white")
    assert out.width() > 550
    assert out.height() == 300


def test_undo_redo_and_document_serialization(qt_app) -> None:
    scene = MarkupScene(make_test_screenshot())
    box = TextBoxItem(QRectF(50, 50, 120, 36), text="Before", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX])

    # Add
    scene.undo_stack.push(AddItemCommand(scene, box))
    assert len(scene.markup_items()) == 1

    # Move
    old_g = box.snapshot_geometry()
    box.translate_all(30.0, 20.0)
    new_g = box.snapshot_geometry()
    scene.undo_stack.push(ModifyGeometryCommand(scene, [(box, old_g, new_g)]))
    assert box.rect.topLeft() == QPointF(80.0, 70.0)

    # Style
    old_s = box.style.clone()
    new_s = old_s.clone()
    new_s.border_color = "#22C55E"
    scene.undo_stack.push(ModifyStyleCommand(scene, [(box, old_s, new_s)]))
    assert box.style.border_color == "#22C55E"

    # Text
    g_before_txt = box.snapshot_geometry()
    box.set_text("After edit")
    g_after_txt = box.snapshot_geometry()
    scene.undo_stack.push(ModifyTextCommand(scene, box, "Before", "After edit", g_before_txt, g_after_txt))
    assert box.get_text() == "After edit"

    # Delete
    scene.undo_stack.push(RemoveItemsCommand(scene, [box]))
    assert len(scene.markup_items()) == 0

    # Undo all the way back step-by-step
    scene.undo_stack.undo()  # restore delete
    assert len(scene.markup_items()) == 1
    scene.undo_stack.undo()  # undo text
    assert box.get_text() == "Before"
    scene.undo_stack.undo()  # undo style
    assert box.style.border_color == old_s.border_color
    scene.undo_stack.undo()  # undo move
    assert box.rect.topLeft() == QPointF(50.0, 50.0)
    scene.undo_stack.undo()  # undo add
    assert len(scene.markup_items()) == 0

    # Redo back to populated and test document serialize/reload (Pin Re-Edit flow)
    for _ in range(4):
        scene.undo_stack.redo()
    doc = scene.serialize_document()

    scene2 = MarkupScene()
    scene2.load_document(doc)
    reloaded = scene2.markup_items()
    assert len(reloaded) == 1
    assert isinstance(reloaded[0], TextBoxItem)
    assert reloaded[0].get_text() == "After edit"
    assert reloaded[0].style.border_color == "#22C55E"


def test_alt_z_autosize_and_wrap_safe_resize(qt_app) -> None:
    scene = MarkupScene(make_test_screenshot())
    view = MarkupView(scene)

    # 1. Oversized boxes shrink tightly via Alt+Z (autosize_selected_text_boxes), including single-line height < 30px
    tb = TextBoxItem(
        QRectF(40.0, 40.0, 260.0, 120.0),
        text="OK",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX],
    )
    # Callout whose leader tip is to the right of box_rect -> right edge stays anchored on Alt+Z
    callout = CalloutItem(
        box_rect=QRectF(50.0, 80.0, 240.0, 90.0),
        leaders=[CalloutLeader(tip=QPointF(340.0, 110.0), knee=QPointF(314.0, 110.0), auto_knee=True)],
        text="OK",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    cp = CloudPlusItem(
        cloud_rect=QRectF(20.0, 200.0, 90.0, 60.0),
        box_rect=QRectF(160.0, 200.0, 220.0, 80.0),
        text="OK",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CLOUD_PLUS],
    )
    scene.addItem(tb)
    scene.addItem(callout)
    scene.addItem(cp)

    orig_callout_right = callout.box_rect.right()
    orig_tb_snap = tb.snapshot_geometry()
    for it in (tb, callout, cp):
        it.setSelected(True)

    assert view.autosize_selected_text_boxes() is True
    assert tb.rect.width() < 80.0
    assert tb.rect.height() < 30.0
    assert callout.box_rect.width() < 80.0
    assert callout.box_rect.height() < 30.0
    assert callout.box_rect.right() == pytest.approx(orig_callout_right)
    assert cp.box_rect.width() < 80.0
    assert cp.box_rect.height() < 30.0

    # Undo restores original geometry
    scene.undo_stack.undo()
    assert tb.snapshot_geometry() == orig_tb_snap

    # 2. Alt+Z also works while inline editing is active
    tb.set_text("Yes")
    view.start_text_edit(tb)
    assert view.is_editing_text() is True
    tb.set_text("Hi")
    assert view.autosize_selected_text_boxes() is True
    assert view.is_editing_text() is False
    assert tb.rect.width() < 80.0
    assert tb.rect.height() < 30.0

    # 3. Wrap-safe resize: narrowing width wraps text & grows height; cannot shrink height to clip text
    long_text = "This is a much longer annotation note that wraps onto multiple lines"
    for item_kind in ("textbox", "callout", "cloud_plus"):
        if item_kind == "textbox":
            it = TextBoxItem(
                QRectF(20.0, 20.0, 260.0, 28.0),
                text=long_text,
                style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX],
                manual_width=True,
            )
            it.auto_fit_height()
            get_rect = lambda obj: obj.rect
            prefix = ""
        elif item_kind == "callout":
            it = CalloutItem(
                box_rect=QRectF(20.0, 20.0, 260.0, 28.0),
                leaders=[CalloutLeader(tip=QPointF(10.0, 35.0), knee=QPointF(15.0, 35.0), auto_knee=True)],
                text=long_text,
                style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
                manual_width=True,
            )
            it.auto_fit_text_box()
            get_rect = lambda obj: obj.box_rect
            prefix = "box_"
        else:
            it = CloudPlusItem(
                cloud_rect=QRectF(10.0, 120.0, 60.0, 40.0),
                box_rect=QRectF(90.0, 120.0, 260.0, 28.0),
                text=long_text,
                style=BUILTIN_TOOL_DEFAULTS[ToolType.CLOUD_PLUS],
                manual_width=True,
            )
            it.auto_fit_text_box()
            get_rect = lambda obj: obj.box_rect
            prefix = "box_"

        start_rect = QRectF(get_rect(it))
        it.begin_geometry_edit()
        # Drag east handle narrow -> text wraps and height auto-grows beyond start_rect.height()
        it.drag_handle(f"{prefix}e", QPointF(start_rect.left() + 85.0, start_rect.center().y()))
        narrowed = QRectF(get_rect(it))
        assert narrowed.width() == pytest.approx(85.0)
        assert narrowed.height() > start_rect.height() + 20.0

        # Widening back within the same drag restores unwrapped height cleanly
        it.drag_handle(f"{prefix}e", QPointF(start_rect.right(), start_rect.center().y()))
        rewidened = QRectF(get_rect(it))
        assert rewidened.height() == pytest.approx(start_rect.height())

        # Dragging south handle upward cannot shrink height smaller than required wrapped height
        it.drag_handle(f"{prefix}s", QPointF(start_rect.center().x(), start_rect.top() + 5.0))
        clamped_s = QRectF(get_rect(it))
        assert clamped_s.height() >= start_rect.height()

        # Dragging north handle downward cannot cover text
        it.drag_handle(f"{prefix}n", QPointF(start_rect.center().x(), start_rect.bottom() - 5.0))
        clamped_n = QRectF(get_rect(it))
        assert clamped_n.height() >= start_rect.height()
        it.end_geometry_edit()


def test_inline_text_editor_matches_zoom_font_and_shows_all_lines(qt_app) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPlainTextEdit
    from snip_and_mark.ui.theme import DARK_QSS

    qt_app.setStyleSheet(DARK_QSS)
    scene = MarkupScene(make_test_screenshot())
    view = MarkupView(scene)
    view.resize(800, 600)
    view.set_zoom(1.0 / 1.5)  # Simulate 150% DPI scaling overlay

    style = BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT].clone()
    style.font_size = 9
    callout = CalloutItem(
        box_rect=QRectF(100.0, 100.0, 200.0, 40.0),
        leaders=[CalloutLeader(tip=QPointF(40.0, 110.0), knee=QPointF(76.0, 110.0), auto_knee=True)],
        text="Line one\nLine two\nLine three",
        style=style,
        manual_width=True,
    )
    callout.auto_fit_text_box()
    scene.addItem(callout)

    view.start_text_edit(callout)
    editor = view._editing_widget
    assert isinstance(editor, QPlainTextEdit)
    assert "font-size: 6.00pt;" in editor.styleSheet()
    assert editor.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert editor.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert editor.verticalScrollBar().value() == 0

    # Ensure editor height fits all 3 lines at zoomed font size without clipping
    assert editor.height() >= round(callout.box_rect.height() / 1.5)
    view.commit_text_edit()


def test_escape_cancels_mid_drag_and_alt_clone(qt_app) -> None:
    scene = MarkupScene(make_test_screenshot())
    box = TextBoxItem(QRectF(40.0, 40.0, 120.0, 32.0), text="Keep", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX])
    scene.addItem(box)
    box.setSelected(True)
    orig_snap = box.snapshot_geometry()

    # Simulate mid-move drag cancelled via Escape
    scene._drag_mode = "move"
    scene._drag_orig_snapshots = [(box, orig_snap)]
    box.translate_all(50.0, 40.0)
    assert box.rect.topLeft() == QPointF(90.0, 80.0)
    assert scene.handle_escape() is True
    assert box.snapshot_geometry() == orig_snap

    # Simulate mid-Alt+Clone drag cancelled via Escape -> cloned item removed
    clone = TextBoxItem(QRectF(60.0, 60.0, 120.0, 32.0), text="Clone", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX])
    scene.addItem(clone)
    scene._drag_mode = "move_clone"
    scene._drag_cloned_items = [clone]
    assert len(scene.markup_items()) == 2
    assert scene.handle_escape() is True
    assert len(scene.markup_items()) == 1
    assert clone.scene() is None


def test_inline_editor_ignores_popup_focus_out(qt_app) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent

    scene = MarkupScene(make_test_screenshot())
    view = MarkupView(scene)
    tb = TextBoxItem(QRectF(40.0, 40.0, 140.0, 32.0), text="Hello", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX])
    scene.addItem(tb)

    view.start_text_edit(tb)
    assert view.is_editing_text() is True
    editor = view._editing_widget
    assert editor is not None

    # PopupFocusReason (e.g. right-click context menu) must not close the inline editor
    editor.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.PopupFocusReason))
    assert view.is_editing_text() is True

    # Normal focus out commits and closes the editor
    editor.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))
    assert view.is_editing_text() is False


def test_progressive_escape_from_callout_text_edit(qt_app) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QGraphicsSceneMouseEvent

    scene = MarkupScene(make_test_screenshot())
    view = MarkupView(scene)
    scene.set_active_tool(ToolType.CALLOUT)

    callout = CalloutItem(
        box_rect=QRectF(120.0, 60.0, 140.0, 30.0),
        leaders=[CalloutLeader(tip=QPointF(50.0, 75.0), knee=QPointF(96.0, 75.0), auto_knee=True)],
        text="",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    scene.addItem(callout)
    callout.setSelected(True)
    view.start_text_edit(callout)

    editor = view._editing_widget
    assert editor is not None
    editor.setPlainText("Callout note")

    # 1st Esc: exits text box, keeps typed text, keeps callout selected (handles visible), keeps CALLOUT tool
    esc1 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    editor.keyPressEvent(esc1)
    assert view.is_editing_text() is False
    assert callout.get_text() == "Callout note"
    assert scene.selected_markup_items() == [callout]
    assert len(scene._handle_grips) > 0
    assert scene.active_tool == ToolType.CALLOUT

    # While still in CALLOUT tool, user can immediately drag the selected box or its handles without creating a new callout
    orig_tip = QPointF(callout.leaders[0].tip)
    tip_handle_pos = next(h.scene_pos for h in callout.get_handles() if h.id == "tip_0")
    press_h = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMousePress)
    press_h.setScenePos(tip_handle_pos)
    press_h.setButton(Qt.MouseButton.LeftButton)
    press_h.setButtons(Qt.MouseButton.LeftButton)
    scene.mousePressEvent(press_h)
    move_h = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseMove)
    move_h.setScenePos(tip_handle_pos + QPointF(10.0, 15.0))
    move_h.setButtons(Qt.MouseButton.LeftButton)
    scene.mouseMoveEvent(move_h)
    rel_h = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease)
    rel_h.setScenePos(tip_handle_pos + QPointF(10.0, 15.0))
    rel_h.setButton(Qt.MouseButton.LeftButton)
    scene.mouseReleaseEvent(rel_h)
    assert callout.leaders[0].tip == orig_tip + QPointF(10.0, 15.0)
    assert len(scene.markup_items()) == 1

    orig_box_pos = callout.box_rect.topLeft()
    box_center = callout.box_rect.center()
    press_b = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMousePress)
    press_b.setScenePos(box_center)
    press_b.setButton(Qt.MouseButton.LeftButton)
    press_b.setButtons(Qt.MouseButton.LeftButton)
    scene.mousePressEvent(press_b)
    move_b = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseMove)
    move_b.setScenePos(box_center + QPointF(20.0, 12.0))
    move_b.setButtons(Qt.MouseButton.LeftButton)
    scene.mouseMoveEvent(move_b)
    rel_b = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease)
    rel_b.setScenePos(box_center + QPointF(20.0, 12.0))
    rel_b.setButton(Qt.MouseButton.LeftButton)
    scene.mouseReleaseEvent(rel_b)
    assert callout.box_rect.topLeft() == orig_box_pos + QPointF(20.0, 12.0)
    assert len(scene.markup_items()) == 1

    # 2nd Esc: deselects callout while keeping CALLOUT tool ready for another markup
    esc2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    view.keyPressEvent(esc2)
    assert scene.selected_markup_items() == []
    assert scene.active_tool == ToolType.CALLOUT

    # 3rd Esc: switches tool back to SELECT
    esc3 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    view.keyPressEvent(esc3)
    assert scene.active_tool == ToolType.SELECT
    assert scene.selected_markup_items() == []

    # 4th Esc: scene no longer consumes Escape
    assert scene.handle_escape() is False


def test_textbox_rotation_handles_resize_export_and_roundtrip(qt_app) -> None:
    import math
    from PySide6.QtCore import Qt

    scene = MarkupScene(make_test_screenshot())

    callout = CalloutItem(
        box_rect=QRectF(180.0, 40.0, 140.0, 36.0),
        leaders=[CalloutLeader(QPointF(80.0, 80.0), QPointF(156.0, 58.0), True)],
        text="Comment",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    cloud_plus = CloudPlusItem(
        cloud_rect=QRectF(20.0, 140.0, 90.0, 60.0),
        box_rect=QRectF(150.0, 150.0, 120.0, 36.0),
        text="Cloud+",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CLOUD_PLUS],
    )
    tb = TextBoxItem(
        QRectF(100.0, 100.0, 140.0, 44.0),
        text="Rotate me",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX],
    )
    scene.addItem(callout)
    scene.addItem(cloud_plus)
    scene.addItem(tb)

    assert all(h.id != "rotate" for h in callout.get_handles())
    assert all(h.id != "rotate" for h in cloud_plus.get_handles())
    assert any(h.id == "rotate" for h in tb.get_handles())

    # Drag rotate handle to 90 deg (center is (170, 122), dragging straight right -> 90 deg)
    c = tb.rect.center()
    old_snap = tb.snapshot_geometry()
    tb.begin_geometry_edit()
    tb.drag_handle("rotate", QPointF(c.x() + 60.0, c.y()))
    tb.end_geometry_edit()
    assert abs(tb.angle - 90.0) < 0.5

    # Shift-drag snaps to 15-degree increments (~41 deg -> 45 deg)
    rad = math.radians(41.0 - 90.0)
    tb.begin_geometry_edit()
    tb.drag_handle(
        "rotate",
        QPointF(c.x() + 60.0 * math.cos(rad), c.y() + 60.0 * math.sin(rad)),
        modifiers=Qt.KeyboardModifier.ShiftModifier,
    )
    tb.end_geometry_edit()
    assert abs(tb.angle - 45.0) < 1e-6

    # Undo/Redo rotation
    new_snap = tb.snapshot_geometry()
    scene.undo_stack.push(ModifyGeometryCommand(scene, [(tb, old_snap, new_snap)], "Rotate Text Box"))
    assert tb.angle == 45.0
    scene.undo_stack.undo()
    assert tb.angle == 0.0
    scene.undo_stack.redo()
    assert tb.angle == 45.0

    # Roundtrip and legacy dict fallback
    restored = deserialize_item(tb.to_dict())
    assert isinstance(restored, TextBoxItem)
    assert restored.angle == 45.0

    legacy_dict = tb.to_dict()
    legacy_dict["geometry"].pop("angle", None)
    legacy_item = deserialize_item(legacy_dict)
    assert isinstance(legacy_item, TextBoxItem)
    assert legacy_item.angle == 0.0

    # Resizing a 45-degree rotated box from 'se' pins opposite 'nw' corner in scene space
    nw_before = next(h.scene_pos for h in tb.get_handles() if h.id == "nw")
    se_before = next(h.scene_pos for h in tb.get_handles() if h.id == "se")
    tb.begin_geometry_edit()
    tb.drag_handle("se", se_before + QPointF(24.0, 24.0))
    tb.end_geometry_edit()
    nw_after = next(h.scene_pos for h in tb.get_handles() if h.id == "nw")
    assert math.hypot(nw_after.x() - nw_before.x(), nw_after.y() - nw_before.y()) < 0.5

    # export_bounds expands for rotation and excludes the rotation stem
    exp_b = tb.export_bounds()
    for h in tb.get_handles():
        if h.kind == "resize":
            assert exp_b.contains(h.scene_pos)
    tb.set_angle(0.0)
    rh0 = next(h.scene_pos for h in tb.get_handles() if h.id == "rotate")
    assert not tb.export_bounds().contains(rh0)


def test_text_alignment_and_large_font_auto_fit(qt_app) -> None:
    from PySide6.QtCore import Qt

    st = MarkupStyle()
    assert st.text_align == "left"
    st.text_align = "center"
    assert MarkupStyle.from_dict(st.to_dict()).text_align == "center"
    st.text_align = "right"
    assert MarkupStyle.from_dict(st.to_dict()).text_align == "right"

    scene = MarkupScene(make_test_screenshot())
    view = MarkupView(scene)

    tb_style = BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX].clone()
    tb_style.text_align = "center"
    tb = TextBoxItem(QRectF(40.0, 40.0, 180.0, 40.0), text="Centered", style=tb_style)
    scene.addItem(tb)

    view.start_text_edit(tb)
    editor = view._editing_widget
    assert editor is not None
    assert editor.document().defaultTextOption().alignment() == Qt.AlignmentFlag.AlignHCenter
    assert editor.textCursor().blockFormat().alignment() == Qt.AlignmentFlag.AlignHCenter

    right_style = tb_style.clone()
    right_style.text_align = "right"
    tb.apply_style(right_style)
    view._apply_inline_editor_style()
    assert editor.document().defaultTextOption().alignment() == Qt.AlignmentFlag.AlignRight
    view.commit_text_edit()

    # 144 pt auto-fit on TextBox and Callout does not wrap into a tiny 2-char column
    big_style = BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX].clone()
    big_style.font_size = 144
    big_tb = TextBoxItem(QRectF(20.0, 20.0, 136.0, 26.0), text="BIG", style=big_style)
    big_tb.auto_fit_height()
    assert big_tb.rect.width() >= 250.0
    assert big_tb.rect.height() >= 140.0

    big_c_style = BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT].clone()
    big_c_style.font_size = 144
    big_c = CalloutItem(
        QRectF(40.0, 40.0, 136.0, 26.0),
        [CalloutLeader(QPointF(10.0, 50.0), QPointF(24.0, 50.0), True)],
        text="HI",
        style=big_c_style,
    )
    big_c.auto_fit_text_box()
    assert big_c.box_rect.width() >= 200.0
    assert big_c.box_rect.height() >= 140.0


def test_ctrl_drag_duplicate_and_dynamic_shift_axis_lock(qt_app) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QGraphicsSceneMouseEvent

    def _mouse(
        ev_type: QEvent.Type,
        pos: QPointF,
        mods: Qt.KeyboardModifiers = Qt.KeyboardModifier.NoModifier,
        button: Qt.MouseButton = Qt.MouseButton.LeftButton,
    ) -> QGraphicsSceneMouseEvent:
        ev = QGraphicsSceneMouseEvent(ev_type)
        ev.setScenePos(pos)
        ev.setModifiers(mods)
        ev.setButton(button)
        ev.setButtons(
            Qt.MouseButton.NoButton
            if ev_type == QEvent.Type.GraphicsSceneMouseRelease
            else Qt.MouseButton.LeftButton
        )
        return ev

    scene = MarkupScene(make_test_screenshot())
    view = MarkupView(scene)

    # 1. Right after adding a Line (while LINE tool stays active), Ctrl+Drag creates a copy
    scene.set_active_tool(ToolType.LINE)
    line = LineItem(QPointF(60.0, 100.0), QPointF(160.0, 100.0), BUILTIN_TOOL_DEFAULTS[ToolType.LINE])
    scene.undo_stack.push(AddItemCommand(scene, line, "Add Line"))
    assert scene.selected_markup_items() == [line]

    mid = QPointF(110.0, 100.0)
    ctrl = Qt.KeyboardModifier.ControlModifier
    shift = Qt.KeyboardModifier.ShiftModifier
    ctrl_shift = ctrl | shift

    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, mid, ctrl))
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, mid + QPointF(40.0, 30.0), ctrl))
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, mid + QPointF(40.0, 30.0), ctrl))

    items = scene.markup_items()
    assert len(items) == 2
    assert line.p1 == QPointF(60.0, 100.0)
    assert line.p2 == QPointF(160.0, 100.0)
    copied = [it for it in items if it is not line][0]
    assert isinstance(copied, LineItem)
    assert copied.p1 == QPointF(100.0, 130.0)
    assert copied.p2 == QPointF(200.0, 130.0)
    assert scene.selected_markup_items() == [copied]

    # Single undo removes the Ctrl+dragged copy cleanly
    scene.undo_stack.undo()
    assert scene.markup_items() == [line]

    # 2. Ctrl+Shift+Drag duplicates and locks strictly horizontal when |dx| >= |dy|
    line.setSelected(True)
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, mid, ctrl_shift))
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, mid + QPointF(80.0, 25.0), ctrl_shift))
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, mid + QPointF(80.0, 25.0), ctrl_shift))

    copied_h = [it for it in scene.markup_items() if it is not line][0]
    assert isinstance(copied_h, LineItem)
    assert copied_h.p1 == QPointF(140.0, 100.0)
    assert copied_h.p2 == QPointF(240.0, 100.0)
    scene.undo_stack.undo()
    assert scene.markup_items() == [line]

    # 3. Dynamic Shift toggling on/off mid-drag (including while mouse stays stationary)
    line.setSelected(True)
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, mid, ctrl))
    # Start diagonally without Shift -> copy moves diagonally (+70, +28)
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, mid + QPointF(70.0, 28.0), ctrl))
    live_clone = scene._drag_cloned_items[0]
    assert isinstance(live_clone, LineItem)
    assert live_clone.p1 == QPointF(130.0, 128.0)

    # Press Shift while mouse is stationary -> immediately straightens horizontally (+70, 0)
    view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Shift, ctrl_shift))
    assert live_clone.p1 == QPointF(130.0, 100.0)

    # Drag with Shift held where |dy| > |dx| -> switches cleanly to vertical lock (0, +95)
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, mid + QPointF(20.0, 95.0), ctrl_shift))
    assert live_clone.p1 == QPointF(60.0, 195.0)

    # Release Shift while mouse is stationary -> immediately unlocks to free (+20, +95)
    view.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Shift, ctrl))
    assert live_clone.p1 == QPointF(80.0, 195.0)

    # Press Shift again and release mouse -> commits straight vertically at (0, +95)
    view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Shift, ctrl_shift))
    assert live_clone.p1 == QPointF(60.0, 195.0)
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, mid + QPointF(20.0, 95.0), ctrl_shift))
    assert len(scene.markup_items()) == 2
    assert live_clone.p1 == QPointF(60.0, 195.0)
    assert live_clone.p2 == QPointF(160.0, 195.0)

    # 4. In SELECT mode, Shift+Drag on an already-selected comment (TextBox & Callout)
    #    does NOT deselect it and locks straight horizontal/vertical with repeated toggling
    scene.set_active_tool(ToolType.SELECT)
    tb = TextBoxItem(QRectF(220.0, 200.0, 120.0, 32.0), text="Note", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX])
    callout = CalloutItem(
        box_rect=QRectF(220.0, 60.0, 120.0, 32.0),
        leaders=[CalloutLeader(QPointF(180.0, 76.0), QPointF(196.0, 76.0), True)],
        text="Comment",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    scene.addItem(tb)
    scene.addItem(callout)

    scene.clearSelection()
    tb.setSelected(True)
    tb_center = tb.rect.center()
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, tb_center, shift))
    assert tb.isSelected() is True
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, tb_center + QPointF(15.0, 40.0), shift))
    assert tb.rect.topLeft() == QPointF(220.0, 240.0)
    view.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Shift, Qt.KeyboardModifier.NoModifier))
    assert tb.rect.topLeft() == QPointF(235.0, 240.0)
    view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Shift, shift))
    assert tb.rect.topLeft() == QPointF(220.0, 240.0)
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, tb_center + QPointF(15.0, 40.0), shift))
    assert tb.rect.topLeft() == QPointF(220.0, 240.0)

    scene.clearSelection()
    callout.setSelected(True)
    c_center = callout.box_rect.center()
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, c_center, shift))
    assert callout.isSelected() is True
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, c_center + QPointF(50.0, 18.0), shift))
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, c_center + QPointF(50.0, 18.0), shift))
    assert callout.box_rect.topLeft() == QPointF(270.0, 60.0)

    # 5. Stationary Ctrl+Click toggles multi-selection; Ctrl+Drag on multi-selected copies all;
    #    Ctrl+Drag on an unselected item copies only that clicked item
    scene.clearSelection()
    tb.setSelected(True)
    c_center2 = callout.box_rect.center()
    # Stationary Ctrl+Click adds callout to multi-selection
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, c_center2, ctrl))
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, c_center2, ctrl))
    assert set(scene.selected_markup_items()) == {tb, callout}

    # Ctrl+Drag on multi-selected tb copies both tb and callout
    before_count = len(scene.markup_items())
    tb_center2 = tb.rect.center()
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, tb_center2, ctrl))
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, tb_center2 + QPointF(30.0, 20.0), ctrl))
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, tb_center2 + QPointF(30.0, 20.0), ctrl))
    assert len(scene.markup_items()) == before_count + 2

    # Ctrl+Drag directly on unselected `line` copies ONLY `line` (1 new item, not previous selection)
    assert not line.isSelected()
    before_count2 = len(scene.markup_items())
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, mid, ctrl))
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, mid + QPointF(0.0, -35.0), ctrl))
    scene.mouseReleaseEvent(_mouse(QEvent.Type.GraphicsSceneMouseRelease, mid + QPointF(0.0, -35.0), ctrl))
    assert len(scene.markup_items()) == before_count2 + 1
    assert len(scene.selected_markup_items()) == 1
    assert isinstance(scene.selected_markup_items()[0], LineItem)


def test_callout_and_textbox_interactive_multi_leaders(qt_app) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QGraphicsSceneMouseEvent
    from snip_and_mark.ui.properties_bar import PropertiesBar

    def _mouse(ev_type: QEvent.Type, pos: QPointF) -> QGraphicsSceneMouseEvent:
        ev = QGraphicsSceneMouseEvent(ev_type)
        ev.setScenePos(pos)
        ev.setButton(Qt.MouseButton.LeftButton)
        ev.setButtons(
            Qt.MouseButton.NoButton
            if ev_type == QEvent.Type.GraphicsSceneMouseRelease
            else Qt.MouseButton.LeftButton
        )
        return ev

    scene = MarkupScene(make_test_screenshot())

    # 1. Callout: interactive start_add_leader -> move -> click -> undo/redo -> remove
    callout = CalloutItem(
        box_rect=QRectF(200.0, 60.0, 130.0, 32.0),
        leaders=[CalloutLeader(QPointF(120.0, 80.0), QPointF(176.0, 76.0), True)],
        text="Multi-point",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
    )
    scene.addItem(callout)
    callout.setSelected(True)
    assert callout.can_remove_leader() is False

    assert scene.start_add_leader() is True
    assert scene._pending_phase == "add_leader_tip"
    assert len(callout.leaders) == 2

    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(140.0, 190.0)))
    assert callout.leaders[1].tip == QPointF(140.0, 190.0)

    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(150.0, 210.0)))
    assert scene._pending_phase is None
    assert len(callout.leaders) == 2
    assert callout.leaders[1].tip == QPointF(150.0, 210.0)
    assert callout.can_remove_leader() is True
    assert callout.leader_index_at(QPointF(150.0, 210.0)) == 1

    # Esc cancels an in-progress 3rd leader without changing existing 2 leaders
    assert scene.start_add_leader() is True
    assert len(callout.leaders) == 3
    assert scene.handle_escape() is True
    assert scene._pending_phase is None
    assert len(callout.leaders) == 2

    # Undo/redo and remove_selected_leader on Callout
    scene.undo_stack.undo()
    assert len(callout.leaders) == 1
    scene.undo_stack.redo()
    assert len(callout.leaders) == 2
    assert scene.remove_selected_leader(1) is True
    assert len(callout.leaders) == 1
    assert callout.can_remove_leader() is False

    # 2. TextBox (including rotated 30 deg): add 2 leaders, check handles, box drag vs full drag, roundtrip, remove all to 0
    tb = TextBoxItem(
        QRectF(180.0, 120.0, 140.0, 34.0),
        text="Label",
        style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX],
        angle=30.0,
    )
    scene.addItem(tb)
    scene.clearSelection()
    tb.setSelected(True)
    assert tb.leaders == []
    assert tb.can_remove_leader() is False

    # Add 1st leader interactively
    assert scene.start_add_leader() is True
    scene.mouseMoveEvent(_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(60.0, 160.0)))
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(60.0, 160.0)))
    assert len(tb.leaders) == 1
    assert tb.leaders[0].tip == QPointF(60.0, 160.0)
    assert tb.can_remove_leader() is True

    # Add 2nd leader interactively
    assert scene.start_add_leader() is True
    scene.mousePressEvent(_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(370.0, 220.0)))
    assert len(tb.leaders) == 2
    assert tb.leaders[1].tip == QPointF(370.0, 220.0)

    handle_ids = {h.id for h in tb.get_handles()}
    assert {"rotate", "tip_0", "knee_0", "tip_1", "knee_1"}.issubset(handle_ids)

    # Dragging the box keeps both leader arrowheads pinned!
    orig_tip0 = QPointF(tb.leaders[0].tip)
    orig_tip1 = QPointF(tb.leaders[1].tip)
    assert tb.hit_test_region(tb.rect.center()) == "move_box"
    tb.translate_all(25.0, -15.0, region="move_box")
    assert tb.leaders[0].tip == orig_tip0
    assert tb.leaders[1].tip == orig_tip1

    # Full move (e.g. Ctrl+drag clone / nudge) translates box AND leaders together
    tb.translate_all(10.0, 20.0, region="move")
    assert tb.leaders[0].tip == orig_tip0 + QPointF(10.0, 20.0)
    assert tb.leaders[1].tip == orig_tip1 + QPointF(10.0, 20.0)

    # Serialization roundtrip preserves angle + all leaders
    restored = deserialize_item(tb.to_dict())
    assert isinstance(restored, TextBoxItem)
    assert restored.angle == 30.0
    assert len(restored.leaders) == 2
    assert restored.leaders[0].tip == tb.leaders[0].tip
    assert restored.leaders[1].tip == tb.leaders[1].tip

    # TextBox can remove leaders all the way back down to 0
    assert scene.remove_selected_leader() is True
    assert len(tb.leaders) == 1
    assert scene.remove_selected_leader() is True
    assert len(tb.leaders) == 0
    assert tb.can_remove_leader() is False

    # 3. PropertiesBar leader/arrow visibility states
    bar = PropertiesBar()
    bar.set_context(ToolType.TEXTBOX, tb.style, selected_mode=True, can_add_leader=True, can_remove_leader=False, has_leaders=False)
    assert bar.leader_group.isHidden() is False
    assert bar.btn_add_leader.isHidden() is False
    assert bar.btn_remove_leader.isHidden() is True
    assert bar.arrow_group.isHidden() is True

    bar.set_context(ToolType.TEXTBOX, tb.style, selected_mode=True, can_add_leader=True, can_remove_leader=True, has_leaders=True)
    assert bar.btn_remove_leader.isHidden() is False
    assert bar.arrow_group.isHidden() is False

    bar.set_context(ToolType.CALLOUT, callout.style, selected_mode=True, can_add_leader=True, can_remove_leader=False, has_leaders=False)
    assert bar.leader_group.isHidden() is False
    assert bar.btn_remove_leader.isHidden() is True
    assert bar.arrow_group.isHidden() is False
    bar.close()


