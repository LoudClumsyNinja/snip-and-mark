from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtGui import QUndoCommand

from snip_and_mark.config.style import MarkupStyle

if TYPE_CHECKING:
    from snip_and_mark.canvas.items.base import BaseMarkupItem
    from snip_and_mark.canvas.scene import MarkupScene


class AddItemCommand(QUndoCommand):
    def __init__(self, scene: MarkupScene, item: BaseMarkupItem, text: str = "Add Markup") -> None:
        super().__init__(text)
        self.scene = scene
        self.item = item

    def redo(self) -> None:
        if self.item.scene() is not self.scene:
            self.scene.addItem(self.item)
        self.scene.clearSelection()
        self.item.setSelected(True)
        self.scene.on_scene_mutated()

    def undo(self) -> None:
        if self.item.scene() is self.scene:
            self.scene.removeItem(self.item)
        self.scene.on_scene_mutated()


class RemoveItemsCommand(QUndoCommand):
    def __init__(
        self,
        scene: MarkupScene,
        items: list[BaseMarkupItem],
        text: str = "Delete Markup",
    ) -> None:
        super().__init__(text)
        self.scene = scene
        self.items = list(items)

    def redo(self) -> None:
        for item in self.items:
            if item.scene() is self.scene:
                self.scene.removeItem(item)
        self.scene.on_scene_mutated()

    def undo(self) -> None:
        self.scene.clearSelection()
        for item in self.items:
            if item.scene() is not self.scene:
                self.scene.addItem(item)
            item.setSelected(True)
        self.scene.on_scene_mutated()


class ModifyGeometryCommand(QUndoCommand):
    def __init__(
        self,
        scene: MarkupScene,
        snapshots: list[tuple[BaseMarkupItem, dict[str, Any], dict[str, Any]]],
        text: str = "Modify Markup",
    ) -> None:
        super().__init__(text)
        self.scene = scene
        self.snapshots = snapshots

    def redo(self) -> None:
        for item, _old, new_state in self.snapshots:
            item.restore_geometry(new_state)
        self.scene.on_scene_mutated()

    def undo(self) -> None:
        for item, old_state, _new in self.snapshots:
            item.restore_geometry(old_state)
        self.scene.on_scene_mutated()


class ModifyStyleCommand(QUndoCommand):
    def __init__(
        self,
        scene: MarkupScene,
        changes: list[tuple[BaseMarkupItem, MarkupStyle, MarkupStyle]],
        text: str = "Change Style",
    ) -> None:
        super().__init__(text)
        self.scene = scene
        self.changes = [
            (item, old_s.clone(), new_s.clone(), item.snapshot_geometry())
            for item, old_s, new_s in changes
        ]
        self._new_geoms: list[dict[str, Any]] | None = None

    def redo(self) -> None:
        new_geoms: list[dict[str, Any]] = []
        for item, _old_s, new_s, _old_g in self.changes:
            item.apply_style(new_s)
            new_geoms.append(item.snapshot_geometry())
        if self._new_geoms is None:
            self._new_geoms = new_geoms
        else:
            for (item, _old_s, _new_s, _old_g), ng in zip(self.changes, self._new_geoms):
                item.restore_geometry(ng)
        self.scene.on_scene_mutated()

    def undo(self) -> None:
        for item, old_s, _new_s, old_g in self.changes:
            item.apply_style(old_s)
            item.restore_geometry(old_g)
        self.scene.on_scene_mutated()


class ModifyTextCommand(QUndoCommand):
    def __init__(
        self,
        scene: MarkupScene,
        item: BaseMarkupItem,
        old_text: str,
        new_text: str,
        old_geom: dict[str, Any],
        new_geom: dict[str, Any],
        text: str = "Edit Text",
    ) -> None:
        super().__init__(text)
        self.scene = scene
        self.item = item
        self.old_text = old_text
        self.new_text = new_text
        self.old_geom = old_geom
        self.new_geom = new_geom

    def redo(self) -> None:
        self.item.set_text(self.new_text)
        self.item.restore_geometry(self.new_geom)
        self.scene.on_scene_mutated()

    def undo(self) -> None:
        self.item.set_text(self.old_text)
        self.item.restore_geometry(self.old_geom)
        self.scene.on_scene_mutated()


class ReorderZCommand(QUndoCommand):
    def __init__(
        self,
        scene: MarkupScene,
        item: BaseMarkupItem,
        old_z: float,
        new_z: float,
        text: str = "Reorder Markup",
    ) -> None:
        super().__init__(text)
        self.scene = scene
        self.item = item
        self.old_z = old_z
        self.new_z = new_z

    def redo(self) -> None:
        self.item.setZValue(self.new_z)
        self.scene.on_scene_mutated()

    def undo(self) -> None:
        self.item.setZValue(self.old_z)
        self.scene.on_scene_mutated()
