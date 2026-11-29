from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF

from snip_and_mark.canvas.geometry import (
    build_arrowhead_polygon,
    build_revision_cloud_path,
    compute_callout_anchor_and_knee,
    compute_export_rect,
    rect_perimeter_anchor,
    snap_point_to_angles,
)


def test_revision_cloud_path_outward_scallops() -> None:
    rect = QRectF(50.0, 60.0, 120.0, 80.0)
    path = build_revision_cloud_path(rect, arc_size=16.0)
    assert not path.isEmpty()
    assert path.elementCount() > 10
    bounds = path.boundingRect()
    # Outward scallops should extend beyond all 4 sides of the base rectangle
    assert bounds.left() < rect.left()
    assert bounds.top() < rect.top()
    assert bounds.right() > rect.right()
    assert bounds.bottom() > rect.bottom()


def test_callout_anchor_flips_left_and_right() -> None:
    box = QRectF(200.0, 100.0, 140.0, 40.0)

    # Tip on the left -> anchor on left edge, knee to the left of box
    anchor_l, knee_l = compute_callout_anchor_and_knee(box, QPointF(80.0, 180.0), shoulder_len=24.0)
    assert anchor_l == QPointF(200.0, 120.0)
    assert knee_l == QPointF(176.0, 120.0)

    # Tip on the right -> anchor on right edge, knee to the right of box
    anchor_r, knee_r = compute_callout_anchor_and_knee(box, QPointF(420.0, 180.0), shoulder_len=24.0)
    assert anchor_r == QPointF(340.0, 120.0)
    assert knee_r == QPointF(364.0, 120.0)


def test_rect_perimeter_anchor_all_four_sides() -> None:
    rect = QRectF(100.0, 100.0, 100.0, 60.0)  # center (150, 130)

    right = rect_perimeter_anchor(rect, QPointF(300.0, 130.0))
    assert right == QPointF(200.0, 130.0)

    left = rect_perimeter_anchor(rect, QPointF(0.0, 130.0))
    assert left == QPointF(100.0, 130.0)

    top = rect_perimeter_anchor(rect, QPointF(150.0, 0.0))
    assert top == QPointF(150.0, 100.0)

    bottom = rect_perimeter_anchor(rect, QPointF(150.0, 300.0))
    assert bottom == QPointF(150.0, 160.0)


def test_compute_export_rect_only_expands_overflowing_sides() -> None:
    base = QRectF(0.0, 0.0, 400.0, 300.0)

    # Inside bounds -> unchanged
    inside = QRectF(20.0, 20.0, 200.0, 100.0)
    assert compute_export_rect(base, inside, overflow_padding=16.0) == base

    # Overflow only on right (+150px)
    right_overflow = QRectF(250.0, 50.0, 300.0, 100.0)  # right = 550
    exp = compute_export_rect(base, right_overflow, overflow_padding=16.0)
    assert exp.left() == 0.0
    assert exp.top() == 0.0
    assert exp.bottom() == 300.0
    assert exp.right() == 566.0

    # Overflow top and left
    tl_overflow = QRectF(-40.0, -25.0, 100.0, 100.0)
    exp_tl = compute_export_rect(base, tl_overflow, overflow_padding=16.0)
    assert exp_tl.left() == -56.0
    assert exp_tl.top() == -41.0
    assert exp_tl.right() == 400.0
    assert exp_tl.bottom() == 300.0


def test_arrowhead_and_angle_snap() -> None:
    poly = build_arrowhead_polygon(QPointF(0.0, 0.0), QPointF(50.0, 0.0), size=12.0)
    assert len(poly) == 4
    assert poly[0] == QPointF(50.0, 0.0)

    snapped = snap_point_to_angles(QPointF(0.0, 0.0), QPointF(100.0, 5.0), 45.0)
    assert abs(snapped.y()) < 1e-6
    assert snapped.x() > 99.0
