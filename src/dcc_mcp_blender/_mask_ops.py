"""Deterministic 2D mask, spline, feather, parenting, and animation operations.

All operations target explicit ``mask_name``, ``layer_name``, ``spline_index``,
and ``point_index`` identifiers rather than relying on active UI selection.
Operator-backed actions (feather contour vertices and spline shape keys) use a
scoped ``IMAGE_EDITOR`` ``temp_override`` in ``MASK`` mode and restore the area
state before returning.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Sequence, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

MASK_BLEND_MODES = frozenset(
    {"MERGE_ADD", "MERGE_SUBTRACT", "ADD", "SUBTRACT", "LIGHTEN", "DARKEN", "MUL", "REPLACE", "DIFFERENCE"}
)
MASK_FALLOFFS = frozenset({"SMOOTH", "SPHERE", "ROOT", "INVERSE_SQUARE", "SHARP", "LINEAR"})
MASK_FILL_SOLVERS = frozenset({"SWEEP_LINE", "CDT"})
MASK_HANDLE_TYPES = frozenset({"AUTO", "VECTOR", "ALIGNED", "ALIGNED_DOUBLESIDE", "FREE"})
MASK_OFFSET_MODES = frozenset({"EVEN", "SMOOTH"})
MASK_WEIGHT_INTERPOLATIONS = frozenset({"LINEAR", "EASE"})
MASK_PARENT_TYPES = frozenset({"POINT_TRACK", "PLANE_TRACK"})


def _fail(code: str, message: str, **details: Any) -> Dict[str, Any]:
    return skill_error(message, error=code, code=code, **details)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_xy(value: Any, name: str = "co") -> Tuple[Optional[Tuple[float, float]], Optional[Dict[str, Any]]]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None, _fail("INVALID_COORDINATE", "{} must be a 2-element [x, y] list".format(name))
    x, y = value[0], value[1]
    if not _is_finite_number(x) or not _is_finite_number(y):
        return None, _fail("INVALID_COORDINATE", "{} values must be finite numbers".format(name))
    return (float(x), float(y)), None


def _mask_by_name(bpy: Any, mask_name: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    if not isinstance(mask_name, str) or not mask_name.strip():
        return None, _fail("INVALID_MASK_NAME", "mask_name must be a non-empty string")
    mask = bpy.data.masks.get(mask_name)
    if mask is None:
        return None, _fail("MASK_NOT_FOUND", "Unknown mask: {}".format(mask_name), mask_name=mask_name)
    return mask, None


def _layer_by_name(mask: Any, layer_name: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    if not isinstance(layer_name, str) or not layer_name.strip():
        return None, _fail("INVALID_LAYER_NAME", "layer_name must be a non-empty string")
    layer = mask.layers.get(layer_name)
    if layer is None:
        return None, _fail(
            "MASK_LAYER_NOT_FOUND",
            "Unknown mask layer '{}' on mask '{}'".format(layer_name, mask.name),
            mask_name=mask.name,
            layer_name=layer_name,
        )
    return layer, None


def _spline_by_index(layer: Any, spline_index: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    if not _is_strict_int(spline_index):
        return None, _fail("INVALID_SPLINE_INDEX", "spline_index must be an integer")
    idx = int(spline_index)
    if idx < 0 or idx >= len(layer.splines):
        return None, _fail(
            "SPLINE_NOT_FOUND",
            "spline_index {} out of range (0..{})".format(idx, max(0, len(layer.splines) - 1)),
            spline_index=idx,
            spline_count=len(layer.splines),
        )
    return layer.splines[idx], None


def _point_by_index(spline: Any, point_index: Any) -> Tuple[Optional[Any], Optional[Dict[str, Any]]]:
    if not _is_strict_int(point_index):
        return None, _fail("INVALID_POINT_INDEX", "point_index must be an integer")
    idx = int(point_index)
    if idx < 0 or idx >= len(spline.points):
        return None, _fail(
            "POINT_NOT_FOUND",
            "point_index {} out of range (0..{})".format(idx, max(0, len(spline.points) - 1)),
            point_index=idx,
            point_count=len(spline.points),
        )
    return spline.points[idx], None


def _iter_action_fcurves(action: Any) -> List[Any]:
    """Return F-curves across Blender 4.x legacy actions and 5.x slotted actions."""
    fcurves = getattr(action, "fcurves", None)
    if fcurves is not None:
        return list(fcurves)
    result: List[Any] = []
    for layer in getattr(action, "layers", ()):
        for strip in getattr(layer, "strips", ()):
            for bag in getattr(strip, "channelbags", ()):
                result.extend(getattr(bag, "fcurves", ()))
    return result


def _parent_summary(parent: Any) -> Optional[Dict[str, Any]]:
    if parent is None:
        return None
    target_id = getattr(parent, "id", None)
    parent_name = str(getattr(parent, "parent", "") or "")
    sub_parent = str(getattr(parent, "sub_parent", "") or "")
    if target_id is None and not parent_name and not sub_parent:
        return None
    return {
        "id_type": str(getattr(parent, "id_type", "")),
        "id_name": target_id.name if target_id is not None else None,
        "parent": parent_name,
        "sub_parent": sub_parent,
        "type": str(getattr(parent, "type", "")),
    }


def _point_summary(index: int, point: Any) -> Dict[str, Any]:
    co = getattr(point, "co", (0.0, 0.0))
    hl = getattr(point, "handle_left", (0.0, 0.0))
    hr = getattr(point, "handle_right", (0.0, 0.0))
    feathers = [
        {"u": round(float(fp.u), 6), "weight": round(float(fp.weight), 6)}
        for fp in getattr(point, "feather_points", ())
    ]
    return {
        "index": index,
        "co": [round(float(co[0]), 6), round(float(co[1]), 6)],
        "handle_type": str(getattr(point, "handle_type", "")),
        "handle_left": [round(float(hl[0]), 6), round(float(hl[1]), 6)],
        "handle_right": [round(float(hr[0]), 6), round(float(hr[1]), 6)],
        "handle_left_type": str(getattr(point, "handle_left_type", "")),
        "handle_right_type": str(getattr(point, "handle_right_type", "")),
        "weight": round(float(getattr(point, "weight", 1.0)), 6),
        "feather_points": feathers,
        "feather_count": len(feathers),
        "parent": _parent_summary(getattr(point, "parent", None)),
    }


def _spline_summary(index: int, spline: Any, *, include_points: bool = True) -> Dict[str, Any]:
    pts = list(getattr(spline, "points", ()))
    parented_count = sum(1 for pt in pts if _parent_summary(getattr(pt, "parent", None)) is not None)
    feather_count = sum(len(getattr(pt, "feather_points", ())) for pt in pts)
    data: Dict[str, Any] = {
        "index": index,
        "use_cyclic": bool(getattr(spline, "use_cyclic", False)),
        "use_fill": bool(getattr(spline, "use_fill", False)),
        "use_self_intersection_check": bool(getattr(spline, "use_self_intersection_check", False)),
        "offset_mode": str(getattr(spline, "offset_mode", "")),
        "weight_interpolation": str(getattr(spline, "weight_interpolation", "")),
        "point_count": len(pts),
        "parented_point_count": parented_count,
        "feather_point_count": feather_count,
    }
    if include_points:
        data["points"] = [_point_summary(i, pt) for i, pt in enumerate(pts)]
    return data


def _layer_summary(layer: Any, *, include_points: bool = True) -> Dict[str, Any]:
    splines = list(getattr(layer, "splines", ()))
    total_points = sum(len(getattr(s, "points", ())) for s in splines)
    return {
        "name": layer.name,
        "alpha": round(float(getattr(layer, "alpha", 1.0)), 6),
        "blend": str(getattr(layer, "blend", "MERGE_ADD")),
        "falloff": str(getattr(layer, "falloff", "SMOOTH")),
        "fill_solver": str(getattr(layer, "fill_solver", "")),
        "invert": bool(getattr(layer, "invert", False)),
        "hide": bool(getattr(layer, "hide", False)),
        "hide_render": bool(getattr(layer, "hide_render", False)),
        "hide_select": bool(getattr(layer, "hide_select", False)),
        "use_fill_holes": bool(getattr(layer, "use_fill_holes", False)),
        "use_fill_overlap": bool(getattr(layer, "use_fill_overlap", False)),
        "spline_count": len(splines),
        "point_count": total_points,
        "splines": [_spline_summary(i, s, include_points=include_points) for i, s in enumerate(splines)],
    }


def _mask_animation_summary(mask: Any) -> Dict[str, Any]:
    anim = getattr(mask, "animation_data", None)
    action = getattr(anim, "action", None) if anim is not None else None
    if action is None:
        return {"has_animation": False, "action_name": None, "fcurve_count": 0, "keyframe_count": 0}
    fcurves = _iter_action_fcurves(action)
    keyframe_count = sum(len(getattr(fc, "keyframe_points", ())) for fc in fcurves)
    return {
        "has_animation": True,
        "action_name": action.name,
        "fcurve_count": len(fcurves),
        "keyframe_count": keyframe_count,
    }


def _mask_summary(mask: Any, *, include_points: bool = True) -> Dict[str, Any]:
    layers = list(getattr(mask, "layers", ()))
    spline_count = sum(len(getattr(layer, "splines", ())) for layer in layers)
    point_count = sum(len(getattr(s, "points", ())) for layer in layers for s in getattr(layer, "splines", ()))
    return {
        "name": mask.name,
        "frame_start": int(getattr(mask, "frame_start", 1)),
        "frame_end": int(getattr(mask, "frame_end", 250)),
        "layer_count": len(layers),
        "spline_count": spline_count,
        "point_count": point_count,
        "animation": _mask_animation_summary(mask),
        "layers": [_layer_summary(layer, include_points=include_points) for layer in layers],
    }


@contextmanager
def _mask_editor_context(bpy: Any, mask: Any, layer: Optional[Any] = None, spline: Optional[Any] = None):
    """Temporarily ensure an ``IMAGE_EDITOR`` area in ``MASK`` mode."""
    window = getattr(bpy.context, "window", None)
    if window is None or getattr(window, "screen", None) is None or not window.screen.areas:
        raise RuntimeError("No Blender window/screen area is available for IMAGE_EDITOR mask operator context")
    screen = window.screen
    area = next((a for a in screen.areas if a.type == "IMAGE_EDITOR"), screen.areas[0])
    old_type = area.type
    old_mask = None
    old_mode = None
    if layer is not None:
        for idx, candidate in enumerate(mask.layers):
            if candidate == layer:
                mask.active_layer_index = idx
                candidate.select = True
            else:
                candidate.select = False
        if spline is not None and hasattr(layer.splines, "active"):
            layer.splines.active = spline
    if old_type != "IMAGE_EDITOR":
        area.type = "IMAGE_EDITOR"
    try:
        space = area.spaces.active
        old_mask = getattr(space, "mask", None)
        old_mode = getattr(space, "mode", None)
        space.mask = mask
        if hasattr(space, "mode"):
            space.mode = "MASK"
        region = next((r for r in area.regions if r.type == "WINDOW"), area.regions[-1])
        with bpy.context.temp_override(window=window, screen=screen, area=area, region=region, space_data=space):
            yield space
    finally:
        try:
            space = area.spaces.active
            if hasattr(space, "mode") and old_mode is not None:
                space.mode = old_mode
            if hasattr(space, "mask"):
                space.mask = old_mask
        except Exception:
            pass
        if area.type != old_type:
            area.type = old_type


def _view2d_ready(region: Any) -> bool:
    view2d = getattr(region, "view2d", None)
    if view2d is None:
        return False
    try:
        vx, vy = view2d.region_to_view(0, 0)
        return math.isfinite(float(vx)) and math.isfinite(float(vy))
    except Exception:
        return False


def create_mask(
    name: str,
    frame_start: Optional[int] = None,
    frame_end: Optional[int] = None,
) -> Dict[str, Any]:
    """Create an explicitly named 2D mask datablock."""
    try:
        if not isinstance(name, str) or not name.strip():
            return _fail("INVALID_MASK_NAME", "name must be a non-empty string")
        if frame_start is not None and not _is_strict_int(frame_start):
            return _fail("INVALID_FRAME_RANGE", "frame_start must be an integer")
        if frame_end is not None and not _is_strict_int(frame_end):
            return _fail("INVALID_FRAME_RANGE", "frame_end must be an integer")
        if frame_start is not None and frame_end is not None and int(frame_start) > int(frame_end):
            return _fail("INVALID_FRAME_RANGE", "frame_start must be <= frame_end")

        import bpy

        if name in bpy.data.masks:
            return _fail("MASK_EXISTS", "Mask '{}' already exists".format(name), mask_name=name)
        mask = bpy.data.masks.new(name=name)
        if frame_start is not None:
            mask.frame_start = int(frame_start)
        if frame_end is not None:
            mask.frame_end = int(frame_end)
        return skill_success("Created mask '{}'".format(mask.name), mask=_mask_summary(mask, include_points=False))
    except Exception as exc:
        return skill_exception(exc, message="Failed to create mask")


def list_masks() -> Dict[str, Any]:
    """Read-only inventory of all masks in the current Blender session."""
    try:
        import bpy

        masks = []
        for mask in sorted(bpy.data.masks, key=lambda m: m.name):
            layers = list(getattr(mask, "layers", ()))
            masks.append(
                {
                    "name": mask.name,
                    "frame_start": int(getattr(mask, "frame_start", 1)),
                    "frame_end": int(getattr(mask, "frame_end", 250)),
                    "layer_count": len(layers),
                    "spline_count": sum(len(getattr(layer, "splines", ())) for layer in layers),
                    "point_count": sum(
                        len(getattr(s, "points", ())) for layer in layers for s in getattr(layer, "splines", ())
                    ),
                    "animation": _mask_animation_summary(mask),
                }
            )
        return skill_success("Found {} mask(s)".format(len(masks)), count=len(masks), masks=masks)
    except Exception as exc:
        return skill_exception(exc, message="Failed to list masks")


def inspect_mask(mask_name: str, include_points: bool = True) -> Dict[str, Any]:
    """Read-only summary of a mask, its layers, splines, feathering, parents, and animation."""
    try:
        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        return skill_success(
            "Inspected mask '{}'".format(mask.name),
            mask=_mask_summary(mask, include_points=bool(include_points)),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect mask")


def remove_mask(mask_name: str) -> Dict[str, Any]:
    """Delete an explicit mask datablock."""
    try:
        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        bpy.data.masks.remove(mask)
        return skill_success("Removed mask '{}'".format(mask_name), mask_name=mask_name, removed=True)
    except Exception as exc:
        return skill_exception(exc, message="Failed to remove mask")


def _validate_layer_kwargs(
    alpha: Optional[float],
    blend: Optional[str],
    falloff: Optional[str],
    fill_solver: Optional[str],
    invert: Optional[bool],
    hide: Optional[bool],
    hide_render: Optional[bool],
    use_fill_holes: Optional[bool],
    use_fill_overlap: Optional[bool],
) -> Optional[Dict[str, Any]]:
    if alpha is not None and (not _is_finite_number(alpha) or float(alpha) < 0.0 or float(alpha) > 1.0):
        return _fail("INVALID_ALPHA", "alpha must be a finite number in [0, 1]")
    if blend is not None and blend not in MASK_BLEND_MODES:
        return _fail("INVALID_BLEND", "Unsupported blend mode: {}".format(blend))
    if falloff is not None and falloff not in MASK_FALLOFFS:
        return _fail("INVALID_FALLOFF", "Unsupported falloff: {}".format(falloff))
    if fill_solver is not None and fill_solver not in MASK_FILL_SOLVERS:
        return _fail("INVALID_FILL_SOLVER", "Unsupported fill_solver: {}".format(fill_solver))
    for name, val in (
        ("invert", invert),
        ("hide", hide),
        ("hide_render", hide_render),
        ("use_fill_holes", use_fill_holes),
        ("use_fill_overlap", use_fill_overlap),
    ):
        if val is not None and not isinstance(val, bool):
            return _fail("INVALID_FLAG", "{} must be a boolean".format(name))
    return None


def create_mask_layer(
    mask_name: str,
    layer_name: str,
    alpha: float = 1.0,
    blend: str = "MERGE_ADD",
    falloff: str = "SMOOTH",
    fill_solver: Optional[str] = None,
    invert: bool = False,
    hide: bool = False,
    hide_render: bool = False,
    use_fill_holes: bool = False,
    use_fill_overlap: bool = False,
) -> Dict[str, Any]:
    """Add an explicitly named layer to a mask."""
    try:
        if not isinstance(layer_name, str) or not layer_name.strip():
            return _fail("INVALID_LAYER_NAME", "layer_name must be a non-empty string")
        val_err = _validate_layer_kwargs(
            alpha, blend, falloff, fill_solver, invert, hide, hide_render, use_fill_holes, use_fill_overlap
        )
        if val_err is not None:
            return val_err

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        if layer_name in mask.layers:
            return _fail("MASK_LAYER_EXISTS", "Mask layer '{}' already exists on '{}'".format(layer_name, mask.name))
        layer = mask.layers.new(name=layer_name)
        layer.alpha = float(alpha)
        layer.blend = blend
        layer.falloff = falloff
        if fill_solver is not None and hasattr(layer, "fill_solver"):
            layer.fill_solver = fill_solver
        layer.invert = invert
        layer.hide = hide
        layer.hide_render = hide_render
        if hasattr(layer, "use_fill_holes"):
            layer.use_fill_holes = use_fill_holes
        if hasattr(layer, "use_fill_overlap"):
            layer.use_fill_overlap = use_fill_overlap
        return skill_success(
            "Created mask layer '{}:{}'".format(mask.name, layer.name),
            mask_name=mask.name,
            layer=_layer_summary(layer, include_points=False),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create mask layer")


def update_mask_layer(
    mask_name: str,
    layer_name: str,
    alpha: Optional[float] = None,
    blend: Optional[str] = None,
    falloff: Optional[str] = None,
    fill_solver: Optional[str] = None,
    invert: Optional[bool] = None,
    hide: Optional[bool] = None,
    hide_render: Optional[bool] = None,
    use_fill_holes: Optional[bool] = None,
    use_fill_overlap: Optional[bool] = None,
) -> Dict[str, Any]:
    """Update properties of an existing mask layer."""
    try:
        val_err = _validate_layer_kwargs(
            alpha, blend, falloff, fill_solver, invert, hide, hide_render, use_fill_holes, use_fill_overlap
        )
        if val_err is not None:
            return val_err

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer, l_err = _layer_by_name(mask, layer_name)
        if l_err is not None:
            return l_err
        if alpha is not None:
            layer.alpha = float(alpha)
        if blend is not None:
            layer.blend = blend
        if falloff is not None:
            layer.falloff = falloff
        if fill_solver is not None and hasattr(layer, "fill_solver"):
            layer.fill_solver = fill_solver
        if invert is not None:
            layer.invert = invert
        if hide is not None:
            layer.hide = hide
        if hide_render is not None:
            layer.hide_render = hide_render
        if use_fill_holes is not None and hasattr(layer, "use_fill_holes"):
            layer.use_fill_holes = use_fill_holes
        if use_fill_overlap is not None and hasattr(layer, "use_fill_overlap"):
            layer.use_fill_overlap = use_fill_overlap
        return skill_success(
            "Updated mask layer '{}:{}'".format(mask.name, layer.name),
            mask_name=mask.name,
            layer=_layer_summary(layer, include_points=False),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to update mask layer")


def remove_mask_layer(mask_name: str, layer_name: str) -> Dict[str, Any]:
    """Remove a named layer from a mask."""
    try:
        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer, l_err = _layer_by_name(mask, layer_name)
        if l_err is not None:
            return l_err
        mask.layers.remove(layer)
        return skill_success(
            "Removed mask layer '{}:{}'".format(mask.name, layer_name),
            mask_name=mask.name,
            layer_name=layer_name,
            removed=True,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to remove mask layer")


def create_mask_spline(
    mask_name: str,
    layer_name: str,
    points: Sequence[Dict[str, Any]],
    use_cyclic: bool = True,
    use_fill: bool = True,
    offset_mode: Optional[str] = None,
    weight_interpolation: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a 2D mask spline from explicit control point dictionaries."""
    try:
        if not isinstance(points, (list, tuple)) or len(points) < 2:
            return _fail("INVALID_POINTS", "points must be a list of at least 2 point objects")
        if offset_mode is not None and offset_mode not in MASK_OFFSET_MODES:
            return _fail("INVALID_OFFSET_MODE", "Unsupported offset_mode: {}".format(offset_mode))
        if weight_interpolation is not None and weight_interpolation not in MASK_WEIGHT_INTERPOLATIONS:
            return _fail("INVALID_WEIGHT_INTERPOLATION", "Unsupported weight_interpolation")

        parsed: List[Dict[str, Any]] = []
        for idx, spec in enumerate(points):
            if not isinstance(spec, dict) or "co" not in spec:
                return _fail("INVALID_POINTS", "Point {} must be an object with 'co'".format(idx))
            xy, xy_err = _validate_xy(spec["co"], "points[{}].co".format(idx))
            if xy_err is not None:
                return xy_err
            entry: Dict[str, Any] = {"co": xy}
            if "handle_type" in spec:
                if spec["handle_type"] not in MASK_HANDLE_TYPES:
                    return _fail("INVALID_HANDLE_TYPE", "Unsupported handle_type at point {}".format(idx))
                entry["handle_type"] = spec["handle_type"]
            if "handle_left" in spec:
                hl, hl_err = _validate_xy(spec["handle_left"], "points[{}].handle_left".format(idx))
                if hl_err is not None:
                    return hl_err
                entry["handle_left"] = hl
            if "handle_right" in spec:
                hr, hr_err = _validate_xy(spec["handle_right"], "points[{}].handle_right".format(idx))
                if hr_err is not None:
                    return hr_err
                entry["handle_right"] = hr
            if "weight" in spec:
                w = spec["weight"]
                if not _is_finite_number(w) or float(w) < 0.0 or float(w) > 1.0:
                    return _fail("INVALID_WEIGHT", "weight at point {} must be in [0, 1]".format(idx))
                entry["weight"] = float(w)
            parsed.append(entry)

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer, l_err = _layer_by_name(mask, layer_name)
        if l_err is not None:
            return l_err

        spline = layer.splines.new()
        spline_index = len(layer.splines) - 1
        spline.use_cyclic = bool(use_cyclic)
        spline.use_fill = bool(use_fill)
        if offset_mode is not None and hasattr(spline, "offset_mode"):
            spline.offset_mode = offset_mode
        if weight_interpolation is not None and hasattr(spline, "weight_interpolation"):
            spline.weight_interpolation = weight_interpolation

        # A freshly created spline already owns 1 default point; add N-1 more.
        existing = len(spline.points)
        if len(parsed) > existing:
            spline.points.add(len(parsed) - existing)
        for idx, spec in enumerate(parsed):
            pt = spline.points[idx]
            pt.co = spec["co"]
            if "handle_type" in spec:
                pt.handle_type = spec["handle_type"]
            if "handle_left" in spec:
                pt.handle_left = spec["handle_left"]
            if "handle_right" in spec:
                pt.handle_right = spec["handle_right"]
            if "weight" in spec:
                pt.weight = spec["weight"]

        return skill_success(
            "Created mask spline {} on '{}:{}' with {} point(s)".format(
                spline_index, mask.name, layer.name, len(parsed)
            ),
            mask_name=mask.name,
            layer_name=layer.name,
            spline=_spline_summary(spline_index, spline, include_points=True),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create mask spline")


def update_mask_spline_point(
    mask_name: str,
    layer_name: str,
    spline_index: int,
    point_index: int,
    co: Optional[Sequence[float]] = None,
    handle_type: Optional[str] = None,
    handle_left: Optional[Sequence[float]] = None,
    handle_right: Optional[Sequence[float]] = None,
    handle_left_type: Optional[str] = None,
    handle_right_type: Optional[str] = None,
    weight: Optional[float] = None,
) -> Dict[str, Any]:
    """Edit coordinates, handles, handle types, or feather weight of a mask spline point."""
    try:
        xy = None
        if co is not None:
            xy, xy_err = _validate_xy(co, "co")
            if xy_err is not None:
                return xy_err
        hl = None
        if handle_left is not None:
            hl, hl_err = _validate_xy(handle_left, "handle_left")
            if hl_err is not None:
                return hl_err
        hr = None
        if handle_right is not None:
            hr, hr_err = _validate_xy(handle_right, "handle_right")
            if hr_err is not None:
                return hr_err
        for name, val in (
            ("handle_type", handle_type),
            ("handle_left_type", handle_left_type),
            ("handle_right_type", handle_right_type),
        ):
            if val is not None and val not in MASK_HANDLE_TYPES:
                return _fail("INVALID_HANDLE_TYPE", "Unsupported {}: {}".format(name, val))
        if weight is not None and (not _is_finite_number(weight) or float(weight) < 0.0 or float(weight) > 1.0):
            return _fail("INVALID_WEIGHT", "weight must be a finite number in [0, 1]")

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer, l_err = _layer_by_name(mask, layer_name)
        if l_err is not None:
            return l_err
        spline, s_err = _spline_by_index(layer, spline_index)
        if s_err is not None:
            return s_err
        point, p_err = _point_by_index(spline, point_index)
        if p_err is not None:
            return p_err

        if xy is not None:
            point.co = xy
        if handle_type is not None:
            point.handle_type = handle_type
        if hl is not None:
            point.handle_left = hl
        if hr is not None:
            point.handle_right = hr
        if handle_left_type is not None:
            point.handle_left_type = handle_left_type
        if handle_right_type is not None:
            point.handle_right_type = handle_right_type
        if weight is not None:
            point.weight = float(weight)

        return skill_success(
            "Updated mask point {} on '{}:{}:{}'".format(point_index, mask.name, layer.name, spline_index),
            mask_name=mask.name,
            layer_name=layer.name,
            spline_index=int(spline_index),
            point=_point_summary(int(point_index), point),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to update mask spline point")


def set_mask_feather(
    mask_name: str,
    layer_name: str,
    spline_index: int,
    point_index: int,
    weight: Optional[float] = None,
    add_feather_point: Optional[Sequence[float]] = None,
    clear_feather: bool = False,
) -> Dict[str, Any]:
    """Configure feather weight or contour feather vertices on a mask spline point."""
    try:
        if weight is not None and (not _is_finite_number(weight) or float(weight) < 0.0 or float(weight) > 1.0):
            return _fail("INVALID_WEIGHT", "weight must be a finite number in [0, 1]")
        fp_xy = None
        if add_feather_point is not None:
            fp_xy, fp_err = _validate_xy(add_feather_point, "add_feather_point")
            if fp_err is not None:
                return fp_err
        if not isinstance(clear_feather, bool):
            return _fail("INVALID_FLAG", "clear_feather must be a boolean")

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer, l_err = _layer_by_name(mask, layer_name)
        if l_err is not None:
            return l_err
        spline, s_err = _spline_by_index(layer, spline_index)
        if s_err is not None:
            return s_err
        point, p_err = _point_by_index(spline, point_index)
        if p_err is not None:
            return p_err

        if fp_xy is not None:
            with _mask_editor_context(bpy, mask, layer, spline):
                if not _view2d_ready(getattr(bpy.context, "region", None)):
                    return _fail(
                        "FEATHER_VIEW_UNAVAILABLE",
                        "Adding feather contour vertices requires an initialized IMAGE_EDITOR view2d "
                        "(unavailable in headless background mode on the default screen)",
                    )
                before_total = sum(len(getattr(pt, "feather_points", ())) for pt in spline.points)
                add_res = bpy.ops.mask.add_feather_vertex(location=fp_xy)
                after_total = sum(len(getattr(pt, "feather_points", ())) for pt in spline.points)
            if "FINISHED" not in add_res or after_total <= before_total:
                return _fail(
                    "MASK_OPERATOR_FAILED",
                    "bpy.ops.mask.add_feather_vertex failed to add a feather vertex",
                    operator_result=sorted(str(r) for r in add_res),
                    feather_points_before=before_total,
                    feather_points_after=after_total,
                )

        if clear_feather:
            saved_pt_sel = [bool(getattr(pt, "select_control_point", False)) for pt in spline.points]
            try:
                for pt in spline.points:
                    pt.select_control_point = pt == point
                with _mask_editor_context(bpy, mask, layer, spline):
                    clear_res = bpy.ops.mask.feather_weight_clear()
            finally:
                for pt, was_sel in zip(spline.points, saved_pt_sel):
                    pt.select_control_point = was_sel
            if "FINISHED" not in clear_res:
                return _fail(
                    "MASK_OPERATOR_FAILED",
                    "bpy.ops.mask.feather_weight_clear did not finish",
                    operator_result=sorted(str(r) for r in clear_res),
                )

        if weight is not None:
            point.weight = float(weight)

        return skill_success(
            "Updated feather on '{}:{}:{}[{}]'".format(mask.name, layer.name, spline_index, point_index),
            mask_name=mask.name,
            layer_name=layer.name,
            spline_index=int(spline_index),
            point=_point_summary(int(point_index), point),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to set mask feather")


def set_mask_parent(
    mask_name: str,
    layer_name: str,
    spline_index: int,
    point_index: Optional[int] = None,
    clip_name: Optional[str] = None,
    tracking_object: Optional[str] = None,
    track_name: Optional[str] = None,
    parent_type: str = "POINT_TRACK",
    clear: bool = False,
) -> Dict[str, Any]:
    """Parent a mask spline point (or whole spline) to a movie clip track, or clear parenting."""
    try:
        if not isinstance(clear, bool):
            return _fail("INVALID_FLAG", "clear must be a boolean")
        if not clear:
            if parent_type not in MASK_PARENT_TYPES:
                return _fail("INVALID_PARENT_TYPE", "Unsupported parent_type: {}".format(parent_type))
            if not isinstance(clip_name, str) or not clip_name.strip():
                return _fail("INVALID_CLIP_NAME", "clip_name is required when parenting a mask")
            if not isinstance(track_name, str) or not track_name.strip():
                return _fail("INVALID_TRACK_NAME", "track_name is required when parenting a mask")

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer, l_err = _layer_by_name(mask, layer_name)
        if l_err is not None:
            return l_err
        spline, s_err = _spline_by_index(layer, spline_index)
        if s_err is not None:
            return s_err

        if point_index is not None:
            target_pt, p_err = _point_by_index(spline, point_index)
            if p_err is not None:
                return p_err
            targets = [(int(point_index), target_pt)]
        else:
            targets = list(enumerate(spline.points))

        if clear:
            for _, pt in targets:
                pt.parent.id = None
                pt.parent.parent = ""
                pt.parent.sub_parent = ""
            return skill_success(
                "Cleared parenting on {} point(s) of '{}:{}:{}'".format(
                    len(targets), mask.name, layer.name, spline_index
                ),
                mask_name=mask.name,
                layer_name=layer.name,
                spline_index=int(spline_index),
                updated_points=len(targets),
                cleared=True,
            )

        clip = bpy.data.movieclips.get(clip_name)
        if clip is None:
            return _fail("CLIP_NOT_FOUND", "Unknown movie clip: {}".format(clip_name), clip_name=clip_name)

        obj = None
        if tracking_object:
            obj = next((o for o in clip.tracking.objects if o.name == tracking_object), None)
        else:
            obj = next((o for o in clip.tracking.objects if getattr(o, "is_camera", False)), None)
            if obj is None and len(clip.tracking.objects) > 0:
                obj = clip.tracking.objects[0]
        if obj is None:
            return _fail("TRACKING_OBJECT_NOT_FOUND", "Unknown tracking object: {}".format(tracking_object))

        if parent_type == "POINT_TRACK":
            if track_name not in obj.tracks:
                return _fail("TRACK_NOT_FOUND", "Unknown point track: {}".format(track_name), track_name=track_name)
        else:
            plane_tracks = getattr(obj, "plane_tracks", ())
            if not any(pt.name == track_name for pt in plane_tracks):
                return _fail("TRACK_NOT_FOUND", "Unknown plane track: {}".format(track_name), track_name=track_name)

        for _, pt in targets:
            pt.parent.id_type = "MOVIECLIP"
            pt.parent.id = clip
            pt.parent.parent = obj.name
            pt.parent.sub_parent = track_name
            pt.parent.type = parent_type

        return skill_success(
            "Parented {} point(s) of '{}:{}:{}' to '{}:{}:{}'".format(
                len(targets), mask.name, layer.name, spline_index, clip.name, obj.name, track_name
            ),
            mask_name=mask.name,
            layer_name=layer.name,
            spline_index=int(spline_index),
            updated_points=len(targets),
            parent={
                "id_type": "MOVIECLIP",
                "id_name": clip.name,
                "parent": obj.name,
                "sub_parent": track_name,
                "type": parent_type,
            },
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to set mask parent")


def keyframe_mask(
    mask_name: str,
    frame: int,
    layer_name: Optional[str] = None,
    alpha: Optional[float] = None,
    shape_key: bool = False,
    spline_index: Optional[int] = None,
) -> Dict[str, Any]:
    """Insert a mask layer alpha keyframe and/or spline shape keyframe at ``frame``."""
    try:
        if not _is_strict_int(frame):
            return _fail("INVALID_FRAME", "frame must be an integer")
        if alpha is not None and (not _is_finite_number(alpha) or float(alpha) < 0.0 or float(alpha) > 1.0):
            return _fail("INVALID_ALPHA", "alpha must be a finite number in [0, 1]")
        if not isinstance(shape_key, bool):
            return _fail("INVALID_FLAG", "shape_key must be a boolean")
        if spline_index is not None and not _is_strict_int(spline_index):
            return _fail("INVALID_SPLINE_INDEX", "spline_index must be an integer")
        if alpha is None and not shape_key:
            return _fail("NOTHING_TO_KEYFRAME", "Specify alpha and/or set shape_key=True")

        import bpy

        mask, err = _mask_by_name(bpy, mask_name)
        if err is not None:
            return err
        layer = None
        if layer_name is not None:
            layer, l_err = _layer_by_name(mask, layer_name)
            if l_err is not None:
                return l_err
        elif len(mask.layers) > 0:
            layer = mask.layers[0]
        else:
            return _fail("MASK_LAYER_NOT_FOUND", "Mask '{}' has no layers to keyframe".format(mask.name))

        target_indices: List[int] = []
        active_spline = None
        if shape_key:
            if len(layer.splines) == 0:
                return _fail("SPLINE_NOT_FOUND", "Layer '{}' has no spline for shape keyframe".format(layer.name))
            if spline_index is not None:
                target_spline, s_err = _spline_by_index(layer, spline_index)
                if s_err is not None:
                    return s_err
                target_indices = [int(spline_index)]
                active_spline = target_spline
            else:
                target_indices = list(range(len(layer.splines)))
                active_spline = layer.splines[0]

        f = int(frame)
        inserted_alpha = False
        inserted_shape_key = False
        scene = bpy.context.scene
        saved_frame = int(getattr(scene, "frame_current", f))
        try:
            scene.frame_set(f)

            if alpha is not None:
                layer.alpha = float(alpha)
                layer.keyframe_insert(data_path="alpha", frame=f)
                inserted_alpha = True

            if shape_key:
                saved_active = getattr(layer.splines, "active", None)
                saved_sel_by_spline = [
                    [bool(getattr(pt, "select_control_point", False)) for pt in sp.points] for sp in layer.splines
                ]
                try:
                    target_index_set = set(target_indices)
                    for sp_idx, sp in enumerate(layer.splines):
                        selected = sp_idx in target_index_set
                        for pt in sp.points:
                            pt.select_control_point = selected
                    with _mask_editor_context(bpy, mask, layer, active_spline):
                        res = bpy.ops.mask.shape_key_insert()
                finally:
                    for sp, saved_sel in zip(layer.splines, saved_sel_by_spline):
                        for pt, was_sel in zip(sp.points, saved_sel):
                            pt.select_control_point = was_sel
                    if hasattr(layer.splines, "active"):
                        layer.splines.active = saved_active
                if "FINISHED" not in res:
                    return _fail(
                        "MASK_OPERATOR_FAILED",
                        "bpy.ops.mask.shape_key_insert did not finish",
                        operator_result=sorted(str(r) for r in res),
                    )
                inserted_shape_key = True
        finally:
            scene.frame_set(saved_frame)

        return skill_success(
            "Keyframed mask '{}:{}' at frame {}".format(mask.name, layer.name, f),
            mask_name=mask.name,
            layer_name=layer.name,
            frame=f,
            inserted_alpha=inserted_alpha,
            inserted_shape_key=inserted_shape_key,
            keyframed_spline_count=len(target_indices),
            animation=_mask_animation_summary(mask),
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to keyframe mask")
