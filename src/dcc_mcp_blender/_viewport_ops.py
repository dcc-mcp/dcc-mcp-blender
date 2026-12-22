"""Verified viewport framing for one current Blender object."""

from __future__ import annotations

import hmac
import math
import threading
from typing import Any, Optional

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from ._guarded_selection import outliner_rows


def _main_context(bpy: Any) -> Any:
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Blender's main thread is required")
    return bpy.context


def _view_area(context: Any) -> Optional[Any]:
    window = getattr(context, "window", None)
    screen = getattr(window, "screen", None)
    areas = [area for area in getattr(screen, "areas", ()) if area.type == "VIEW_3D"]
    return max(areas, key=lambda area: area.width * area.height, default=None)


def frame_selected(object_name: str, expected_selection_ref: str) -> dict:
    """Frame exactly one verified selected object and read back the viewport."""
    if not isinstance(object_name, str) or not object_name.strip():
        return skill_error("Invalid object_name", "Provide one non-empty object name.")
    if not isinstance(expected_selection_ref, str) or len(expected_selection_ref) != 64:
        return skill_error("Invalid selection_ref", "Use the exact selection_ref from list_objects.")
    try:
        import bpy
        context = _main_context(bpy)
        if context.mode != "OBJECT":
            return skill_error("Viewport framing rejected", "Blender must be in Object mode.")
        layer = context.view_layer
        target = layer.objects.get(object_name)
        if target is None or target.hide_viewport or target.hide_select:
            return skill_error("Viewport framing rejected", "The object is unavailable in the active view layer.")
        selected = [obj for obj in layer.objects if obj.select_get()]
        if selected != [target] or layer.objects.active != target:
            return skill_error("Viewport framing rejected", "Selection changed before viewport framing.")
        rows = [row for row in outliner_rows(bpy, None) if row["name"] == object_name]
        if len(rows) != 1 or not hmac.compare_digest(rows[0]["selection_ref"], expected_selection_ref):
            return skill_error("Stale object reference", "Refresh the Blender scene and select the object again.")

        from mathutils import Vector

        area = _view_area(context)
        if area is None:
            return skill_error("Viewport framing unavailable", "The current Blender window has no 3D View.")
        space = area.spaces.active
        view = space.region_3d
        region = next((item for item in area.regions if item.type == "WINDOW"), None)
        if (
            view is None
            or region is None
            or space.region_quadviews
            or space.lock_object
            or space.lock_cursor
            or view.view_perspective == "CAMERA"
            or not target.visible_get(view_layer=layer, viewport=space)
        ):
            return skill_error("Viewport framing unavailable", "The active 3D View cannot be framed safely.")

        points = [target.matrix_world @ Vector(corner) for corner in target.bound_box]
        center = sum(points, Vector()) / len(points)
        radius = max((point - center).length for point in points)
        if not radius:
            center = target.matrix_world.translation.copy()
        aspect = max(region.width, region.height) / max(1, min(region.width, region.height))
        distance = (
            max(0.01, radius * 1.15 * math.hypot(1, aspect * space.lens / 18))
            if radius
            else view.view_distance
        )
        if not all(math.isfinite(value) for value in (*center, distance)):
            return skill_error("Viewport framing unavailable", "The object bounds are not finite.")

        view.view_location = center
        view.view_distance = distance
        actual_center = view.view_location.copy()
        actual_distance = float(view.view_distance)
        if (
            (actual_center - center).length > max(1e-5, radius * 1e-4)
            or not math.isclose(actual_distance, distance, rel_tol=1e-4)
        ):
            return skill_error("Viewport framing unconfirmed", "Blender did not confirm the new viewport state.")
        region.tag_redraw()
        return skill_success(
            "Viewport framed",
            object_name=object_name,
            framed=True,
            postcondition={
                "method": "viewport_readback",
                "verified": True,
                "expected": {"object_name": object_name},
                "actual": {
                    "object_name": object_name,
                    "view_location": list(actual_center),
                    "view_distance": actual_distance,
                },
            },
        )
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError) as exc:
        return skill_exception(exc, message="Failed to frame Blender object")
