"""Current-scene references and guarded selection on Blender's operation thread."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
from contextlib import contextmanager, suppress
from itertools import islice
from typing import Any, Iterator

# The two skill scripts are loaded independently. Only this imported module
# owns the ephemeral key, which must never be stored in a .blend file or reply.
_SESSION_KEY = secrets.token_bytes(32)
_OUTLINER_LIMIT = 80


class SelectionRestoreError(RuntimeError):
    """The host did not confirm restoration of the original selection."""


def _context(bpy: Any) -> Any:
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Blender's main thread is required")
    return bpy.context


def _identity(value: int) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("Missing Blender session identity")
    return value


def _reference(scene: Any, layer: Any, obj: Any) -> str:
    # A ViewLayer is an RNA struct owned by the scene, not an ID datablock.
    # Use native session UIDs for IDs so reusing an address cannot revive a row.
    identity = (
        os.getpid(),
        _identity(scene.session_uid),
        scene.name,
        _identity(layer.as_pointer()),
        layer.name,
        _identity(obj.session_uid),
        obj.name,
    )
    return hmac.digest(_SESSION_KEY, json.dumps(identity).encode("ascii"), "sha256").hex()


def _selected(obj: Any, layer: Any) -> bool:
    state = obj.select_get(view_layer=layer)
    if not isinstance(state, bool):
        raise ValueError("Selection status unavailable")
    return state


def outliner_rows(bpy: Any, type_filter: str | None) -> list[dict]:
    """Bound the native scene iteration before applying the optional type filter."""
    context = _context(bpy)
    scene, layer = context.scene, context.view_layer
    return [
        {
            "name": obj.name,
            "type": obj.type,
            "in_current_scene": True,
            "selected": _selected(obj, layer),
            "selection_ref": _reference(scene, layer, obj),
        }
        for obj in islice(scene.objects, _OUTLINER_LIMIT)
        if not type_filter or obj.type == type_filter
    ]


def _unique_object(objects: Any, name: str) -> Any:
    matches = (obj for obj in objects if obj.name == name)
    obj = next(matches, None)
    if obj is None or next(matches, None) is not None:
        raise ValueError("Missing or ambiguous object")
    return obj


def _target(context: Any, name: str, expected: str, selected: dict[int, Any]) -> Any:
    if context.mode != "OBJECT":
        raise ValueError("Object mode required")
    scene, layer = context.scene, context.view_layer
    obj = _unique_object(scene.objects, name)
    if not hmac.compare_digest(_reference(scene, layer, obj), expected):
        raise ValueError("Stale object reference")
    member = _unique_object(layer.objects, name)
    if member.session_uid != obj.session_uid or obj.mode != "OBJECT":
        raise ValueError("Object unavailable in this view layer")
    # Replacing a locked selection could leave no way to restore it on failure.
    selectable = {_identity(item.session_uid) for item in context.selectable_objects}
    affected = {**selected, obj.session_uid: obj}
    if not affected.keys() <= selectable or any(
        item.hide_select or not item.visible_get(view_layer=layer) for item in affected.values()
    ):
        raise ValueError("Object is not selectable")
    return obj


def _selection(layer: Any) -> dict[int, Any]:
    return {_identity(obj.session_uid): obj for obj in layer.objects if _selected(obj, layer)}


def _active_uid(obj: Any) -> int | None:
    return None if obj is None else _identity(obj.session_uid)


def _restore(layer: Any, previous: dict[int, Any], active: Any, touched: list[tuple[Any, bool]]) -> None:
    # A setter can write and then raise. Undo attempted writes even if reading
    # the selection is temporarily unavailable. Only the final readback counts.
    for obj, was_selected in reversed(touched):
        with suppress(Exception):
            obj.select_set(was_selected, view_layer=layer)
    with suppress(Exception):
        layer.objects.active = active
    with suppress(Exception):
        if _selection(layer).keys() == previous.keys() and _active_uid(layer.objects.active) == _active_uid(active):
            return
    raise SelectionRestoreError("Selection restoration could not be verified")


@contextmanager
def guarded_replacement(bpy: Any, name: str, expected: str) -> Iterator[tuple[list[str], str]]:
    """Keep rollback available through readback and construction of the result."""
    context = _context(bpy)
    layer = context.view_layer
    previous, active = _selection(layer), layer.objects.active
    active_uid = _active_uid(active)
    target = _target(context, name, expected, previous)
    uid = target.session_uid
    touched = []
    try:
        # Do not clear a working selection if Blender refuses the requested one.
        if uid not in previous:
            touched.append((target, False))
            target.select_set(True, view_layer=layer)
            if not _selected(target, layer):
                raise RuntimeError("Selection refused")
        if active_uid != uid:
            layer.objects.active = target
            if _active_uid(layer.objects.active) != uid:
                raise RuntimeError("Active object change refused")
        for old_uid, obj in previous.items():
            if old_uid != uid:
                touched.append((obj, True))
                obj.select_set(False, view_layer=layer)

        context = _context(bpy)
        selected, current = _selection(context.view_layer), context.view_layer.objects.active
        _target(context, name, expected, selected)
        if (
            selected.keys() != {uid}
            or _active_uid(current) != uid
            or selected[uid].name != name
            or current.name != name
        ):
            raise RuntimeError("Selection readback mismatch")
        yield [selected[uid].name], current.name
    except BaseException:
        _restore(layer, previous, active, touched)
        raise
