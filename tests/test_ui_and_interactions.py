from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from snip_and_mark.canvas.items import CalloutItem, CloudPlusItem, PolylineItem, SequencePinItem
from snip_and_mark.canvas.scene import MarkupScene
from snip_and_mark.config.settings import SettingsManager
from snip_and_mark.config.style import MarkupStyle, ToolType
from snip_and_mark.platform.win_hotkey import parse_hotkey_string
from snip_and_mark.ui.editor_window import EditorWindow
from snip_and_mark.ui.pin_window import PinWindow
from snip_and_mark.ui.settings_dialog import SettingsDialog


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def test_parse_hotkey_string() -> None:
    assert parse_hotkey_string("Ctrl+`") == (0x0002, 0xC0)
    assert parse_hotkey_string("Ctrl+Alt+A") is not None
    assert parse_hotkey_string("Ctrl+Shift+S") is not None
    assert parse_hotkey_string("F1") is not None
    assert parse_hotkey_string("PrintScreen") is not None
    assert parse_hotkey_string("") is None
    assert parse_hotkey_string("Ctrl+InvalidKeyName") is None


def test_editor_window_defaults_and_pin_reedit(tmp_path: Path) -> None:
    _ensure_app()
    settings = SettingsManager(tmp_path / "settings.json")
    editor = EditorWindow(settings)

    img = QImage(320, 240, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    editor.load_captured_image(img)

    # Switch to Rect, toggle border off + fill & highlight on, and Set as Default
    editor.scene.set_active_tool(ToolType.RECT)
    editor.properties_bar.chk_border.setChecked(False)
    editor.properties_bar.chk_fill.setChecked(True)
    editor.properties_bar.chk_highlight.setChecked(True)
    editor.properties_bar.btn_set_default.click()

    reloaded = SettingsManager(tmp_path / "settings.json")
    rect_def = reloaded.get_tool_default(ToolType.RECT)
    assert rect_def.show_border is False
    assert rect_def.show_fill is True
    assert rect_def.highlight_fill is True

    # Add a Callout & test Pin -> Edit Markups round-trip
    callout = CalloutItem(
        box_rect=editor.scene.base_rect().adjusted(140, 40, -20, -160),
        leaders=[],
        text="Pinned note",
        style=editor.scene.get_active_style(ToolType.CALLOUT),
    )
    editor.scene.addItem(callout)
    exported_img = editor.scene.render_export_image()
    doc_state = editor.scene.serialize_document()

    pin = PinWindow(exported_img, doc_state, settings=settings)
    assert pin.width() >= 320

    editor2 = EditorWindow(settings)
    editor2.load_document(pin.document_state)
    restored_items = editor2.scene.markup_items()
    assert len(restored_items) == 1
    assert isinstance(restored_items[0], CalloutItem)
    assert restored_items[0].get_text() == "Pinned note"

    dlg = SettingsDialog(settings)
    assert dlg.edit_hotkey.text() == "Ctrl+`"
    pin.close()
    editor.close()
    editor2.close()


def test_scene_drawing_state_machines() -> None:
    _ensure_app()
    img = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    scene = MarkupScene(img)

    # 1. Sequence pins auto-increment 1, 2
    scene.set_active_tool(ToolType.SEQUENCE)
    scene._start_drawing_tool(QPointF(50, 50), Qt.KeyboardModifier.NoModifier)
    scene._start_drawing_tool(QPointF(100, 50), Qt.KeyboardModifier.NoModifier)
    pins = [it for it in scene.markup_items() if isinstance(it, SequencePinItem)]
    assert [p.label for p in pins] == ["1", "2"]
    assert scene.next_sequence_number == 3

    # 2. Callout click-move-click commit
    scene.set_active_tool(ToolType.CALLOUT)
    scene._start_drawing_tool(QPointF(80, 120), Qt.KeyboardModifier.NoModifier)
    assert scene._pending_phase == "callout_drag"
    scene._commit_callout_preview(QPointF(220, 100))
    callouts = [it for it in scene.markup_items() if isinstance(it, CalloutItem)]
    assert len(callouts) == 1
    assert callouts[0].leaders[0].tip == QPointF(80, 120)

    # 3. Cloud+ 2-step placement
    scene.set_active_tool(ToolType.CLOUD_PLUS)
    scene._start_drawing_tool(QPointF(40, 180), Qt.KeyboardModifier.NoModifier)
    assert scene._pending_phase == "cloud_plus_drag_cloud"
    assert scene._preview_item is not None
    scene._preview_item.restore_geometry({"rect": [40.0, 180.0, 90.0, 60.0]})
    # Simulate transition to phase 2
    cloud_rect = scene._preview_item.rect
    scene.removeItem(scene._preview_item)
    cp = CloudPlusItem(
        cloud_rect=cloud_rect,
        box_rect=QRectF_compat(170, 190, 140, 38),
        style=scene.get_active_style(ToolType.CLOUD_PLUS),
    )
    scene.addItem(cp)
    scene._preview_item = cp
    scene._pending_phase = "cloud_plus_place_box"
    scene._commit_cloud_plus_preview(QPointF(200, 210))
    cps = [it for it in scene.markup_items() if isinstance(it, CloudPlusItem)]
    assert len(cps) == 1

    # 4. Polyline finish
    scene.set_active_tool(ToolType.POLYLINE)
    scene._start_drawing_tool(QPointF(10, 10), Qt.KeyboardModifier.NoModifier)
    scene._poly_points = [QPointF(10, 10), QPointF(60, 20), QPointF(90, 60)]
    assert scene.finish_polyline_if_active() is True
    polys = [it for it in scene.markup_items() if isinstance(it, PolylineItem)]
    assert len(polys) == 1
    assert len(polys[0].points) == 3

    # 5. Duplicate selected
    scene.clearSelection()
    pins[0].setSelected(True)
    clones = scene.duplicate_selected(QPointF(15, 15))
    assert len(clones) == 1
    assert isinstance(clones[0], SequencePinItem)
    assert clones[0].center == QPointF(65, 65)


def QRectF_compat(x: float, y: float, w: float, h: float):
    from PySide6.QtCore import QRectF

    return QRectF(x, y, w, h)


def test_compute_inline_bar_positions_best_fit() -> None:
    from PySide6.QtCore import QRect, QSize
    from snip_and_mark.ui.inline_toolbar import compute_inline_bar_positions

    screen = QRect(0, 0, 1920, 1080)
    tools_sz = QSize(620, 40)
    props_sz = QSize(700, 42)

    # 1. Middle snip -> Tools below, Properties above
    mid_sel = QRect(400, 300, 500, 300)
    t_pos, p_pos = compute_inline_bar_positions(screen, mid_sel, tools_sz, props_sz)
    assert t_pos.y() > mid_sel.bottom()
    assert p_pos.y() + props_sz.height() < mid_sel.top()
    assert screen.contains(QRect(t_pos, tools_sz))
    assert screen.contains(QRect(p_pos, props_sz))

    # 2. Snip close to bottom edge -> Tools flips above, Properties stacks above Tools (not covering snip)
    bot_sel = QRect(400, 760, 500, 300)  # bottom = 1059
    t_pos_b, p_pos_b = compute_inline_bar_positions(screen, bot_sel, tools_sz, props_sz)
    assert t_pos_b.y() + tools_sz.height() < bot_sel.top()
    assert p_pos_b.y() + props_sz.height() <= t_pos_b.y()
    assert not QRect(p_pos_b, props_sz).intersects(bot_sel)
    assert screen.contains(QRect(t_pos_b, tools_sz))
    assert screen.contains(QRect(p_pos_b, props_sz))

    # 3. Snip close to top edge -> Tools below, Properties stacks below Tools (not covering snip)
    top_sel = QRect(400, 20, 500, 300)
    t_pos_t, p_pos_t = compute_inline_bar_positions(screen, top_sel, tools_sz, props_sz)
    assert t_pos_t.y() > top_sel.bottom()
    assert p_pos_t.y() >= t_pos_t.y() + tools_sz.height()
    assert not QRect(p_pos_t, props_sz).intersects(top_sel)
    assert screen.contains(QRect(t_pos_t, tools_sz))
    assert screen.contains(QRect(p_pos_t, props_sz))

    # 4. Full-screen snip -> both dock inside screen without overlapping
    t_pos_f, p_pos_f = compute_inline_bar_positions(screen, screen, tools_sz, props_sz)
    t_rect_f = QRect(t_pos_f, tools_sz)
    p_rect_f = QRect(p_pos_f, props_sz)
    assert screen.contains(t_rect_f)
    assert screen.contains(p_rect_f)
    assert not t_rect_f.intersects(p_rect_f)


def test_pin_window_dpr_and_centered_zoom() -> None:
    _ensure_app()
    img = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    pin = PinWindow(img, {"base_image": img, "items": []}, initial_dpr=2.0)
    assert pin.width() == 200
    assert pin.height() == 150

    pin.move(300, 200)
    orig_center = pin.frameGeometry().center()
    pin._apply_scale(1.5)
    assert pin.width() == 300
    assert pin.height() == 225
    new_center = pin.frameGeometry().center()
    assert abs(new_center.x() - orig_center.x()) <= 1
    assert abs(new_center.y() - orig_center.y()) <= 1

    pre_min_center = pin.frameGeometry().center()
    pin._apply_scale(0.05)
    assert pin._scale_factor == 0.10
    assert pin.width() == 24
    assert pin.height() == 24
    min_center = pin.frameGeometry().center()
    assert abs(min_center.x() - pre_min_center.x()) <= 1
    assert abs(min_center.y() - pre_min_center.y()) <= 1
    pin.close()

    # Larger pin scales cleanly down to exact 10% dimensions
    big_img = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
    big_img.fill(QColor("#FFFFFF"))
    big_pin = PinWindow(big_img, {"base_image": big_img, "items": []}, initial_dpr=2.0)
    big_pin._apply_scale(0.05)
    assert big_pin._scale_factor == 0.10
    assert big_pin.width() == 40
    assert big_pin.height() == 30
    big_pin.close()


def test_overlay_mode_scene_export() -> None:
    _ensure_app()
    img = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    scene = MarkupScene(img, overlay_mode=True)
    callout = CalloutItem(
        box_rect=QRectF_compat(320, 40, 120, 36),
        leaders=[],
        text="Outside",
        style=scene.get_active_style(ToolType.CALLOUT),
    )
    scene.addItem(callout)
    out = scene.render_export_image()
    assert out.width() > 440
    assert out.height() == 200


def test_overlay_crop_rect_and_snip_handle_resize() -> None:
    from PySide6.QtCore import QPoint, QRect
    from snip_and_mark.capture.snip_overlay import hit_test_snip_handle, resize_snip_rect

    _ensure_app()
    # Full screen 800x600 image, crop_rect at (100, 100, 300, 200)
    full = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
    full.fill(QColor("#FFFFFF"))
    scene = MarkupScene(full, overlay_mode=True)
    scene.set_crop_rect(QRectF_compat(100, 100, 300, 200))

    # Add a Callout inside the crop region
    callout = CalloutItem(
        box_rect=QRectF_compat(150, 140, 120, 36),
        leaders=[],
        text="Pinned in place",
        style=scene.get_active_style(ToolType.CALLOUT),
    )
    scene.addItem(callout)

    # Adjust crop_rect wider/taller -> Callout stays at exact same scene coords
    scene.set_crop_rect(QRectF_compat(80, 90, 360, 240))
    assert callout.box_rect.topLeft() == QPointF(150, 140)
    out = scene.render_export_image()
    assert out.width() == 360
    assert out.height() == 240

    # Test 8-handle hit-testing and resizing
    sel = QRect(100, 100, 200, 150)
    bounds = QRect(0, 0, 800, 600)
    assert hit_test_snip_handle(sel, sel.bottomRight()) == "se"
    assert hit_test_snip_handle(sel, QPoint(200, 100)) == "n"
    resized = resize_snip_rect(sel, "se", QPoint(400, 350), bounds)
    assert resized.right() == 400
    assert resized.bottom() == 350


def test_find_hovered_window_rect_z_order() -> None:
    from PySide6.QtCore import QPoint, QRect
    from snip_and_mark.capture.screen_capture import find_hovered_window_rect

    front = QRect(100, 100, 300, 200)
    back = QRect(0, 0, 800, 600)
    # Front window wins when overlapping
    assert find_hovered_window_rect([front, back], QPoint(150, 150)) == front
    # Back window wins outside front window
    assert find_hovered_window_rect([front, back], QPoint(20, 20)) == back
    # None when outside all rects
    assert find_hovered_window_rect([front], QPoint(500, 500)) is None


def test_detect_visual_region_at_finds_cards_and_photos() -> None:
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QPainter
    from snip_and_mark.capture.screen_capture import detect_visual_region_at

    # Synthetic webpage: light grey canvas (800x600) with a white card and a dark photo box
    img = QImage(800, 600, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#E2E8F0"))
    p = QPainter(img)
    p.fillRect(100, 120, 240, 180, QColor("#1E293B"))  # dark photo
    p.fillRect(380, 120, 260, 180, QColor("#FFFFFF"))  # white card
    p.end()

    win_bounds = QRect(0, 0, 800, 600)
    photo_r = detect_visual_region_at(img, QPoint(200, 200), win_bounds)
    assert photo_r is not None
    assert abs(photo_r.left() - 100) <= 8
    assert abs(photo_r.top() - 120) <= 8
    assert abs(photo_r.width() - 240) <= 16
    assert abs(photo_r.height() - 180) <= 16

    card_r = detect_visual_region_at(img, QPoint(500, 200), win_bounds)
    assert card_r is not None
    assert abs(card_r.left() - 380) <= 8
    assert abs(card_r.width() - 260) <= 16


def test_overlay_crop_rect_overflow_does_not_leak_desktop() -> None:
    from PySide6.QtGui import QPainter
    from snip_and_mark.canvas.items import CalloutLeader

    _ensure_app()
    # Full desktop filled with bright red (#FF0000); snip region (60,60,140,100) is blue (#0000FF)
    desktop = QImage(500, 300, QImage.Format.Format_ARGB32_Premultiplied)
    desktop.fill(QColor("#FF0000"))
    p = QPainter(desktop)
    p.fillRect(60, 60, 140, 100, QColor("#0000FF"))
    p.end()

    scene = MarkupScene(desktop, overlay_mode=True)
    scene.set_crop_rect(QRectF_compat(60, 60, 140, 100))
    callout = CalloutItem(
        box_rect=QRectF_compat(230, 80, 110, 36),
        leaders=[CalloutLeader(tip=QPointF(120, 110), knee=QPointF(206, 98), auto_knee=True)],
        text="Overflow note",
        style=scene.get_active_style(ToolType.CALLOUT),
    )
    scene.addItem(callout)

    # White margin export: crop interior stays blue, overflow margin outside crop is white (not red!)
    out_white = scene.render_export_image(overflow_bg="white")
    assert out_white.width() > 140
    assert out_white.pixelColor(10, 10) == QColor("#0000FF")
    assert out_white.pixelColor(160, 10) == QColor("#FFFFFF")

    # Transparent margin export: overflow margin outside crop has alpha == 0
    out_trans = scene.render_export_image(overflow_bg="transparent")
    assert out_trans.pixelColor(10, 10) == QColor("#0000FF")
    assert out_trans.pixelColor(160, 10).alpha() == 0


def test_overlay_mixed_dpi_monitor_mapping_and_pin_coords() -> None:
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QPixmap
    from snip_and_mark.capture.screen_capture import CapturedDesktop, MonitorGeometryInfo
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController

    _ensure_app()
    # Monitor 1 (100% DPR=1.0) + Monitor 2 (200% DPR=2.0), scaled 1/10th for fast unit test
    m1 = MonitorGeometryInfo(
        phys_rect=QRect(0, 0, 192, 108),
        local_rect=QRect(0, 0, 192, 108),
        qt_rect=QRect(0, 0, 192, 108),
        dpr=1.0,
    )
    m2 = MonitorGeometryInfo(
        phys_rect=QRect(192, 0, 384, 216),
        local_rect=QRect(192, 0, 384, 216),
        qt_rect=QRect(192, 0, 192, 108),
        dpr=2.0,
    )
    pix = QPixmap(576, 216)
    pix.fill(QColor("#112233"))
    captured = CapturedDesktop(
        virtual_rect=QRect(0, 0, 576, 216),
        dpr=1.0,
        pixmap=pix,
        screen_rects=[m1.local_rect, m2.local_rect],
        window_rects=[],
        phys_virtual_rect=QRect(0, 0, 576, 216),
        monitors=[m1, m2],
    )
    ctrl = SnipSessionController()
    ctrl._active = True
    overlay = ScreenSnipOverlay(captured, ctrl)
    ctrl._overlay = overlay

    # Monitor lookup on secondary 200% display returns m2, not m1
    assert overlay._monitor_rect_for_point(QPoint(320, 80)) == m2.local_rect

    pinned_args: list[tuple[QPoint, float]] = []
    ctrl.pinned.connect(lambda _img, _doc, pos, dpr: pinned_args.append((pos, dpr)))

    overlay._enter_annotating_mode(QRect(232, 40, 100, 60))
    overlay._do_pin()
    assert len(pinned_args) == 1
    pin_pos, pin_dpr = pinned_args[0]
    assert pin_dpr == 2.0
    assert pin_pos == QPoint(192 + (232 - 192) // 2, 40 // 2)


def test_overlay_help_menu_guard_prompts_only_with_markups(monkeypatch) -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QMessageBox
    from snip_and_mark.capture.screen_capture import CapturedDesktop
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController

    _ensure_app()
    pix = QPixmap(320, 240)
    pix.fill(QColor("#FFFFFF"))
    captured = CapturedDesktop(
        virtual_rect=QRect(0, 0, 320, 240),
        dpr=1.0,
        pixmap=pix,
        screen_rects=[QRect(0, 0, 320, 240)],
        window_rects=[],
    )

    prompts: list[str] = []
    ctrl = SnipSessionController()
    ctrl._active = True
    overlay = ScreenSnipOverlay(captured, ctrl)
    ctrl._overlay = overlay
    overlay._enter_annotating_mode(QRect(20, 20, 200, 150))

    # 1. With 0 markups, closes immediately with no confirmation prompt
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: prompts.append("called") or QMessageBox.StandardButton.No)
    overlay._on_help_action_requested("help")
    assert prompts == []
    assert ctrl.is_active() is False

    # 2. With >=1 markup, declining confirmation keeps overlay open; accepting closes it
    ctrl._active = True
    overlay2 = ScreenSnipOverlay(captured, ctrl)
    ctrl._overlay = overlay2
    overlay2._enter_annotating_mode(QRect(20, 20, 200, 150))
    assert overlay2._scene is not None
    overlay2._scene.addItem(
        CalloutItem(QRectF_compat(40, 40, 80, 30), leaders=[], text="Keep", style=overlay2._scene.get_active_style(ToolType.CALLOUT))
    )

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: prompts.append("no") or QMessageBox.StandardButton.No)
    overlay2._on_help_action_requested("help")
    assert prompts == ["no"]
    assert ctrl.is_active() is True

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: prompts.append("yes") or QMessageBox.StandardButton.Yes)
    overlay2._on_help_action_requested("help")
    assert prompts == ["no", "yes"]
    assert ctrl.is_active() is False


def test_inline_bars_draggable_and_preserve_position_in_overlay() -> None:
    from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
    from PySide6.QtGui import QMouseEvent, QPixmap
    from snip_and_mark.capture.screen_capture import CapturedDesktop, MonitorGeometryInfo
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController
    from snip_and_mark.config.style import ToolType
    from snip_and_mark.ui.inline_toolbar import InlineToolBar, compute_inline_bar_positions
    from snip_and_mark.ui.properties_bar import PropertiesBar

    _ensure_app()

    # 1. Docked PropertiesBar has no grip; floating PropertiesBar(draggable=True) and InlineToolBar do
    docked_props = PropertiesBar()
    assert docked_props._drag_grip is None
    docked_props.close()

    floating_props = PropertiesBar(draggable=True)
    assert floating_props._drag_grip is not None
    assert floating_props._drag_grip.focusPolicy() == Qt.FocusPolicy.NoFocus
    floating_props.close()

    inline_tools = InlineToolBar()
    assert inline_tools._drag_grip is not None
    assert inline_tools._drag_grip.focusPolicy() == Qt.FocusPolicy.NoFocus
    inline_tools.close()

    # 2. Drag both bars via their grip handles inside an active overlay
    pix = QPixmap(1920, 1080)
    pix.fill(QColor("#FFFFFF"))
    captured = CapturedDesktop(
        virtual_rect=QRect(0, 0, 1920, 1080),
        dpr=1.0,
        pixmap=pix,
        screen_rects=[QRect(0, 0, 1920, 1080)],
        window_rects=[],
    )
    ctrl = SnipSessionController()
    ctrl._active = True
    overlay = ScreenSnipOverlay(captured, ctrl)
    ctrl._overlay = overlay
    try:
        overlay._enter_annotating_mode(QRect(150, 250, 750, 300))
        tools = overlay._tools_bar
        props = overlay._props_bar
        assert tools is not None and props is not None
        assert props._drag_grip is not None

        def _drag_grip(grip, delta: QPoint) -> None:
            local_start = QPointF(grip.width() / 2.0, grip.height() / 2.0)
            g_start = QPointF(grip.mapToGlobal(local_start.toPoint()))
            g_end = g_start + QPointF(delta)
            grip.mousePressEvent(
                QMouseEvent(
                    QEvent.Type.MouseButtonPress,
                    local_start,
                    g_start,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )
            grip.mouseMoveEvent(
                QMouseEvent(
                    QEvent.Type.MouseMove,
                    local_start + QPointF(delta),
                    g_end,
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )
            grip.mouseReleaseEvent(
                QMouseEvent(
                    QEvent.Type.MouseButtonRelease,
                    local_start + QPointF(delta),
                    g_end,
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
            )

        orig_props_pos = props.pos()
        _drag_grip(props._drag_grip, QPoint(80, 120))
        assert overlay._props_bar_user_moved is True
        assert props.pos() == orig_props_pos + QPoint(80, 120)

        orig_tools_pos = tools.pos()
        _drag_grip(tools._drag_grip, QPoint(-60, -90))
        assert overlay._tools_bar_user_moved is True
        assert tools.pos() == orig_tools_pos + QPoint(-60, -90)

        moved_props_pos = props.pos()
        moved_tools_pos = tools.pos()

        # 3. Switching tools widens PropertiesBar but preserves user-moved coordinates
        assert overlay._scene is not None
        overlay._scene.set_active_tool(ToolType.CALLOUT)
        assert overlay._props_bar_user_moved is True
        assert overlay._tools_bar_user_moved is True
        assert props.pos() == moved_props_pos
        assert tools.pos() == moved_tools_pos
        assert overlay.rect().contains(props.geometry())
        assert overlay.rect().contains(tools.geometry())

        # 4. Double-clicking PropertiesBar grip resets only PropertiesBar back to auto position
        local_pt = QPointF(props._drag_grip.width() / 2.0, props._drag_grip.height() / 2.0)
        g_pt = QPointF(props._drag_grip.mapToGlobal(local_pt.toPoint()))
        props._drag_grip.mouseDoubleClickEvent(
            QMouseEvent(
                QEvent.Type.MouseButtonDblClick,
                local_pt,
                g_pt,
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
        )
        assert overlay._props_bar_user_moved is False
        assert overlay._tools_bar_user_moved is True
        assert tools.pos() == moved_tools_pos
        _, expected_auto_props = compute_inline_bar_positions(
            overlay.rect(),
            overlay._locked_sel,
            tools.size(),
            props.size(),
        )
        assert props.pos() == expected_auto_props
    finally:
        overlay.close()

    # 5. Multi-monitor asymmetric clamping: smooth seam crossing, no dead-void drops
    m1 = MonitorGeometryInfo(
        phys_rect=QRect(0, 0, 800, 600),
        local_rect=QRect(0, 0, 800, 600),
        qt_rect=QRect(0, 0, 800, 600),
        dpr=1.0,
    )
    m2 = MonitorGeometryInfo(
        phys_rect=QRect(800, 0, 800, 400),
        local_rect=QRect(800, 0, 800, 400),
        qt_rect=QRect(800, 0, 800, 400),
        dpr=1.0,
    )
    dual_pix = QPixmap(1600, 600)
    dual_pix.fill(QColor("#112233"))
    dual_cap = CapturedDesktop(
        virtual_rect=QRect(0, 0, 1600, 600),
        dpr=1.0,
        pixmap=dual_pix,
        screen_rects=[m1.local_rect, m2.local_rect],
        window_rects=[],
        phys_virtual_rect=QRect(0, 0, 1600, 600),
        monitors=[m1, m2],
    )
    ctrl2 = SnipSessionController()
    ctrl2._active = True
    dual_overlay = ScreenSnipOverlay(dual_cap, ctrl2)
    ctrl2._overlay = dual_overlay
    try:
        bar_sz = QSize(300, 40)
        # Seam crossing between m1 and m2 stays allowed
        seam_pos = dual_overlay._clamp_bar_drag_pos(QPoint(700, 100), bar_sz, QPoint(780, 120))
        assert seam_pos == QPoint(700, 100)

        # Dragging into dead void below m2 (y=520) clamps back into m2 rather than landing in dead space
        void_pos = dual_overlay._clamp_bar_drag_pos(QPoint(900, 520), bar_sz, QPoint(950, 540))
        assert void_pos.y() + bar_sz.height() <= m2.local_rect.bottom() - 3
        assert m2.local_rect.contains(QRect(void_pos, bar_sz).center())
    finally:
        dual_overlay.close()


def test_overlay_progressive_escape_copies_to_clipboard_on_final_esc() -> None:
    from PySide6.QtCore import QEvent, QRect, QRectF, Qt
    from PySide6.QtGui import QKeyEvent, QPixmap
    from snip_and_mark.canvas.items import TextBoxItem
    from snip_and_mark.capture.screen_capture import CapturedDesktop
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController
    from snip_and_mark.config.style import BUILTIN_TOOL_DEFAULTS, ToolType

    app = _ensure_app()
    pix = QPixmap(480, 320)
    pix.fill(QColor("#FFFFFF"))
    captured = CapturedDesktop(
        virtual_rect=QRect(0, 0, 480, 320),
        dpr=1.0,
        pixmap=pix,
        screen_rects=[QRect(0, 0, 480, 320)],
        window_rects=[],
    )

    # 1. Selecting phase Esc still cancels without copying
    ctrl_sel = SnipSessionController()
    ctrl_sel._active = True
    copied_sel: list[QImage] = []
    cancelled_sel: list[bool] = []
    ctrl_sel.copied.connect(copied_sel.append)
    ctrl_sel.cancelled.connect(lambda: cancelled_sel.append(True))
    ov_sel = ScreenSnipOverlay(captured, ctrl_sel)
    ctrl_sel._overlay = ov_sel
    app.sendEvent(ov_sel, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert cancelled_sel == [True]
    assert copied_sel == []
    assert ctrl_sel.is_active() is False

    # 2. Annotating phase: 4-step progressive Esc from inline text editing -> final Esc copies & exits
    ctrl = SnipSessionController()
    ctrl._active = True
    copied: list[QImage] = []
    cancelled: list[bool] = []
    ctrl.copied.connect(copied.append)
    ctrl.cancelled.connect(lambda: cancelled.append(True))
    overlay = ScreenSnipOverlay(captured, ctrl)
    ctrl._overlay = overlay
    try:
        overlay._enter_annotating_mode(QRect(40, 40, 320, 200))
        scene = overlay._scene
        view = overlay._view
        assert scene is not None and view is not None

        scene.set_active_tool(ToolType.TEXTBOX)
        tb = TextBoxItem(QRectF(80.0, 80.0, 140.0, 32.0), text="", style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX])
        scene.addItem(tb)
        tb.setSelected(True)
        view.start_text_edit(tb)
        assert view.is_editing_text() is True
        editor = view._editing_widget
        assert editor is not None
        editor.setPlainText("Copied on Esc")

        # 1st Esc: exit text editor, keep markup selected, keep TEXTBOX tool
        app.sendEvent(editor, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert view.is_editing_text() is False
        assert tb.get_text() == "Copied on Esc"
        assert scene.selected_markup_items() == [tb]
        assert scene.active_tool == ToolType.TEXTBOX
        assert ctrl.is_active() is True
        assert copied == []

        # 2nd Esc: deselect markup and switch straight to SELECT arrow tool (no repeat-last-tool step)
        app.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert scene.selected_markup_items() == []
        assert scene.active_tool == ToolType.SELECT
        assert ctrl.is_active() is True
        assert copied == []

        # 3rd Esc: copy snip to clipboard and exit overlay
        app.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        assert ctrl.is_active() is False
        assert cancelled == []
        assert len(copied) == 1
        assert not copied[0].isNull()
        assert copied[0].width() == 320
        assert copied[0].height() == 200
    finally:
        if ctrl.is_active():
            overlay.close()

    # 3. Clicking the red X button still cancels/discards without copying
    ctrl_btn = SnipSessionController()
    ctrl_btn._active = True
    copied_btn: list[QImage] = []
    cancelled_btn: list[bool] = []
    ctrl_btn.copied.connect(copied_btn.append)
    ctrl_btn.cancelled.connect(lambda: cancelled_btn.append(True))
    ov_btn = ScreenSnipOverlay(captured, ctrl_btn)
    ctrl_btn._overlay = ov_btn
    try:
        ov_btn._enter_annotating_mode(QRect(40, 40, 240, 160))
        assert ov_btn._tools_bar is not None
        ov_btn._tools_bar.btn_cancel.click()
        assert ctrl_btn.is_active() is False
        assert cancelled_btn == [True]
        assert copied_btn == []
    finally:
        if ctrl_btn.is_active():
            ov_btn.close()


def test_identical_multi_monitor_matching_and_pin_placement() -> None:
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QPixmap
    from snip_and_mark.capture.screen_capture import (
        CapturedDesktop,
        CapturedScreen,
        MonitorGeometryInfo,
        _match_win32_monitor_to_screen,
    )
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController

    _ensure_app()

    class _FakeScreen:
        def __init__(self, name: str, dpr: float) -> None:
            self._name = name
            self._dpr = dpr

        def name(self) -> str:
            return self._name

        def devicePixelRatio(self) -> float:
            return self._dpr

    dummy_pix = QPixmap(100, 100)
    screens = [
        CapturedScreen(_FakeScreen("DELL U2724D (2)", 1.25), QRect(0, 0, 2048, 1152), 1.25, dummy_pix),
        CapturedScreen(_FakeScreen(r"\\.\DISPLAY1", 1.25), QRect(380, 1440, 1536, 960), 1.25, dummy_pix),
        CapturedScreen(_FakeScreen("DELL U2724D (1)", 1.25), QRect(-2560, 0, 2048, 1152), 1.25, dummy_pix),
        CapturedScreen(_FakeScreen("DELL U2724D (2)", 1.25), QRect(2560, 0, 2048, 1152), 1.25, dummy_pix),
    ]
    win32_cases = [
        (QRect(-2560, 0, 2560, 1440), r"\\.\DISPLAY3", 2),
        (QRect(0, 0, 2560, 1440), r"\\.\DISPLAY2", 0),
        (QRect(2560, 0, 2560, 1440), r"\\.\DISPLAY4", 3),
        (QRect(380, 1440, 1920, 1200), r"\\.\DISPLAY5", 1),
    ]

    used: set[int] = set()
    monitors: list[MonitorGeometryInfo] = []
    phys_vrect = QRect(-2560, 0, 7680, 2640)
    logical_vrect = QRect(-2048, 0, 6144, 2112)
    sx = logical_vrect.width() / float(phys_vrect.width())
    sy = logical_vrect.height() / float(phys_vrect.height())

    for phys_r, dev_name, expected_idx in win32_cases:
        matched = _match_win32_monitor_to_screen(phys_r, dev_name, screens, used)
        assert matched is not None
        idx, sc = matched
        assert idx == expected_idx
        used.add(idx)
        local_r = QRect(
            round((phys_r.left() - phys_vrect.left()) * sx),
            round((phys_r.top() - phys_vrect.top()) * sy),
            round(phys_r.width() * sx),
            round(phys_r.height() * sy),
        )
        monitors.append(MonitorGeometryInfo(phys_r, local_r, sc.geometry, 1.25))

    assert used == {0, 1, 2, 3}

    # Verify pinning on each monitor places PinWindow on that exact monitor
    full_pix = QPixmap(phys_vrect.width(), phys_vrect.height())
    full_pix.fill(QColor("#112233"))
    captured = CapturedDesktop(
        virtual_rect=logical_vrect,
        dpr=1.25,
        pixmap=full_pix,
        screen_rects=[m.local_rect for m in monitors],
        window_rects=[],
        phys_virtual_rect=phys_vrect,
        monitors=monitors,
    )

    for mon_idx, mon in enumerate(monitors):
        ctrl = SnipSessionController()
        ctrl._active = True
        pinned_args: list[tuple[QImage, QPoint, float]] = []
        ctrl.pinned.connect(lambda img, _doc, pos, dpr: pinned_args.append((img, pos, dpr)))
        overlay = ScreenSnipOverlay(captured, ctrl)
        ctrl._overlay = overlay

        # Snip 200x150 offset inside this monitor
        snip_local = QRect(mon.local_rect.left() + 160, mon.local_rect.top() + 120, 200, 150)
        overlay._enter_annotating_mode(snip_local)
        overlay._do_pin()

        assert len(pinned_args) == 1
        img, pin_pos, pin_dpr = pinned_args[0]
        assert pin_dpr == 1.25
        assert mon.qt_rect.contains(pin_pos), f"Monitor {mon_idx} pin {pin_pos} fell outside {mon.qt_rect}"

        # PinWindow at that monitor's coordinates preserves center when scroll-zooming
        pin = PinWindow(img, {"base_image": img, "items": []}, initial_dpr=pin_dpr)
        pin.move(pin_pos)
        orig_center = pin.frameGeometry().center()
        pin._apply_scale(1.25)
        new_center = pin.frameGeometry().center()
        assert abs(new_center.x() - orig_center.x()) <= 1
        assert abs(new_center.y() - orig_center.y()) <= 1
        pin.close()







def test_overlay_prepare_close_blocks_teardown_signal_crash() -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPixmap
    from snip_and_mark.capture.screen_capture import CapturedDesktop
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController

    _ensure_app()
    pix = QPixmap(400, 300)
    pix.fill(QColor("#FFFFFF"))
    captured = CapturedDesktop(
        virtual_rect=QRect(0, 0, 400, 300),
        dpr=1.0,
        pixmap=pix,
        screen_rects=[QRect(0, 0, 400, 300)],
        window_rects=[],
    )
    ctrl = SnipSessionController()
    ctrl._active = True
    overlay = ScreenSnipOverlay(captured, ctrl)
    ctrl._overlay = overlay
    overlay._enter_annotating_mode(QRect(20, 20, 200, 140))
    assert overlay._scene is not None
    scene = overlay._scene

    ctrl._close_overlay()
    assert ctrl.is_active() is False
    assert overlay._closing is True
    # Late signals / refreshes after teardown must be harmless no-ops
    overlay._refresh_props()
    overlay._position_bars()
    overlay._on_editing_text_changed(False)
    assert overlay._scene is None
    _ = scene


def test_email_attachment_png_jpg_alpha_and_unsent_eml(tmp_path: Path) -> None:
    from snip_and_mark.platform.win_email import (
        build_unsent_eml_file,
        save_snip_email_attachment,
    )

    _ensure_app()
    img = QImage(64, 48, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    img.setPixelColor(10, 10, QColor("#2563EB"))

    png_path = save_snip_email_attachment(img, fmt="png", temp_dir=tmp_path)
    assert png_path.exists()
    assert png_path.suffix == ".png"
    loaded_png = QImage(str(png_path))
    assert not loaded_png.isNull()
    assert loaded_png.pixelColor(0, 0).alpha() == 0
    assert loaded_png.pixelColor(10, 10).blue() > 200

    jpg_path = save_snip_email_attachment(img, fmt="jpg", temp_dir=tmp_path)
    assert jpg_path.exists()
    assert jpg_path.suffix == ".jpg"
    loaded_jpg = QImage(str(jpg_path))
    assert not loaded_jpg.isNull()
    # Transparent pixel must composite cleanly to white, never black
    corner = loaded_jpg.pixelColor(0, 0)
    assert corner.red() >= 250 and corner.green() >= 250 and corner.blue() >= 250

    eml_path = build_unsent_eml_file(jpg_path)
    assert eml_path.exists()
    eml_bytes = eml_path.read_bytes()
    assert eml_bytes.startswith(b"X-Unsent: 1\r\n")
    assert jpg_path.name.encode("utf-8") in eml_bytes


def test_email_button_and_format_override_across_ui(tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QGuiApplication, QPixmap
    from snip_and_mark.capture.screen_capture import CapturedDesktop
    from snip_and_mark.capture.snip_overlay import ScreenSnipOverlay, SnipSessionController
    from snip_and_mark.platform import win_email
    from snip_and_mark.ui.inline_toolbar import InlineToolBar

    _ensure_app()
    launched: list[Path] = []

    def _fake_launch(path: Path) -> tuple[bool, str]:
        launched.append(path)
        return True, "outlook_cli"

    monkeypatch.setattr(win_email, "_launch_email_draft_with_attachment", _fake_launch)
    monkeypatch.setattr(win_email, "get_email_temp_dir", lambda: tmp_path / "email_tmp")

    settings = SettingsManager(tmp_path / "settings.json")
    assert settings.email_format == "png"

    # 1. SettingsDialog exposes Email Attachment Format combo
    dlg = SettingsDialog(settings)
    assert dlg.combo_email_format.currentData() == "png"
    dlg.combo_email_format.setCurrentIndex(dlg.combo_email_format.findData("jpg"))
    dlg._on_accept()
    assert dlg.accepted_email_format == "jpg"
    dlg.close()

    # 2. InlineToolBar Email button emits signal and updates tooltip
    bar = InlineToolBar()
    emitted_fmts: list[str] = []
    bar.email_requested.connect(emitted_fmts.append)
    bar.set_email_format("jpg")
    assert "JPG" in bar.btn_email.toolTip()
    bar.btn_email.click()
    assert emitted_fmts == [""]
    bar.close()

    # 3. Overlay closes before emitting email_requested
    pix = QPixmap(320, 240)
    pix.fill(QColor("#F8FAFC"))
    captured = CapturedDesktop(
        virtual_rect=QRect(0, 0, 320, 240),
        dpr=1.0,
        pixmap=pix,
        screen_rects=[QRect(0, 0, 320, 240)],
        window_rects=[],
    )
    ctrl = SnipSessionController(settings=settings)
    ctrl._active = True
    overlay = ScreenSnipOverlay(captured, ctrl, settings=settings)
    ctrl._overlay = overlay
    overlay._enter_annotating_mode(QRect(20, 20, 180, 120))
    overlay_events: list[tuple[bool, str]] = []
    ctrl.email_requested.connect(lambda _img, fmt: overlay_events.append((ctrl.is_active(), fmt)))
    overlay._do_email("jpg")
    assert overlay_events == [(False, "jpg")]

    # 4. EditorWindow.email_snip copies to clipboard, saves JPG, persists format, and launches draft
    editor = EditorWindow(settings)
    img = QImage(160, 100, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#E2E8F0"))
    editor.load_captured_image(img)
    editor.email_snip("jpg")
    assert settings.email_format == "jpg"
    assert len(launched) == 1
    assert launched[0].suffix == ".jpg"
    assert not QGuiApplication.clipboard().image().isNull()

    # 5. PinWindow.email_image uses persisted format and launches draft
    pin = PinWindow(img, {"base_image": img, "items": []}, settings=settings)
    pin.email_image()
    assert len(launched) == 2
    assert launched[1].suffix == ".jpg"

    pin.close()
    editor.close()


def test_snip_history_20_cap_and_reedit_roundtrip(tmp_path: Path) -> None:
    from PySide6.QtCore import QRectF
    from snip_and_mark.config.history import SnipHistoryManager

    _ensure_app()
    hist_dir = tmp_path / "history"
    hist = SnipHistoryManager(history_dir=hist_dir, max_entries=20)
    settings = SettingsManager(tmp_path / "settings.json")

    first_ids: list[str] = []
    for i in range(22):
        img = QImage(140, 90, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#F8FAFC"))
        scene = MarkupScene(img)
        c = CalloutItem(
            box_rect=QRectF(20.0, 20.0, 90.0, 32.0),
            leaders=[],
            text=f"Snip #{i}",
            style=scene.get_active_style(ToolType.CALLOUT),
        )
        scene.addItem(c)
        eid = hist.record_snip(
            scene.serialize_document(),
            preview_image=scene.render_export_image(),
            source_action="copy",
        )
        first_ids.append(eid)

    assert len(hist.entries) == 20
    # Oldest 2 snips must be pruned from index and disk
    assert not (hist_dir / f"{first_ids[0]}_base.png").exists()
    assert not (hist_dir / f"{first_ids[1]}_base.png").exists()
    assert hist.entries[0].entry_id == first_ids[-1]

    # Reload manager from disk to verify persistence
    reloaded_hist = SnipHistoryManager(history_dir=hist_dir, max_entries=20)
    assert len(reloaded_hist.entries) == 20
    assert reloaded_hist.entries[0].entry_id == first_ids[-1]

    # Reopen latest copied snip in EditorWindow, edit vector text, re-copy -> updates in place
    editor = EditorWindow(settings, history=reloaded_hist)
    assert editor.load_latest_from_history() is True
    assert editor.recent_list.count() == 20
    items = editor.scene.markup_items()
    assert len(items) == 1 and isinstance(items[0], CalloutItem)
    assert items[0].get_text() == "Snip #21"

    items[0].set_text("Updated dimension")
    editor.copy_to_clipboard()
    assert len(reloaded_hist.entries) == 20

    updated_doc = reloaded_hist.load_document(first_ids[-1])
    assert updated_doc is not None
    assert updated_doc["items"][0]["text"] == "Updated dimension"

    reloaded_hist.clear()
    assert len(reloaded_hist.entries) == 0
    assert list(hist_dir.glob("*_base.png")) == []
    editor.close()


def test_f2_toggles_inline_text_editing_like_excel() -> None:
    from PySide6.QtCore import QEvent, QRectF, Qt
    from PySide6.QtGui import QKeyEvent
    from snip_and_mark.canvas.items import TextBoxItem
    from snip_and_mark.canvas.view import MarkupView
    from snip_and_mark.config.style import BUILTIN_TOOL_DEFAULTS, ToolType

    app = _ensure_app()
    img = QImage(420, 260, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#FFFFFF"))
    scene = MarkupScene(img)
    view = MarkupView(scene)
    view.resize(420, 260)
    try:
        scene.set_active_tool(ToolType.SELECT)
        tb = TextBoxItem(
            QRectF(40.0, 40.0, 180.0, 34.0),
            text="Initial",
            style=BUILTIN_TOOL_DEFAULTS[ToolType.TEXTBOX],
        )
        scene.addItem(tb)
        tb.setSelected(True)
        assert view.is_editing_text() is False

        # 1. F2 on selected TextBox enters inline edit with cursor at end of existing text
        app.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier))
        assert view.is_editing_text() is True
        ed = view._editing_widget
        assert ed is not None
        assert ed.textCursor().position() == len("Initial")

        ed.insertPlainText(" Note")
        assert ed.toPlainText() == "Initial Note"

        # 2. F2 while cursor is inside text box commits & exits while keeping markup selected
        app.sendEvent(ed, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier))
        assert view.is_editing_text() is False
        assert tb.get_text() == "Initial Note"
        assert scene.selected_markup_items() == [tb]
        assert scene.active_tool == ToolType.SELECT

        # 3. F2 again re-enters cleanly (also test CalloutItem)
        app.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier))
        assert view.is_editing_text() is True
        view.commit_text_edit()

        callout = CalloutItem(
            box_rect=QRectF(180.0, 120.0, 140.0, 34.0),
            leaders=[],
            text="RFI-12",
            style=BUILTIN_TOOL_DEFAULTS[ToolType.CALLOUT],
        )
        scene.addItem(callout)
        scene.clearSelection()
        callout.setSelected(True)
        scene.set_active_tool(ToolType.CALLOUT)

        app.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier))
        assert view.is_editing_text() is True
        ed2 = view._editing_widget
        assert ed2 is not None
        ed2.insertPlainText(" Rev A")
        app.sendEvent(ed2, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier))
        assert view.is_editing_text() is False
        assert callout.get_text() == "RFI-12 Rev A"
        assert scene.selected_markup_items() == [callout]
        assert scene.active_tool == ToolType.CALLOUT
    finally:
        view.close()


def test_nested_snip_captures_active_snip_bars_and_resume_or_finish(monkeypatch) -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPixmap
    from snip_and_mark.capture import snip_overlay as ov_mod
    from snip_and_mark.capture.screen_capture import CapturedDesktop
    from snip_and_mark.capture.snip_overlay import MAX_SNIP_STACK_DEPTH, SnipSessionController

    _ensure_app()

    def _make_desktop(color: str) -> CapturedDesktop:
        pix = QPixmap(800, 600)
        pix.fill(QColor(color))
        return CapturedDesktop(
            virtual_rect=QRect(0, 0, 800, 600),
            dpr=1.0,
            pixmap=pix,
            screen_rects=[QRect(0, 0, 800, 600)],
            window_rects=[QRect(10, 10, 200, 150)],
            window_hwnds=[12345],
        )

    ctrl = SnipSessionController()
    copied: list[QImage] = []
    cancelled: list[bool] = []
    ctrl.copied.connect(copied.append)
    ctrl.cancelled.connect(lambda: cancelled.append(True))

    visible_during_capture: list[bool] = []
    call_count = {"n": 0}

    def _fake_capture() -> CapturedDesktop:
        call_count["n"] += 1
        if ctrl._overlay is not None:
            visible_during_capture.append(ctrl._overlay.isVisible())
        return _make_desktop("#112233" if call_count["n"] == 1 else "#223344")

    monkeypatch.setattr(ov_mod, "capture_virtual_desktop", _fake_capture)

    try:
        # 1. Start Snip #1 and enter annotating mode so Toolbar & Properties Bar are visible
        ctrl.start()
        assert ctrl.is_active() is True
        ov1 = ctrl._overlay
        assert ov1 is not None
        ov1._enter_annotating_mode(QRect(80, 90, 420, 260))
        assert ov1._props_bar is not None and ov1._props_bar.isVisible() is True
        assert ov1._tools_bar is not None and ov1._tools_bar.isVisible() is True

        # 2. Start Snip #2 while Snip #1 is active ("snip a snip in action")
        assert ctrl.can_start_snip() is True
        ctrl.start()
        assert visible_during_capture == [True]
        assert ov1.isVisible() is False
        assert len(ctrl._paused_overlays) == 1
        ov2 = ctrl._overlay
        assert ov2 is not None and ov2 is not ov1
        # Snip #2 auto-highlight targets must be Snip #1's Properties Bar, Toolbar, and locked snip (no stale desktop HWNDs)
        assert len(ov2.captured.window_rects) == 3
        assert ov2.captured.window_hwnds == [0, 0, 0]

        # 3. Cancelling Snip #2 resumes Snip #1 cleanly without emitting cancelled
        ctrl.cancel()
        assert cancelled == []
        assert ctrl.is_active() is True
        assert ctrl._overlay is ov1
        assert len(ctrl._paused_overlays) == 0
        assert ov1.isVisible() is True

        # 4. Nested depth caps at MAX_SNIP_STACK_DEPTH (3) and finishing copies & closes all layers
        ctrl.start()  # depth 2
        assert ctrl.can_start_snip() is True
        ctrl.start()  # depth 3
        assert len(ctrl._paused_overlays) == MAX_SNIP_STACK_DEPTH - 1
        assert ctrl.can_start_snip() is False

        ov3 = ctrl._overlay
        assert ov3 is not None
        ov3._enter_annotating_mode(QRect(40, 40, 240, 140))
        ov3._do_copy()
        assert len(copied) == 1
        assert copied[0].width() == 240
        assert copied[0].height() == 140
        assert ctrl.is_active() is False
        assert ctrl._overlay is None
        assert ctrl._paused_overlays == []
        assert cancelled == []
    finally:
        if ctrl.is_active():
            ctrl._close_overlay()
