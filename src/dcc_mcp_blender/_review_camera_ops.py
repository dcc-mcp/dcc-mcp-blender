"""Bounded fixed-view orthographic camera helpers for modeling review."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from ._core_compat import require_compatible_core
from ._model_state import _build_model_state
from ._modeling_quality import _combined_bounds

require_compatible_core()

VIEW_DIRECTIONS: Dict[str, Tuple[float, float, float]] = {
    "front": (0.0, -1.0, 0.0),
    "side": (1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0),
    "three_quarter": (1.0, -1.0, 0.65),
}
_CAMERA_NAME = "DCC_MCP_ReviewCamera"
_MARGIN = 1.25


def _direction(view: str) -> Tuple[float, float, float]:
    raw = VIEW_DIRECTIONS[view]
    length = math.sqrt(sum(component * component for component in raw))
    return tuple(component / length for component in raw)


def _orient(camera: Any, view: str) -> Tuple[float, float, float]:
    """Point the camera at the scene centre using Blender's -Z / +Y convention."""
    from mathutils import Vector

    direction = Vector(_direction(view))
    camera.location = Vector((0.0, 0.0, 0.0)) - direction
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return tuple(float(component) for component in direction)


def _ortho_scale(bounds: Dict[str, Any], direction: Tuple[float, float, float], aspect: float) -> float:
    low, high = bounds["min"], bounds["max"]
    extents = [(high[axis] - low[axis]) / 2.0 for axis in range(3)]
    # Project the eight bounding-box corners onto the camera's right/up axes
    # so the orthographic frame contains the whole modeled scope.
    right = (-direction[1], direction[0], 0.0)
    right_length = math.sqrt(sum(component * component for component in right))
    right = tuple(component / right_length for component in right) if right_length else (1.0, 0.0, 0.0)
    up = (
        direction[1] * right[2] - direction[2] * right[1],
        direction[2] * right[0] - direction[0] * right[2],
        direction[0] * right[1] - direction[1] * right[0],
    )
    half_width = 0.0
    half_height = 0.0
    for x in (-1.0, 1.0):
        for y in (-1.0, 1.0):
            for z in (-1.0, 1.0):
                relative = [x * extents[0], y * extents[1], z * extents[2]]
                width = abs(sum(relative[axis] * right[axis] for axis in range(3)))
                height = abs(sum(relative[axis] * up[axis] for axis in range(3)))
                half_width = max(half_width, width)
                half_height = max(half_height, height)
    return max(2.0 * half_width, 2.0 * half_height / max(aspect, 1e-6), 0.1) * _MARGIN


def align_reference_view(
    view: str,
    object_names: Optional[List[str]] = None,
    camera_name: str = _CAMERA_NAME,
    distance: float = 10.0,
    center: Optional[list] = None,
) -> dict:
    """Align an existing review camera for one fixed view without scene mutations."""
    try:
        import bpy

        if view not in VIEW_DIRECTIONS:
            return skill_error(
                "Unsupported review view",
                "view must be one of front, side, top, three_quarter.",
            )
        try:
            distance = float(distance)
        except (TypeError, ValueError):
            return skill_error("Invalid camera distance", "distance must be a finite positive number.")
        if not math.isfinite(distance) or distance <= 0:
            return skill_error("Invalid camera distance", "distance must be a finite positive number.")

        objects = list(getattr(bpy.context.scene, "objects", []) or [])
        if object_names:
            from ._asset_pipeline_ops import _objects_for_names

            selected, issues = _objects_for_names(bpy, list(object_names))
            if issues:
                return skill_error("Modeling scope contains missing objects", "modeling_scope_missing", issues=issues)
        else:
            selected = [obj for obj in objects if getattr(obj, "type", None) == "MESH"]
        state = _build_model_state(selected)
        bounds = _combined_bounds(state)
        if bounds is None and center is None:
            return skill_error(
                "Review bounds unavailable",
                "No scoped mesh bounds or explicit center were available for camera alignment.",
            )
        target = (
            [float(value) for value in center]
            if center is not None
            else [(bounds["min"][axis] + bounds["max"][axis]) / 2.0 for axis in range(3)]
        )
        if len(target) != 3 or any(not math.isfinite(value) for value in target):
            return skill_error("Invalid review center", "center must contain three finite numbers.")

        scene = bpy.context.scene
        from mathutils import Vector

        direction = _direction(view)
        render = scene.render
        aspect = max(1, int(render.resolution_x)) / max(1, int(render.resolution_y))
        scale = _ortho_scale(bounds, direction, aspect) if bounds is not None else max(distance, 1.0)
        location = [target[axis] - direction[axis] * distance for axis in range(3)]
        rotation = [float(component) for component in Vector(direction).to_track_quat("-Z", "Y").to_euler()]
        scene_objects = getattr(scene, "objects", None)
        existing = (
            scene_objects.get(camera_name)
            if hasattr(scene_objects, "get")
            else next((obj for obj in (scene_objects or []) if str(getattr(obj, "name", "")) == camera_name), None)
        )
        if existing is not None:
            if getattr(existing, "type", None) != "CAMERA":
                return skill_error("Camera name conflict", "An object with this name is not a camera.")
            existing.data.type = "ORTHO"
            existing.data.ortho_scale = scale
            existing.location = location
            existing.rotation_euler = rotation
            camera_name = str(existing.name)
        else:
            return skill_error(
                "Review camera missing",
                f"Create a camera named {camera_name!r} before aligning it, or use an existing camera name.",
            )
        return skill_success(
            "Review camera aligned",
            view=view,
            camera_name=camera_name,
            location=location,
            rotation=rotation,
            ortho_scale=float(existing.data.ortho_scale),
            center=target,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to align review camera")


__all__ = ["VIEW_DIRECTIONS", "align_reference_view"]
