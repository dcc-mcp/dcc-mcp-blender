"""Bounded fixed-view orthographic camera helpers for modeling review."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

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


def _finite_nonnegative(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) and number >= 0.0 else default


def _direction(view: str) -> Tuple[float, float, float]:
    raw = VIEW_DIRECTIONS[view]
    length = math.sqrt(sum(component * component for component in raw))
    return tuple(component / length for component in raw)


def _camera_basis(
    direction: Tuple[float, float, float],
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    """Return the camera's right and up unit vectors in world space."""
    right = (-direction[1], direction[0], 0.0)
    right_length = math.sqrt(sum(component * component for component in right))
    right = tuple(component / right_length for component in right) if right_length else (1.0, 0.0, 0.0)
    up = (
        direction[1] * right[2] - direction[2] * right[1],
        direction[2] * right[0] - direction[0] * right[2],
        direction[0] * right[1] - direction[1] * right[0],
    )
    return right, up


def _ortho_scale(
    bounds: Dict[str, Any],
    direction: Tuple[float, float, float],
    aspect: float,
    target: Optional[Sequence[float]] = None,
    *,
    sensor_fit: str = "AUTO",
    shift_x: float = 0.0,
    shift_y: float = 0.0,
) -> float:
    """Compute the Blender ortho_scale that frames the bounds without cropping.

    Blender's ``ortho_scale`` is the horizontal span when the effective sensor
    fit is HORIZONTAL (or AUTO in landscape), and the vertical span when it is
    VERTICAL (or AUTO in portrait). Project the eight bounding-box corners
    relative to ``target`` so an explicit center still frames the scope.
    """
    low, high = bounds["min"], bounds["max"]
    center = [(low[axis] + high[axis]) / 2.0 for axis in range(3)]
    extents = [(high[axis] - low[axis]) / 2.0 for axis in range(3)]
    right, up = _camera_basis(direction)
    horizontal_fit = sensor_fit == "HORIZONTAL" or (sensor_fit == "AUTO" and aspect >= 1.0)

    half_width = 0.0
    half_height = 0.0
    for x in (-1.0, 1.0):
        for y in (-1.0, 1.0):
            for z in (-1.0, 1.0):
                sign = (x, y, z)
                corner = [
                    center[axis] + sign[axis] * extents[axis] - (target[axis] if target is not None else center[axis])
                    for axis in range(3)
                ]
                width = abs(sum(corner[axis] * right[axis] for axis in range(3)))
                height = abs(sum(corner[axis] * up[axis] for axis in range(3)))
                half_width = max(half_width, width)
                half_height = max(half_height, height)

    # Camera shifts displace the frame in normalized sensor units. Make sure
    # the shifted window still covers the projected bounds on both axes.
    shift_allowance_x = 1.0 + 2.0 * abs(shift_x)
    shift_allowance_y = 1.0 + 2.0 * abs(shift_y)
    if horizontal_fit:
        span = max(2.0 * half_width * shift_allowance_x, 2.0 * half_height * aspect * shift_allowance_y, 0.1)
    else:
        span = max(2.0 * half_height * shift_allowance_y, 2.0 * half_width / max(aspect, 1e-6) * shift_allowance_x, 0.1)
    return span * _MARGIN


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

        scene = bpy.context.scene
        if object_names:
            from ._asset_pipeline_ops import _objects_for_names

            selected, issues = _objects_for_names(bpy, list(object_names))
            if issues:
                return skill_error("Modeling scope contains missing objects", "modeling_scope_missing", issues=issues)
        else:
            selected = [obj for obj in (getattr(scene, "objects", []) or []) if getattr(obj, "type", None) == "MESH"]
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

        from mathutils import Vector

        direction = _direction(view)
        render = scene.render
        resolution_x = max(1, int(render.resolution_x))
        resolution_y = max(1, int(render.resolution_y))
        aspect = resolution_x / resolution_y
        scene_objects = getattr(scene, "objects", None)
        existing = (
            scene_objects.get(camera_name)
            if hasattr(scene_objects, "get")
            else next((obj for obj in (scene_objects or []) if str(getattr(obj, "name", "")) == camera_name), None)
        )
        if existing is None:
            return skill_error(
                "Review camera missing",
                f"Create a camera named {camera_name!r} before aligning it, or use an existing camera name.",
            )
        if getattr(existing, "type", None) != "CAMERA":
            return skill_error("Camera name conflict", "An object with this name is not a camera.")
        data = existing.data
        clip_start = _finite_nonnegative(getattr(data, "clip_start", 0.1), 0.1)
        clip_end = _finite_nonnegative(getattr(data, "clip_end", 1000.0), 1000.0)
        if clip_start <= 0 or clip_end <= clip_start:
            return skill_error(
                "Invalid camera clip range", "camera clip_start and clip_end must satisfy 0 < start < end."
            )
        # The camera sits at target - direction * distance, so its full depth
        # span must fit between clip_start and clip_end.
        depth = distance + (
            sum(
                max(
                    abs(bounds["min"][axis] - target[axis]),
                    abs(bounds["max"][axis] - target[axis]),
                )
                * abs(direction[axis])
                for axis in range(3)
            )
            if bounds is not None
            else 0.0
        )
        if depth >= clip_end - clip_start:
            return skill_error(
                "Camera clipping range too short",
                "Increase distance or camera clip_end so the modeled scope stays inside the near/far planes.",
            )
        sensor_fit = str(getattr(data, "sensor_fit", "AUTO"))
        if sensor_fit not in {"AUTO", "HORIZONTAL", "VERTICAL"}:
            sensor_fit = "AUTO"
        shift_x = float(getattr(data, "shift_x", 0.0))
        shift_y = float(getattr(data, "shift_y", 0.0))
        # Use a dedicated Camera datablock when shared so alignment does not
        # silently reconfigure other cameras using the same data.
        if getattr(getattr(existing, "users", 1), "__int__", lambda: 1)() > 1 or getattr(data, "users", 1) > 1:
            if not hasattr(data, "copy"):
                return skill_error("Shared camera data", "Cannot detach a shared camera datablock in this host.")
            existing.data = data.copy()
            data = existing.data
        scale = (
            _ortho_scale(
                bounds,
                direction,
                aspect,
                target,
                sensor_fit=sensor_fit,
                shift_x=shift_x,
                shift_y=shift_y,
            )
            if bounds is not None
            else max(distance, 1.0)
        )
        data.type = "ORTHO"
        data.ortho_scale = scale
        data.clip_start = clip_start
        data.clip_end = clip_end
        if hasattr(existing, "rotation_mode"):
            existing.rotation_mode = "XYZ"
        parent = getattr(existing, "parent", None)
        # ``direction`` points from the model toward the camera, so the camera's
        # local -Z viewing axis must track ``-direction``.
        viewing = Vector([-component for component in direction])
        location = [target[axis] + direction[axis] * distance for axis in range(3)]
        rotation = [float(component) for component in viewing.to_track_quat("-Z", "Y").to_euler()]
        if parent is not None:
            orientation = viewing.to_track_quat("-Z", "Y").to_matrix().to_4x4()
            orientation.translation = Vector(location)
            # matrix_world is already in world space; assigning the inverted
            # parent product would apply the parent transform twice.
            existing.matrix_world = orientation
            location = [float(component) for component in existing.location]
            rotation = [float(component) for component in existing.rotation_euler]
        else:
            existing.location = location
            existing.rotation_euler = rotation
        camera_name = str(existing.name)
        return skill_success(
            "Review camera aligned",
            view=view,
            camera_name=camera_name,
            location=location,
            rotation=rotation,
            ortho_scale=float(data.ortho_scale),
            center=target,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to align review camera")


__all__ = ["VIEW_DIRECTIONS", "align_reference_view"]
