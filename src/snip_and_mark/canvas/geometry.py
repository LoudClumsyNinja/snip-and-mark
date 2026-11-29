from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath, QPolygonF


def build_revision_cloud_path(rect: QRectF, arc_size: float = 16.0) -> QPainterPath:
    """Build a closed revision cloud path with outward scallops."""
    norm = rect.normalized()
    path = QPainterPath()
    if norm.width() < 4.0 or norm.height() < 4.0:
        path.addRoundedRect(norm, 2.0, 2.0)
        return path

    target_arc = max(6.0, float(arc_size))
    tl = norm.topLeft()
    tr = norm.topRight()
    br = norm.bottomRight()
    bl = norm.bottomLeft()

    edges = [
        (tl, tr),  # Top: L -> R
        (tr, br),  # Right: T -> B
        (br, bl),  # Bottom: R -> L
        (bl, tl),  # Left: B -> T
    ]

    path.moveTo(tl)
    for start, end in edges:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue
        ux = dx / length
        uy = dy / length
        # Screen coordinates (+Y down): clockwise outward normal is (uy, -ux)
        nx = uy
        ny = -ux

        count = max(1, round(length / target_arc))
        chord = length / count
        bulge = chord * 0.55

        for i in range(count):
            t0 = i / count
            t1 = (i + 1) / count
            p0 = QPointF(start.x() + dx * t0, start.y() + dy * t0)
            p1 = QPointF(start.x() + dx * t1, start.y() + dy * t1)
            seg_dx = p1.x() - p0.x()
            seg_dy = p1.y() - p0.y()
            c1 = QPointF(
                p0.x() + seg_dx * 0.15 + nx * bulge,
                p0.y() + seg_dy * 0.15 + ny * bulge,
            )
            c2 = QPointF(
                p0.x() + seg_dx * 0.85 + nx * bulge,
                p0.y() + seg_dy * 0.85 + ny * bulge,
            )
            path.cubicTo(c1, c2, p1)

    path.closeSubpath()
    return path


def build_arrowhead_polygon(
    tail: QPointF,
    tip: QPointF,
    size: float = 12.0,
    angle_deg: float = 28.0,
) -> QPolygonF:
    """Build a sharp 4-point barbed arrowhead polygon pointing to `tip`."""
    dx = tip.x() - tail.x()
    dy = tip.y() - tail.y()
    length = math.hypot(dx, dy)
    if length < 1e-6 or size <= 0.0:
        return QPolygonF()

    ux = dx / length
    uy = dy / length
    px = -uy
    py = ux

    rad = math.radians(angle_deg)
    back = size * math.cos(rad)
    half_wing = size * math.sin(rad)
    notch_dist = size * 0.78

    wing1 = QPointF(
        tip.x() - ux * back + px * half_wing,
        tip.y() - uy * back + py * half_wing,
    )
    wing2 = QPointF(
        tip.x() - ux * back - px * half_wing,
        tip.y() - uy * back - py * half_wing,
    )
    notch = QPointF(tip.x() - ux * notch_dist, tip.y() - uy * notch_dist)
    return QPolygonF([tip, wing1, notch, wing2])


def shaft_end_for_arrow(tail: QPointF, tip: QPointF, size: float) -> QPointF:
    """Return the shortened shaft endpoint meeting the arrowhead notch."""
    dx = tip.x() - tail.x()
    dy = tip.y() - tail.y()
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return QPointF(tip)
    notch_dist = max(0.0, size * 0.78)
    if length <= notch_dist:
        return QPointF(tail)
    ux = dx / length
    uy = dy / length
    return QPointF(tip.x() - ux * notch_dist, tip.y() - uy * notch_dist)


def compute_callout_anchor_and_knee(
    box_rect: QRectF,
    tip: QPointF,
    shoulder_len: float = 24.0,
) -> tuple[QPointF, QPointF]:
    """Return (box_anchor, auto_knee) attaching left or right middle depending on tip."""
    norm = box_rect.normalized()
    cy = norm.center().y()
    if tip.x() < norm.center().x():
        anchor = QPointF(norm.left(), cy)
        knee = QPointF(norm.left() - shoulder_len, cy)
    else:
        anchor = QPointF(norm.right(), cy)
        knee = QPointF(norm.right() + shoulder_len, cy)
    return anchor, knee


def compute_callout_anchor_for_manual_knee(
    box_rect: QRectF,
    knee: QPointF,
) -> QPointF:
    """Attach horizontally to left or right edge of `box_rect` near `knee.y()`."""
    norm = box_rect.normalized()
    x = norm.left() if knee.x() < norm.center().x() else norm.right()
    if norm.height() <= 16.0:
        y = norm.center().y()
    else:
        y = max(norm.top() + 8.0, min(norm.bottom() - 8.0, knee.y()))
    return QPointF(x, y)


def rect_perimeter_anchor(
    rect: QRectF,
    target: QPointF,
    outward_offset: float = 0.0,
) -> QPointF:
    """Find intersection of ray from `rect.center()` toward `target` with `rect` perimeter."""
    norm = rect.normalized()
    center = norm.center()
    dx = target.x() - center.x()
    dy = target.y() - center.y()
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return QPointF(norm.right() + outward_offset, center.y())

    half_w = max(0.5, norm.width() / 2.0)
    half_h = max(0.5, norm.height() / 2.0)

    tx = half_w / abs(dx) if abs(dx) > 1e-9 else float("inf")
    ty = half_h / abs(dy) if abs(dy) > 1e-9 else float("inf")
    t = min(tx, ty)

    anchor = QPointF(center.x() + dx * t, center.y() + dy * t)
    if outward_offset != 0.0:
        length = math.hypot(dx, dy)
        anchor = QPointF(
            anchor.x() + (dx / length) * outward_offset,
            anchor.y() + (dy / length) * outward_offset,
        )
    return anchor


def snap_point_to_angles(
    origin: QPointF,
    current: QPointF,
    step_deg: float = 45.0,
) -> QPointF:
    """Snap `current` relative to `origin` onto nearest multiple of `step_deg`."""
    dx = current.x() - origin.x()
    dy = current.y() - origin.y()
    dist = math.hypot(dx, dy)
    if dist < 1e-6 or step_deg <= 0.0:
        return QPointF(current)
    angle = math.atan2(dy, dx)
    step_rad = math.radians(step_deg)
    snapped = round(angle / step_rad) * step_rad
    return QPointF(
        origin.x() + dist * math.cos(snapped),
        origin.y() + dist * math.sin(snapped),
    )


def smooth_polyline_path(points: list[QPointF]) -> QPainterPath:
    """Build a smooth quadratic-midpoint Bézier path through `points`."""
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    if len(points) == 1:
        path.lineTo(points[0] + QPointF(0.1, 0.1))
        return path
    if len(points) == 2:
        path.lineTo(points[1])
        return path

    for i in range(1, len(points) - 1):
        curr = points[i]
        nxt = points[i + 1]
        mid = QPointF((curr.x() + nxt.x()) * 0.5, (curr.y() + nxt.y()) * 0.5)
        path.quadTo(curr, mid)
    path.lineTo(points[-1])
    return path


def compute_export_rect(
    base_rect: QRectF,
    items_rect: QRectF | None,
    overflow_padding: float = 16.0,
) -> QRectF:
    """Return `base_rect`, expanding only the sides where `items_rect` overflows it."""
    base = base_rect.normalized()
    if items_rect is None or items_rect.isNull() or items_rect.isEmpty():
        return QRectF(base)
    items = items_rect.normalized()
    if base.contains(items):
        return QRectF(base)

    left = (
        math.floor(items.left() - overflow_padding)
        if items.left() < base.left()
        else base.left()
    )
    top = (
        math.floor(items.top() - overflow_padding)
        if items.top() < base.top()
        else base.top()
    )
    right = (
        math.ceil(items.right() + overflow_padding)
        if items.right() > base.right()
        else base.right()
    )
    bottom = (
        math.ceil(items.bottom() + overflow_padding)
        if items.bottom() > base.bottom()
        else base.bottom()
    )
    return QRectF(QPointF(left, top), QPointF(right, bottom))
