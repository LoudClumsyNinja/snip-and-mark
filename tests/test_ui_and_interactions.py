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
    assert dlg.edit_hotkey.text() == "Ctrl+Alt+A"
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

    # 2. Snip close to bottom edge -> Tools flips above, Properties stays in-bounds
    bot_sel = QRect(400, 760, 500, 300)  # bottom = 1059
    t_pos_b, p_pos_b = compute_inline_bar_positions(screen, bot_sel, tools_sz, props_sz)
    assert t_pos_b.y() + tools_sz.height() < bot_sel.top()
    assert screen.contains(QRect(t_pos_b, tools_sz))
    assert screen.contains(QRect(p_pos_b, props_sz))

    # 3. Full-screen snip -> both dock inside screen without overlapping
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
    pin.close()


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




