"""Verified viewport framing for one current Blender object."""

from __future__ import annotations

import hmac
import math
import threading
from typing import Any, Optional

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from ._guarded_selection import _active_uid, _reference, _selected, _selection, _unique_object


def _main_context(bpy: Any) -> Any:
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("Blender's main thread is required")
    return bpy.context


def _view_area(context: Any) -> Optional[Any]:
    window = getattr(context, "window", None)
    if (
        window is None
        or getattr(window, "scene", None) != context.scene
        or getattr(window, "view_layer", None) != context.view_layer
    ):
        return None
    screen = getattr(window, "screen", None)
    views = [item for item in getattr(screen, "areas", ()) if getattr(item, "type", None) == "VIEW_3D"]
    area = getattr(context, "area", None)
    if getattr(area, "type", None) == "VIEW_3D":
        return area if area in views else None
    # Timer dispatch may have no area. Size or screen order never identifies
    # the intended viewport when multiple 3D views share a window.
    return views[0] if len(views) == 1 else None


def frame_selected(object_name: str, expected_selection_ref: str) -> dict:
    """Frame exactly one verified selected object and read back the viewport."""
    if not isinstance(object_name, str) or not object_name.strip():
        return skill_error("Invalid object_name", "Provide one non-empty object name.")
    if not isinstance(expected_selection_ref, str) or len(expected_selection_ref) != 64:
        return skill_error("Invalid selection_ref", "Use the exact selection_ref from list_objects.")
    try:
        import bpy
        from mathutils import Vector

        context = _main_context(bpy)
        if context.mode != "OBJECT":
            return skill_error("Viewport framing rejected", "Blender must be in Object mode.")
        scene, layer = context.scene, context.view_layer
        # Bind the reference to the same unique native object the outliner lists.
        try:
            target = _unique_object(scene.objects, object_name)
        except ValueError:
            return skill_error("Viewport framing rejected", "The object is unavailable in the active view layer.")
        if not hmac.compare_digest(_reference(scene, layer, target), expected_selection_ref):
            return skill_error("Stale object reference", "Refresh the Blender scene and select the object again.")
        try:
            member = _unique_object(layer.objects, object_name)
        except ValueError:
            return skill_error("Viewport framing rejected", "The object is unavailable in the active view layer.")
        if member.session_uid != target.session_uid or target.mode != "OBJECT":
            return skill_error("Viewport framing rejected", "The object is unavailable in the active view layer.")
        if target.hide_viewport or target.hide_select or not target.visible_get(view_layer=layer):
            return skill_error("Viewport framing rejected", "The object is unavailable in the active view layer.")
        if _selection(layer).keys() != {target.session_uid} or _active_uid(layer.objects.active) != target.session_uid:
            return skill_error("Viewport framing rejected", "Selection changed before viewport framing.")
        if not _selected(target, layer):
            return skill_error("Viewport framing rejected", "Selection changed before viewport framing.")

        area = _view_area(context)
        if area is None:
            return skill_error(
                "Viewport framing unavailable", "Cannot identify a single 3D View in the current Blender window."
            )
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

        box = getattr(target, "bound_box", None)
        if not box:
            return skill_error("Viewport framing unavailable", "The object has no bounding box.")
        if not all(math.isfinite(float(value)) for corner in box for value in corner):
            return skill_error("Viewport framing unavailable", "The object bounds are not finite.")
        points = [target.matrix_world @ Vector(corner) for corner in box]
        center = sum(points, Vector()) / len(points)
        radius = max((point - center).length for point in points)
        if not radius:
            center = target.matrix_world.translation.copy()
        aspect = max(region.width, region.height) / max(1, min(region.width, region.height))
        distance = max(0.01, radius * 1.15 * math.hypot(1, aspect * space.lens / 18)) if radius else view.view_distance
        if not all(math.isfinite(value) for value in (*center, radius, distance)) or distance <= 0:
            return skill_error("Viewport framing unavailable", "The object bounds are not finite.")

        clip_start, clip_end = float(space.clip_start), float(space.clip_end)
        if not (math.isfinite(clip_start) and math.isfinite(clip_end) and 0 < clip_start < clip_end):
            return skill_error("Viewport framing unavailable", "The active 3D View clip range is invalid.")
        # Keep the whole bounding sphere between the near and far clip planes.
        near_distance = max(0.01, distance - radius)
        far_distance = distance + radius
        if near_distance <= clip_start or far_distance >= clip_end:
            return skill_error(
                "Viewport framing unavailable",
                "The object does not fit inside the active 3D View clip range.",
            )

        selection_before = set(_selection(layer))
        active_before = _active_uid(layer.objects.active)
        view.view_location = center
        view.view_distance = distance
        actual_center = view.view_location.copy()
        actual_distance = float(view.view_distance)
        if (
            not all(math.isfinite(value) for value in (*actual_center, actual_distance))
            or (actual_center - center).length > max(1e-5, radius * 1e-4)
            or not math.isclose(actual_distance, distance, rel_tol=1e-4)
            or set(_selection(layer)) != selection_before
            or _active_uid(layer.objects.active) != active_before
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
    except (AttributeError, ReferenceError, RuntimeError, TypeError, ValueError, ZeroDivisionError) as exc:
        return skill_exception(exc, message="Failed to frame Blender object")
