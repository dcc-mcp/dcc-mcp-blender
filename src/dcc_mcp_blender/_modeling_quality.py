"""Reference-driven modeling acceptance helpers for Blender.

The helpers are pure except for bounded ``bpy`` reads inside the exported
tool functions. They never mutate scene objects: failed checks and incomplete
evidence are returned as observable ``fail``/``unknown`` results so the
modeling mutation that produced the state always succeeds.
"""

from __future__ import annotations

import math
import os
import stat as stat_module
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from ._asset_pipeline_ops import _objects_for_names
from ._core_compat import require_compatible_core
from ._model_state import CHECK_NAMES, _build_model_state
from ._png_integrity import is_complete_png

try:
    from dcc_mcp_core.verification import validate_scene_vs_spec, validate_spec_document
    from dcc_mcp_core.verification.schemas import SCHEMA_MODEL_STATE, validate_state_export
except ImportError:
    validate_scene_vs_spec = None  # type: ignore[assignment]
    validate_spec_document = None  # type: ignore[assignment]
    SCHEMA_MODEL_STATE = "dcc-mcp/model-state"  # type: ignore[assignment]
    validate_state_export = None  # type: ignore[assignment]

# Identities compared between fstat calls and the path's current stat so a
# concurrent write or path replacement cannot make a stale PNG read pass.
_FILE_IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns")

require_compatible_core()

REVIEW_VIEWS = ("front", "side", "top", "three_quarter")
_DEFAULT_RESOLUTION = [1920, 1080]
_MAX_MESHES = 256
_MAX_OBJECTS = 512
_MAX_REFERENCE_POINTS = 64


def _finite(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _vector3(value: Any) -> Optional[List[float]]:
    try:
        values = [float(component) for component in value]
    except (TypeError, ValueError):
        return None
    if len(values) != 3 or any(not math.isfinite(component) for component in values):
        return None
    return values


def _scene_objects(bpy: Any) -> List[Any]:
    return list(getattr(getattr(bpy.context, "scene", None), "objects", []) or [])


def _object_map(bpy: Any) -> Dict[str, Any]:
    return {str(getattr(obj, "name", "")): obj for obj in _scene_objects(bpy) if str(getattr(obj, "name", ""))}


class _TranslationMatrix:
    """Minimal translation matrix fallback for bounded doubles."""

    def __init__(self, location: Sequence[float]):
        self.location = [float(value) for value in location]

    def __matmul__(self, vector: Any) -> List[float]:
        return [self.location[axis] + float(vector[axis]) for axis in range(3)]


def _world_matrix(bpy: Any, obj: Any) -> Any:
    matrix = getattr(obj, "matrix_world", None)
    if matrix is not None:
        return matrix
    location = getattr(obj, "location", (0.0, 0.0, 0.0))
    try:
        from mathutils import Matrix

        translation = Matrix.Translation(location)
        # A bare mathutils stub returns a generic MagicMock whose row access is
        # not numeric; only accept a real 4x4 matrix with numeric rows.
        if len(translation) == 4 and all(len(row) == 4 for row in translation):
            return translation
    except (ImportError, AttributeError, TypeError):
        pass
    return _TranslationMatrix(location)


def _world_point(bpy: Any, matrix: Any, point: Sequence[float]) -> Optional[List[float]]:
    vector: Any = tuple(float(component) for component in point)
    try:
        from mathutils import Vector

        candidate = Vector(vector)
        if len(candidate) == 3:
            vector = candidate
    except (ImportError, TypeError, ValueError):
        pass
    try:
        transformed = matrix @ vector if matrix is not None else vector
        values = [float(component) for component in transformed]
        return values if len(values) == 3 else None
    except (TypeError, ValueError):
        return None


def _coerce_points(value: Any, label: str) -> Optional[List[List[float]]]:
    if value is None:
        return None
    try:
        items = list(value)
    except TypeError:
        return None
    if not 1 <= len(items) <= _MAX_REFERENCE_POINTS:
        raise ValueError(f"{label} must contain 1 to {_MAX_REFERENCE_POINTS} 3D points.")
    points: List[List[float]] = []
    for item in items:
        point = _vector3(item)
        if point is None:
            raise ValueError(f"{label} must contain only finite 3D points.")
        points.append(point)
    return points


def _coerce_float(value: Any, label: str, *, minimum: float = 0.0, allow_none: bool = False) -> Optional[float]:
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{label} is required.")
    number = _finite(value)
    if number is None or number < minimum:
        raise ValueError(f"{label} must be a finite number >= {minimum}.")
    return number


def _combined_bounds(state: Dict[str, Any]) -> Optional[Dict[str, List[float]]]:
    boxes = [mesh.get("bounds") for mesh in state.get("meshes", []) if isinstance(mesh, dict)]
    boxes = [box for box in boxes if isinstance(box, dict) and "min" in box and "max" in box]
    if not boxes:
        return None
    return {
        "min": [min(float(box["min"][axis]) for box in boxes) for axis in range(3)],
        "max": [max(float(box["max"][axis]) for box in boxes) for axis in range(3)],
    }


def _view_bounds(view: str, bounds: Dict[str, List[float]]) -> Optional[Tuple[float, float]]:
    low, high = bounds["min"], bounds["max"]
    if view == "front":
        return low[0], high[0]
    if view == "side":
        return low[1], high[1]
    if view == "top":
        return low[2], high[2]
    if view == "three_quarter":
        # Project all eight corners onto the diagonal viewing plane instead of
        # mixing the min/max of unrelated axes, which changes with translation.
        direction = (1.0, -1.0, 0.65)
        length = math.sqrt(sum(component * component for component in direction))
        axis = tuple(component / length for component in direction)
        extents = [(high[axis_index] - low[axis_index]) / 2.0 for axis_index in range(3)]
        center = [(high[axis_index] + low[axis_index]) / 2.0 for axis_index in range(3)]
        half = sum(extents[axis_index] * abs(axis[axis_index]) for axis_index in range(3))
        projected_center = sum(center[axis_index] * axis[axis_index] for axis_index in range(3))
        return projected_center - half, projected_center + half
    return None


def _reference_extent(reference: Dict[str, Any], view: str) -> Optional[float]:
    boxes = reference.get("bounds")
    if isinstance(boxes, dict) and "min" in boxes and "max" in boxes:
        extent = _view_bounds(view, boxes)
        if extent is not None:
            return extent[1] - extent[0]
    elif isinstance(boxes, (list, tuple)) and len(boxes) == 2:
        low, high = _vector3(boxes[0]), _vector3(boxes[1])
        if low is not None and high is not None:
            extent = _view_bounds(view, {"min": low, "max": high})
            if extent is not None:
                return extent[1] - extent[0]
    width = _finite(reference.get("width"))
    height = _finite(reference.get("height"))
    if view == "front" and width is not None and width > 0:
        return width
    if view == "side" and height is not None and height > 0:
        return height
    return None


def _reference_center(reference: Dict[str, Any]) -> Optional[List[float]]:
    center = reference.get("center")
    if center is not None:
        resolved = _vector3(center)
        if resolved is None:
            raise ValueError("reference.center must contain three finite numbers.")
        return resolved
    boxes = reference.get("bounds")
    if isinstance(boxes, dict) and "min" in boxes and "max" in boxes:
        return [(float(boxes["min"][axis]) + float(boxes["max"][axis])) / 2.0 for axis in range(3)]
    if isinstance(boxes, (list, tuple)) and len(boxes) == 2:
        low, high = _vector3(boxes[0]), _vector3(boxes[1])
        if low is not None and high is not None:
            return [(low[axis] + high[axis]) / 2.0 for axis in range(3)]
    return None


def _model_extent(bounds: Dict[str, List[float]], view: str) -> float:
    pair = _view_bounds(view, bounds)
    if pair is None:
        return 0.0
    return pair[1] - pair[0]


def _bounds_alignment(
    state: Dict[str, Any],
    reference: Optional[Dict[str, Any]],
    tolerance: float,
) -> Dict[str, Any]:
    bounds = _combined_bounds(state)
    if bounds is None:
        return {"status": "unknown", "reason": "scene bounds unavailable"}
    center = _reference_center(reference) if reference else None
    if center is not None:
        offset = [(bounds["min"][axis] + bounds["max"][axis]) / 2.0 - center[axis] for axis in range(3)]
        reference_distance = max(abs(value) for value in offset)
    else:
        offset = [0.0, 0.0, 0.0]
        reference_distance = 0.0

    views: Dict[str, Dict[str, Any]] = {}
    has_unknown = False
    has_fail = False
    for view in REVIEW_VIEWS:
        model_extent = _model_extent(bounds, view)
        expected_extent = _reference_extent(reference, view) if reference else None
        if expected_extent is None:
            views[view] = {"model_extent": round(model_extent, 9), "status": "unknown"}
            has_unknown = True
            continue
        difference = abs(model_extent - expected_extent)
        view_status = "pass" if difference <= tolerance else "fail"
        if view_status == "fail":
            has_fail = True
        views[view] = {
            "model_extent": round(model_extent, 9),
            "expected_extent": round(expected_extent, 9),
            "absolute_error": round(difference, 9),
            "status": view_status,
        }
    center_pass = reference_distance <= tolerance
    if not center_pass:
        has_fail = True
    status = "fail" if has_fail else "unknown" if has_unknown else "pass"
    return {
        "status": status,
        "tolerance": tolerance,
        "offset": [round(value, 9) for value in offset],
        "center_status": "pass" if center_pass else "fail",
        "views": views,
    }


def _point_alignment(
    reference_points: List[List[float]],
    source_points: Optional[List[List[float]]],
    tolerance: float,
) -> Dict[str, Any]:
    if source_points is None:
        return {
            "status": "unknown",
            "reason": "reference points supplied without model landmark points or named objects",
            "count": len(reference_points),
        }
    if len(source_points) != len(reference_points):
        return {
            "status": "fail",
            "reason": "model and reference point counts differ",
            "model_count": len(source_points),
            "reference_count": len(reference_points),
        }
    errors = [
        math.sqrt(sum((model[axis] - reference[axis]) ** 2 for axis in range(3)))
        for model, reference in zip(source_points, reference_points)
    ]
    worst = max(errors)
    return {
        "status": "pass" if worst <= tolerance else "fail",
        "tolerance": tolerance,
        "point_count": len(errors),
        "max_error": round(worst, 9),
        "mean_error": round(sum(errors) / len(errors), 9),
    }


def _model_landmark_points(
    bpy: Any,
    objects: Dict[str, Any],
    landmark_names: Optional[List[str]],
) -> Optional[List[List[float]]]:
    if not landmark_names:
        return None
    points: List[List[float]] = []
    for name in landmark_names:
        obj = objects.get(str(name))
        if obj is None:
            return None
        matrix = _world_matrix(bpy, obj)
        point = _world_point(bpy, matrix, (0.0, 0.0, 0.0)) if matrix is not None else None
        if point is None:
            return None
        points.append(point)
    return points


def evaluate_reference_alignment(
    state: Dict[str, Any],
    *,
    reference: Optional[Dict[str, Any]] = None,
    reference_points: Optional[List[List[float]]] = None,
    model_points: Optional[List[List[float]]] = None,
    landmark_names: Optional[List[str]] = None,
    tolerance: float = 0.05,
    bpy: Any = None,
) -> Dict[str, Any]:
    """Compare bounded reference geometry or landmark points with model state."""
    tolerance = _coerce_float(tolerance, "tolerance")
    if reference is not None and not isinstance(reference, dict):
        raise ValueError("reference must be an object.")
    resolved_reference_points = _coerce_points(reference_points, "reference_points")
    resolved_model_points = _coerce_points(model_points, "model_points")
    resolved_landmark_names = [str(name) for name in landmark_names] if landmark_names else None

    bounds_result = _bounds_alignment(state, reference, tolerance)
    point_result: Optional[Dict[str, Any]] = None
    if resolved_reference_points is not None:
        if resolved_model_points is None and resolved_landmark_names and bpy is not None:
            resolved_model_points = _model_landmark_points(bpy, _object_map(bpy), resolved_landmark_names)
        point_result = _point_alignment(
            resolved_reference_points,
            resolved_model_points,
            tolerance,
        )

    statuses = [bounds_result["status"]]
    if point_result is not None:
        statuses.append(point_result["status"])
    status = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
    return {
        "status": status,
        "tolerance": tolerance,
        "bounds": bounds_result,
        "points": point_result,
    }


def evaluate_model_quality(
    state: Dict[str, Any],
    spec: Dict[str, Any],
    *,
    alignment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Combine canonical scene-vs-spec checks with reference and view evidence."""
    if validate_state_export is not None:
        validate_state_export(state, SCHEMA_MODEL_STATE)
    if not isinstance(spec, dict):
        raise ValueError("spec must be an object.")
    if validate_scene_vs_spec is None:
        return {"status": "unknown", "passed": False, "reason": "core scene spec validator unavailable"}

    core_spec = {key: value for key, value in spec.items() if key not in {"view_evidence", "reference_alignment"}}
    if validate_spec_document is not None:
        # Reject misspelled or unsupported model-spec@1 keys instead of letting
        # the permissive evaluator silently ignore them and report a false pass.
        validate_spec_document(core_spec)
    result = validate_scene_vs_spec(state, core_spec).to_dict()

    if "view_evidence" in spec and spec["view_evidence"] is None:
        raise ValueError("spec.view_evidence must be an object, not null.")
    view_evidence = spec.get("view_evidence")
    if view_evidence is not None:
        if not isinstance(view_evidence, dict):
            raise ValueError("spec.view_evidence must be an object.")
        result["views"] = evaluate_view_evidence(
            view_evidence.get("captures"),
            resolution=view_evidence.get("resolution"),
            views=view_evidence.get("views"),
        )
    if alignment is not None:
        result["alignment"] = alignment

    statuses = [result["status"]]
    if "views" in result:
        statuses.append(result["views"]["status"])
    if alignment is not None:
        statuses.append(alignment.get("status", "unknown"))
    status = "fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"
    result["status"] = status
    result["passed"] = status == "pass"
    return result


def evaluate_view_evidence(
    captures: Any,
    *,
    resolution: Any = None,
    views: Any = None,
) -> Dict[str, Any]:
    """Validate fixed front, side, top, and three-quarter review captures."""
    if resolution is None:
        resolved_resolution = list(_DEFAULT_RESOLUTION)
    else:
        try:
            resolved_resolution = [int(value) for value in resolution]
        except TypeError:
            raise ValueError("resolution must contain two positive integers.")
        if len(resolved_resolution) != 2 or any(value < 1 for value in resolved_resolution):
            raise ValueError("resolution must contain two positive integers.")
    if views is None:
        resolved_views = list(REVIEW_VIEWS)
    else:
        try:
            resolved_views = [str(value) for value in views]
        except TypeError:
            raise ValueError("views must be an array of view names.")
        if not resolved_views or any(view not in REVIEW_VIEWS for view in resolved_views):
            raise ValueError(f"views must be a non-empty subset of {', '.join(REVIEW_VIEWS)}.")
    if captures is None:
        return {
            "status": "unknown",
            "passed": False,
            "plan": [
                {"view": view, "target": "active_viewport", "resolution": resolved_resolution}
                for view in resolved_views
            ],
            "failures": [
                {"view": view, "check": "missing", "message": "no capture evidence"} for view in resolved_views
            ],
        }
    if not isinstance(captures, (list, tuple)):
        raise ValueError("captures must be an array of capture records.")

    by_view: Dict[str, Any] = {}
    for capture in captures:
        if isinstance(capture, dict):
            by_view.setdefault(str(capture.get("view", "")), capture)
    failures: List[Dict[str, Any]] = []
    checks: List[Dict[str, Any]] = []
    for view in resolved_views:
        capture = by_view.get(view)
        if capture is None:
            failures.append({"view": view, "check": "missing", "message": "no capture for required view"})
            checks.append({"view": view, "status": "unknown"})
            continue
        view_failures: List[Dict[str, Any]] = []
        width = capture.get("width")
        height = capture.get("height")
        if width != resolved_resolution[0] or height != resolved_resolution[1]:
            view_failures.append(
                {
                    "view": view,
                    "check": "resolution",
                    "message": f"capture resolution {width}x{height} != {resolved_resolution[0]}x{resolved_resolution[1]}",
                }
            )
        target = capture.get("target")
        if target is None:
            checks.append({"view": view, "status": "unknown"})
            failures.append({"view": view, "check": "target", "message": "capture target is missing"})
            continue
        if str(target) != "active_viewport":
            view_failures.append(
                {"view": view, "check": "target", "message": f"capture target must be active_viewport, got {target!r}"}
            )
        if capture.get("hidden") or capture.get("blocked"):
            view_failures.append(
                {"view": view, "check": "hidden", "message": "window is hidden or blocked; capture is invalid"}
            )
        if capture.get("blank") or capture.get("is_blank"):
            view_failures.append({"view": view, "check": "blank", "message": "capture is blank"})
        integrity = capture.get("integrity")
        if integrity is None:
            checks.append({"view": view, "status": "unknown"})
            failures.append({"view": view, "check": "integrity", "message": "PNG integrity evidence is missing"})
            continue
        if not isinstance(integrity, dict) or integrity.get("status") != "ok":
            view_failures.append({"view": view, "check": "integrity", "message": "PNG integrity check failed"})
        failures.extend(view_failures)
        checks.append({"view": view, "status": "fail" if view_failures else "pass"})
    status = (
        "fail"
        if any(item["status"] == "fail" for item in checks)
        else "unknown"
        if any(item["status"] == "unknown" for item in checks)
        else "pass"
    )
    return {
        "status": status,
        "passed": status == "pass",
        "resolution": resolved_resolution,
        "views": resolved_views,
        "checks": checks,
        "failures": failures,
    }


def export_reference_fit_report(
    object_names: Optional[List[str]] = None,
    spec: Optional[Dict[str, Any]] = None,
    reference: Optional[Dict[str, Any]] = None,
    reference_points: Optional[List[List[float]]] = None,
    model_points: Optional[List[List[float]]] = None,
    landmark_names: Optional[List[str]] = None,
    tolerance: float = 0.05,
    captures: Optional[List[Dict[str, Any]]] = None,
    view_resolution: Optional[List[int]] = None,
    view_names: Optional[List[str]] = None,
) -> dict:
    """Evaluate modeling state, reference alignment, and fixed-view evidence."""
    try:
        import bpy

        if object_names:
            objects, scope_issues = _objects_for_names(bpy, object_names)
        else:
            # Match export_model_state: an omitted scope defaults to the
            # active scene, not every object in bpy.data.objects.
            objects = [obj for obj in (getattr(getattr(bpy.context, "scene", None), "objects", []) or [])]
            scope_issues = []
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to resolve modeling scope")

    if scope_issues:
        return skill_error("Modeling scope contains missing objects", "modeling_scope_missing", issues=scope_issues)
    if len(objects) > _MAX_OBJECTS:
        return skill_error(
            "Modeling scope exceeds object limit",
            "modeling_scope_too_large",
            limit=_MAX_OBJECTS,
        )
    mesh_count = sum(1 for obj in objects if getattr(obj, "type", None) == "MESH")
    if mesh_count > _MAX_MESHES:
        return skill_error(
            "Modeling scope exceeds mesh limit",
            "modeling_scope_too_large",
            limit=_MAX_MESHES,
        )

    try:
        if spec is None:
            spec = {"checks": list(CHECK_NAMES)}
        if not isinstance(spec, dict):
            return skill_error("Invalid model spec", "spec must be a JSON object.")
        evaluation_spec = dict(spec)
        if "view_evidence" not in evaluation_spec:
            if captures is not None or view_resolution is not None or view_names is not None:
                evaluation_spec["view_evidence"] = {
                    "captures": captures,
                    "resolution": view_resolution,
                    "views": view_names,
                }
            else:
                evaluation_spec["view_evidence"] = {"captures": []}
        elif captures is not None or view_resolution is not None or view_names is not None:
            return skill_error(
                "Conflicting view evidence",
                "Pass either spec.view_evidence or top-level captures/view_resolution/view_names, not both.",
            )
        state = _build_model_state(objects)
        alignment = evaluate_reference_alignment(
            state,
            reference=reference,
            reference_points=reference_points,
            model_points=model_points,
            landmark_names=landmark_names,
            tolerance=tolerance,
            bpy=bpy,
        )
        evaluation = evaluate_model_quality(state, evaluation_spec, alignment=alignment)
        message = (
            "Reference-driven modeling checks passed."
            if evaluation["status"] == "pass"
            else f"Reference-driven modeling checks reported {evaluation['status']}."
        )
        return skill_success(
            message,
            state=state,
            spec=evaluation_spec,
            evaluation=evaluation,
            status=evaluation["status"],
            passed=evaluation["passed"],
            partial=state["partial"],
        )
    except (ValueError, TypeError) as exc:
        return skill_error("Invalid reference-fit input", str(exc))
    except Exception as exc:
        return skill_exception(exc, message="Failed to evaluate reference-fit report")


def _safe_image_path(raw: Any) -> Tuple[Optional[str], Optional[dict]]:
    path = str(raw or "").strip()
    if not path:
        return None, skill_error("Missing image path", "Pass a local image path.")
    normalized = path.replace("\\", "/")
    if "://" in path or normalized.startswith("//"):
        return None, skill_error("Unsafe image path", "Use a local filesystem path, not a URL or UNC path.")
    return path, None


def evaluate_fixed_view_evidence(
    captures: Optional[List[Dict[str, Any]]] = None,
    resolution: Optional[List[int]] = None,
    views: Optional[List[str]] = None,
) -> dict:
    """Validate fixed-view review evidence without changing the scene."""
    try:
        result = evaluate_view_evidence(captures, resolution=resolution, views=views)
        return skill_success(
            "Fixed-view evidence evaluated",
            passed=result["passed"],
            status=result["status"],
            evidence=result,
        )
    except (ValueError, TypeError) as exc:
        return skill_error("Invalid fixed-view evidence", str(exc))
    except Exception as exc:
        return skill_exception(exc, message="Failed to evaluate fixed-view evidence")


def inspect_image_integrity(image_path: str) -> dict:
    """Check PNG structural integrity with bounded reads."""
    path, error = _safe_image_path(image_path)
    if error is not None:
        return error
    try:
        target = Path(path)
        # Open non-blocking first and derive every bound from fstat: a blocking
        # open on a POSIX FIFO with no writer would hang Blender's main thread,
        # and a separate stat() would be a TOCTOU race.
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            stat_result = os.fstat(fd)
            if not stat_module.S_ISREG(stat_result.st_mode):
                return skill_error("PNG integrity check failed", "Image is not a regular file.", image_path=path)
            size = stat_result.st_size
            if size > 100_000_000:
                return skill_error(
                    "PNG integrity check failed", "Image exceeds the bounded size limit.", image_path=path
                )
            complete = is_complete_png(stream, size)
            after = os.fstat(fd)
            current = target.stat()
            stable = (
                complete
                and all(
                    getattr(stat_result, field) == getattr(after, field)
                    for field in _FILE_IDENTITY_FIELDS + ("st_ctime_ns",)
                )
                and all(getattr(after, field) == getattr(current, field) for field in _FILE_IDENTITY_FIELDS)
            )
        if not stable:
            return skill_error("PNG integrity check failed", "Image is not a complete PNG.", image_path=path)
        return skill_success("PNG integrity verified", image_path=path, integrity={"status": "ok", "bytes": size})
    except (OSError, ValueError) as exc:
        return skill_error("PNG integrity check failed", str(exc), image_path=path)
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect PNG integrity")


__all__ = [
    "REVIEW_VIEWS",
    "evaluate_fixed_view_evidence",
    "evaluate_model_quality",
    "evaluate_reference_alignment",
    "evaluate_view_evidence",
    "export_reference_fit_report",
    "inspect_image_integrity",
]
