from __future__ import annotations

import os

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QGraphicsItem, QGraphicsPixmapItem

from core.models.layout_editor import LayoutCanvasSpec, LayoutObject, LayoutObjectStyle
from ui.widgets.layout_editing import (
    EditableLayoutRecord,
    align_records,
    bring_records_to_front,
    move_records,
    normalize_z_order,
    send_records_to_back,
    set_records_hidden,
    set_records_locked,
    visible_records,
)
from ui.widgets.editable_text_item import EditableMovableTextItem


def _app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


def _records() -> list[EditableLayoutRecord]:
    return [
        EditableLayoutRecord("shape", "a", {}, 30, 40, 20, 10, z_order=2),
        EditableLayoutRecord("shape", "b", {}, 80, 20, 30, 15, locked=True, z_order=1),
        EditableLayoutRecord("shape", "c", {}, 120, 60, 25, 25, hidden=True, z_order=3),
        EditableLayoutRecord("shape", "d", {}, 10, 90, 40, 20, z_order=0),
    ]


def test_layout_editing_records_respect_lock_hide_and_z_order() -> None:
    records = _records()

    assert [record.uid for record in visible_records(records)] == ["a", "b", "d"]
    assert move_records(records, 5, -10) is True
    assert records[0].x == 35
    assert records[1].x == 80
    assert records[2].x == 120
    assert records[3].x == 15

    assert align_records(records, "left") is True
    assert records[0].x == 15
    assert records[1].x == 80
    assert records[2].x == 120
    assert records[3].x == 15

    assert set_records_locked([records[0]], True) is True
    assert records[0].locked is True
    assert set_records_hidden([records[3]], True) is True
    assert records[3].hidden is True

    assert normalize_z_order(records) is True
    assert sorted(record.z_order for record in records) == [0, 1, 2, 3]
    assert bring_records_to_front(records, {"b"}) is False
    records[1].locked = False
    assert bring_records_to_front(records, {"b"}) is True
    assert records[1].z_order == max(record.z_order for record in records)
    assert send_records_to_back(records, {"b"}) is True
    assert records[1].z_order == min(record.z_order for record in records)


def test_editable_layout_record_positional_can_resize_compatibility() -> None:
    record = EditableLayoutRecord("text", "id", None, 0, 0, 10, 10, False, False)

    assert record.locked is False
    assert record.can_resize is False
    assert record.hidden is False

def test_legacy_read_only_render():
    from ui.layout_adapters.legacy_render import render_layout
    app=_app()
    spec=LayoutCanvasSpec('legacy',200,120)
    item=LayoutObject('note','text',10,10,160,50,text='Legacy')
    before=item.to_dict()
    image=render_layout(spec,[item],lambda _:None,144)
    assert (image.width(),image.height())==(400,240)
    assert any(image.pixelColor(x,y)!=image.pixelColor(0,0) for x in range(20,240) for y in range(20,100))
    assert before==item.to_dict()
