"""Typed curve, text, metaball, and volume operations for Blender.

The host API is imported only inside each operation. All tools use data APIs,
preserve selection and frame state, and report native readback with object
summaries and data-block ownership.
"""

from __future__ import annotations

import math
from itertools import islice
from numbers import Real
from typing import Any

from dcc_mcp_core.skills_helper import skill_error, skill_exception, skill_success

from dcc_mcp_blender._postcondition import apply_readback

_MAX_COORD = 1_000_000.0
_MAX_NAME = 63
_MAX_SPLINES = 256
_MAX_BEZIER_POINTS = 2048
_MAX_POLY_OR_NURBS_POINTS = 4096
_MAX_ELEMENTS = 256
_MAX_GRIDS = 64
_MAX_TEXT_LENGTH = 4096
_MAX_FILEPATH = 1024
_TILT_LIMIT = 376.99111843077515
_CURVE_SPLINE_TYPES = ("BEZIER", "NURBS", "POLY")
_HANDLE_TYPES = ("FREE", "VECTOR", "ALIGNED", "AUTO")
_FILL_MODES_2D = ("NONE", "BACK", "FRONT", "BOTH")
_FILL_MODES_3D = ("FULL", "BACK", "FRONT", "HALF")
_BEVEL_MODES = ("ROUND", "OBJECT", "PROFILE")
_TWIST_MODES = ("MINIMUM", "TANGENT", "Z_UP")
_INTERPOLATIONS = ("LINEAR", "CARDINAL", "BSPLINE", "EASE")
_ALIGN_X = ("LEFT", "CENTER", "RIGHT", "JUSTIFY", "FLUSH")
_ALIGN_Y = ("TOP", "TOP_BASELINE", "CENTER", "BOTTOM_BASELINE", "BOTTOM")
_META_TYPES = ("BALL", "CAPSULE", "PLANE", "ELLIPSOID", "CUBE")
_META_UPDATE = ("UPDATE_ALWAYS", "HALFRES", "FAST", "NEVER")
_DISPLAY_INTERPOLATION = ("LINEAR", "CUBIC", "CLOSEST")
_DISPLAY_WIREFRAME = ("NONE", "BOUNDS", "BOXES", "POINTS")
_SLICE_AXIS = ("AUTO", "X", "Y", "Z")
_RENDER_PRECISION = ("FULL", "HALF", "VARIABLE")
_RENDER_SPACE = ("OBJECT", "WORLD")
_CONVERT_TARGETS = ("MESH",)
_CONVERT_SOURCES = {"MESH": ("CURVE", "FONT", "META")}
_OPTIONAL_BOOL_PROPS = ("use_fill_caps", "use_map_taper")
_SPLINE_EXTRA_ATTRS = (
    "tilt_interpolation",
    "radius_interpolation",
    "resolution_u",
    "resolution_v",
    "order_u",
    "order_v",
    "use_cyclic_u",
    "use_cyclic_v",
    "use_endpoint_u",
    "use_endpoint_v",
    "use_bezier_u",
    "use_bezier_v",
    "use_smooth",
    "hide",
    "material_index",
)
_BEZIER_POINT_EXTRA_ATTRS = (
    "weight_softbody",
    "hide",
    "select_left_handle",
    "select_right_handle",
    "select_control_point",
)
_POLY_POINT_EXTRA_ATTRS = ("weight_softbody", "hide", "select")


def _error(message: str, code: str, **context: Any) -> dict:
    return skill_error(message, code, **context)


def _check_real(value: Any, label: str, minimum: float, maximum: float, *, integer: bool = False) -> float | int:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{label} must be a {'integer' if integer else 'number'}, not a boolean or string.")
    number = int(value) if integer else float(value)
    if integer and number != value:
        raise ValueError(f"{label} must be an integer.")
    if not math.isfinite(number) or number < minimum or number > maximum:
        raise ValueError(f"{label} must be finite and between {minimum:g} and {maximum:g}.")
    return number


def _check_int(value: Any, label: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be an integer between {minimum} and {maximum}.")
    return value


def _close(actual: Any, expected: Any) -> bool:
    """Compare readback floats with float32-appropriate relative and absolute tolerance."""
    return math.isclose(float(actual), float(expected), rel_tol=1e-5, abs_tol=1e-5)


def _vec3_close(actual: Any, expected: Any) -> bool:
    return len(actual) == len(expected) and all(_close(a, b) for a, b in zip(actual, expected))


def _check_bool(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{label} must be a boolean.")
    return value


def _check_enum(value: Any, label: str, choices: tuple) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{label} must be one of {', '.join(choices)}.")
    return value


def _check_name(value: Any, label: str = "name") -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_NAME:
        raise ValueError(f"{label} must be a non-empty string of at most {_MAX_NAME} characters.")
    return value


def _vec3(value: Any, label: str, minimum: float = -_MAX_COORD, maximum: float = _MAX_COORD) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must contain exactly 3 numbers.")
    result = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, Real):
            raise ValueError(f"{label} must contain numbers, not booleans or strings.")
        number = float(item)
        if not math.isfinite(number) or number < minimum or number > maximum:
            raise ValueError(f"{label} components must be finite and between {minimum:g} and {maximum:g}.")
        result.append(number)
    return result


def _vec3_list(value: Any, label: str, maximum_length: float = _MAX_COORD) -> list[float]:
    return _vec3(value, label, -maximum_length, maximum_length)


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{label} must be a number.")
    number = float(value)
    if not math.isfinite(number) or abs(number) > _MAX_COORD:
        raise ValueError(f"{label} must be finite and within +/-{_MAX_COORD:g}.")
    return number


def _bpy():
    import bpy  # noqa: PLC0415

    return bpy


def _object(bpy: Any, name: str, expected_types: tuple, label: str) -> Any:
    _check_name(name, "name")
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise ValueError(f"{label} object not found: {name}.")
    if obj.type not in expected_types:
        raise ValueError(f"Object {name!r} has type {obj.type}; expected one of {', '.join(expected_types)}.")
    return obj


def _object_summary(obj: Any, bpy: Any) -> dict:
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    matrix = [[float(component) for component in row] for row in obj.matrix_world]
    if any(not math.isfinite(component) for row in matrix for component in row):
        raise ValueError(f"Non-finite world matrix on {obj.name}.")
    return {
        "name": obj.name,
        "type": obj.type,
        "data_name": obj.data.name if obj.data is not None else None,
        "data_library": getattr(getattr(obj.data, "library", None), "filepath", None),
        "library": getattr(getattr(obj, "library", None), "filepath", None),
        "in_scene": obj.name in scene.objects,
        "collections": [collection.name for collection in obj.users_collection],
        "users": int(obj.users),
        "data_users": int(obj.data.users) if obj.data is not None else 0,
        "hide_viewport": bool(obj.hide_viewport),
        "hide_render": bool(obj.hide_render),
        "location": [float(item) for item in obj.location],
        "rotation_euler": [float(item) for item in obj.rotation_euler],
        "scale": [float(item) for item in obj.scale],
        "matrix_world": matrix,
        "dimensions": [float(item) for item in obj.dimensions],
        "materials": [material.name if material is not None else None for material in obj.data.materials]
        if obj.data is not None and hasattr(obj.data, "materials")
        else [],
    }


def _spline_summary(spline: Any, include_points: bool) -> dict:
    kind = spline.type
    cyclic = bool(spline.use_cyclic_u)
    radius_interpolation = getattr(spline, "radius_interpolation", None)
    summary = {
        "type": kind,
        "cyclic": cyclic,
        "resolution_u": int(getattr(spline, "resolution_u", 0)),
        "order_u": int(getattr(spline, "order_u", 0)),
        "endpoint_u": bool(getattr(spline, "use_endpoint_u", False)),
        "radius_interpolation": radius_interpolation if kind == "NURBS" else None,
        "point_count": len(spline.bezier_points) if kind == "BEZIER" else len(spline.points),
    }
    if not include_points:
        return summary
    controls: list[dict] = []
    if kind == "BEZIER":
        for point in spline.bezier_points:
            controls.append(
                {
                    "co": [float(v) for v in point.co],
                    "handle_left": [float(v) for v in point.handle_left],
                    "handle_right": [float(v) for v in point.handle_right],
                    "handle_left_type": point.handle_left_type,
                    "handle_right_type": point.handle_right_type,
                    "radius": float(point.radius),
                    "tilt": float(point.tilt),
                }
            )
    else:
        for point in spline.points:
            controls.append(
                {
                    "co": [float(v) for v in point.co[:3]],
                    "weight": float(point.weight),
                    "radius": float(point.radius),
                    "tilt": float(point.tilt),
                }
            )
    summary["controls"] = controls
    return summary


def _curve_summary(data: Any, include_points: bool = True) -> dict:
    optional = {prop: getattr(data, prop) for prop in _OPTIONAL_BOOL_PROPS if hasattr(data, prop)}
    return {
        "dimensions": data.dimensions,
        "fill_mode": data.fill_mode,
        "resolution_u": int(data.resolution_u),
        "render_resolution_u": int(data.render_resolution_u),
        "extrude": float(data.extrude),
        "bevel_depth": float(data.bevel_depth),
        "bevel_resolution": int(data.bevel_resolution),
        "bevel_mode": getattr(data, "bevel_mode", None),
        "twist_mode": getattr(data, "twist_mode", None),
        "twist_smooth": float(getattr(data, "twist_smooth", 0.0)),
        "bevel_object": getattr(getattr(data, "bevel_object", None), "name", None),
        "taper_object": getattr(getattr(data, "taper_object", None), "name", None),
        "use_map_taper": optional.get("use_map_taper"),
        "use_fill_caps": optional.get("use_fill_caps"),
        "spline_count": len(data.splines),
        "splines": [_spline_summary(spline, include_points) for spline in data.splines],
    }


def _text_summary(data: Any, font: Any, include_body: bool = True) -> dict:
    summary = {
        "size": float(data.size),
        "align_x": data.align_x,
        "align_y": data.align_y,
        "extrude": float(data.extrude),
        "bevel_depth": float(data.bevel_depth),
        "bevel_resolution": int(data.bevel_resolution),
        "space_character": float(data.space_character),
        "space_word": float(data.space_word),
        "space_line": float(data.space_line),
        "offset": float(data.offset),
        "shear": float(data.shear),
        "font": font.name if font is not None else None,
        "font_filepath": getattr(font, "filepath", None),
        "font_library": getattr(getattr(font, "library", None), "filepath", None),
        "spline_count": len(data.splines),
    }
    if include_body:
        summary["body"] = data.body
    return summary


def _metaball_summary(data: Any, include_elements: bool = True) -> dict:
    summary = {
        "resolution": float(data.resolution),
        "render_resolution": float(data.render_resolution),
        "threshold": float(data.threshold),
        "update_method": getattr(data, "update_method", None),
        "element_count": len(data.elements),
    }
    if include_elements:
        summary["elements"] = [
            {
                "type": element.type,
                "co": [float(v) for v in element.co],
                "radius": float(element.radius),
                "stiffness": float(element.stiffness),
                "size_x": float(element.size_x),
                "size_y": float(element.size_y),
                "size_z": float(element.size_z),
                "rotation": [float(v) for v in element.rotation],
                "use_negative": bool(element.use_negative),
                "hide": bool(element.hide),
            }
            for element in data.elements
        ]
    return summary


def _volume_summary(data: Any, include_grids: bool = True) -> dict:
    display = data.display
    render = data.render
    summary = {
        "filepath": data.filepath,
        "is_sequence": bool(data.is_sequence),
        "frame_start": int(data.frame_start),
        "frame_offset": int(data.frame_offset),
        "frame_duration": int(data.frame_duration),
        "sequence_mode": data.sequence_mode,
        "display_density": float(display.density),
        "display_interpolation_method": display.interpolation_method,
        "display_slice_axis": display.slice_axis,
        "display_slice_depth": float(display.slice_depth),
        "display_use_slice": bool(display.use_slice),
        "display_wireframe_type": display.wireframe_type,
        "display_wireframe_detail": display.wireframe_detail,
        "render_step_size": float(render.step_size),
        "render_precision": render.precision,
        "render_space": render.space,
        "render_clipping": float(render.clipping),
        "grids_loaded": bool(data.grids.is_loaded),
        "grid_error": data.grids.error_message,
        "grid_count": len(data.grids),
    }
    if include_grids:
        summary["grids"] = [{"name": grid.name, "data_type": grid.data_type} for grid in islice(data.grids, _MAX_GRIDS)]
    return summary


def _check_dirpath(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > _MAX_FILEPATH:
        raise ValueError(f"{label} must be a non-empty string of at most {_MAX_FILEPATH} characters.")
    return value


def _capture_selection(bpy: Any, excluded: Any = None) -> tuple:
    active = bpy.context.view_layer.objects.active
    ignored = set(excluded or ())
    return (
        tuple(sorted(obj.name for obj in bpy.context.selected_objects if obj.name not in ignored)),
        None if active is None or active.name in ignored else active.name,
        bpy.context.scene.frame_current,
        bpy.context.mode,
    )


def _check_selection_unchanged(bpy: Any, before: tuple, excluded: Any = None) -> None:
    if _capture_selection(bpy, excluded) != before:
        raise RuntimeError("Host selection, active object, frame or mode changed unexpectedly.")


def _check_result(result: Any) -> None:
    finished = (
        "FINISHED" in result
        if isinstance(result, (set, tuple, list))
        else (isinstance(result, dict) and result.get("success") is True)
    )
    if not finished:
        raise RuntimeError(f"Blender operator failed: {result!r}")


def _owned_object(bpy: Any, obj: Any, data: Any, collection: Any, name: str) -> None:
    """Clean up only the object and data-block allocated by this failed invocation."""
    if obj is not None and obj.name in bpy.data.objects:
        bpy.data.objects.remove(obj, do_unlink=True)
    if data is not None and collection is not None and data.name in collection:
        allocated = collection[data.name]
        if allocated is data:
            collection.remove(allocated)


def _owned_object_from_data(bpy: Any, data: Any, collection: Any, name: str) -> None:
    """Recover an allocated object before linking, so cleanup does not touch a freed object name."""
    obj = bpy.data.objects.get(name)
    if obj is not None and obj.data is not data:
        obj = None
    _owned_object(bpy, obj, data, collection, name)


def _control_list(value: Any, kind: str, label: str) -> list[dict]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"{label} must be a non-empty list of control points.")
    maximum = _MAX_BEZIER_POINTS if kind == "BEZIER" else _MAX_POLY_OR_NURBS_POINTS
    if len(value) > maximum:
        raise ValueError(f"{label} may contain at most {maximum} control points.")
    result = []
    for index, item in enumerate(value):
        prefix = f"{label}[{index}]"
        if isinstance(item, (list, tuple)):
            if kind != "POLY" or len(item) != 3:
                raise ValueError(f"{prefix} must be an object with 'co' for {kind} splines.")
            item = {"co": item}
        if not isinstance(item, dict):
            raise ValueError(f"{prefix} must be a mapping or [x, y, z] array.")
        co = _vec3_list(item.get("co"), f"{prefix}.co")
        control = {"co": co}
        if kind == "BEZIER":
            for key in ("handle_left", "handle_right"):
                if item.get(key) is not None:
                    control[key] = _vec3_list(item[key], f"{prefix}.{key}")
            for key in ("handle_left_type", "handle_right_type"):
                if item.get(key) is not None:
                    control[key] = _check_enum(item[key], f"{prefix}.{key}", _HANDLE_TYPES)
        else:
            if item.get("weight") is not None:
                if kind != "NURBS":
                    raise ValueError(f"{prefix}.weight is only valid on NURBS splines.")
                control["weight"] = _check_real(item["weight"], f"{prefix}.weight", 1e-6, 1e6)
        if item.get("radius") is not None:
            control["radius"] = _check_real(item["radius"], f"{prefix}.radius", 1e-6, 1e6)
        if item.get("tilt") is not None:
            control["tilt"] = _check_real(item["tilt"], f"{prefix}.tilt", -_TILT_LIMIT, _TILT_LIMIT)
        result.append(control)
    return result


def _spline_spec(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping describing a spline.")
    kind = _check_enum(value.get("type"), f"{label}.type", _CURVE_SPLINE_TYPES)
    spec = {
        "type": kind,
        "cyclic": _check_bool(value.get("cyclic", False), f"{label}.cyclic"),
        "points": _control_list(value.get("points"), kind, f"{label}.points"),
    }
    if value.get("resolution_u") is not None:
        spec["resolution_u"] = _check_int(value["resolution_u"], f"{label}.resolution_u", 1, 128)
    if kind == "NURBS":
        order = _check_int(value.get("order_u", 4), f"{label}.order_u", 2, 4)
        if len(spec["points"]) < order:
            raise ValueError(f"{label} needs at least {order} points for order_u={order}.")
        spec["order_u"] = order
        spec["endpoint_u"] = _check_bool(value.get("endpoint_u", True), f"{label}.endpoint_u")
        if value.get("radius_interpolation") is not None:
            spec["radius_interpolation"] = _check_enum(
                value["radius_interpolation"], f"{label}.radius_interpolation", _INTERPOLATIONS
            )
    elif kind == "BEZIER":
        for key in ("radius_interpolation", "order_u", "endpoint_u", "weight"):
            if value.get(key) is not None:
                raise ValueError(f"{label}.{key} is only valid on NURBS splines.")
    else:
        for key in ("radius_interpolation", "order_u", "endpoint_u"):
            if value.get(key) is not None:
                raise ValueError(f"{label}.{key} is only valid on NURBS splines.")
    return spec


def _spline_specs(value: Any, dimensions: str) -> list[dict]:
    if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= _MAX_SPLINES:
        raise ValueError(f"splines must contain 1 to {_MAX_SPLINES} spline specs.")
    specs = [_spline_spec(item, f"splines[{index}]") for index, item in enumerate(value)]
    if dimensions == "2D":
        for index, spec in enumerate(specs):
            for point_index, control in enumerate(spec["points"]):
                if abs(control["co"][2]) > 1e-6:
                    raise ValueError(f"2D spline splines[{index}].points[{point_index}].co must lie at local Z=0.")
    return specs


def _apply_spline_spec(data: Any, spec: dict) -> Any:
    kind = spec["type"]
    spline = data.splines.new(kind)
    spline.use_cyclic_u = spec["cyclic"]
    if spec.get("resolution_u") is not None:
        spline.resolution_u = spec["resolution_u"]
    if kind == "NURBS":
        spline.use_endpoint_u = spec["endpoint_u"]
        spline.order_u = spec["order_u"]
        if spec.get("radius_interpolation") is not None:
            spline.radius_interpolation = spec["radius_interpolation"]
    controls = spec["points"]
    if kind == "BEZIER":
        spline.bezier_points.add(len(controls) - 1)
        for point, control in zip(spline.bezier_points, controls):
            left_type = control.get("handle_left_type", "AUTO")
            right_type = control.get("handle_right_type", "AUTO")
            point.handle_left_type = left_type
            point.handle_right_type = right_type
            point.co = control["co"]
            if control.get("handle_left") is not None:
                point.handle_left = control["handle_left"]
            if control.get("handle_right") is not None:
                point.handle_right = control["handle_right"]
            if control.get("radius") is not None:
                point.radius = control["radius"]
            if control.get("tilt") is not None:
                point.tilt = control["tilt"]
    else:
        spline.points.add(len(controls) - 1)
        for point, control in zip(spline.points, controls):
            point.co = tuple(control["co"]) + (1.0,)
            if kind == "NURBS" and control.get("weight") is not None:
                point.weight = control["weight"]
            if control.get("radius") is not None:
                point.radius = control["radius"]
            if control.get("tilt") is not None:
                point.tilt = control["tilt"]
    if kind == "NURBS" and int(spline.order_u) != spec["order_u"]:
        # Adding points can clamp order_u to the point count in some hosts.
        spline.order_u = spec["order_u"]
    return spline


def _verify_spline(spline: Any, spec: dict) -> None:
    if spline.type != spec["type"] or bool(spline.use_cyclic_u) != spec["cyclic"]:
        raise RuntimeError("Spline type or cyclic readback mismatch.")
    if spec.get("resolution_u") is not None and int(spline.resolution_u) != spec["resolution_u"]:
        raise RuntimeError("Spline resolution readback mismatch.")
    if spec["type"] == "NURBS":
        if int(spline.order_u) != spec["order_u"] or bool(spline.use_endpoint_u) != spec["endpoint_u"]:
            raise RuntimeError("NURBS order or endpoint readback mismatch.")
        if spec.get("radius_interpolation") is not None and spline.radius_interpolation != spec["radius_interpolation"]:
            raise RuntimeError("NURBS radius interpolation readback mismatch.")
    controls = spec["points"]
    if spec["type"] == "BEZIER":
        if len(spline.bezier_points) != len(controls):
            raise RuntimeError("Bezier control count readback mismatch.")
        for point, control in zip(spline.bezier_points, controls):
            if not _vec3_close(point.co, control["co"]):
                raise RuntimeError("Bezier coordinate readback mismatch.")
            for key in ("handle_left", "handle_right"):
                if control.get(key) is not None and not _vec3_close(getattr(point, key), control[key]):
                    raise RuntimeError(f"Bezier {key} readback mismatch.")
            for key in ("handle_left_type", "handle_right_type"):
                if control.get(key) is not None and getattr(point, key) != control[key]:
                    raise RuntimeError(f"Bezier {key} readback mismatch.")
            for key, default in (("radius", 1.0), ("tilt", 0.0)):
                expected = control.get(key, default)
                if not _close(getattr(point, key), expected):
                    raise RuntimeError(f"Bezier {key} readback mismatch.")
    else:
        if len(spline.points) != len(controls):
            raise RuntimeError("Spline point count readback mismatch.")
        for point, control in zip(spline.points, controls):
            if not _vec3_close(point.co[:3], control["co"]):
                raise RuntimeError("Spline coordinate readback mismatch.")
            if spec["type"] == "NURBS" and control.get("weight") is not None:
                if not _close(point.weight, control["weight"]):
                    raise RuntimeError("NURBS weight readback mismatch.")
            for key, default in (("radius", 1.0), ("tilt", 0.0)):
                expected = control.get(key, default)
                if not _close(getattr(point, key), expected):
                    raise RuntimeError(f"Spline {key} readback mismatch.")


def _curve_changes(kwargs: dict, dimensions: str | None = None) -> dict:
    changes: dict = {}
    if kwargs.get("dimensions") is not None:
        changes["dimensions"] = _check_enum(kwargs["dimensions"], "dimensions", ("2D", "3D"))
    effective_dimensions = changes.get("dimensions", dimensions)
    if kwargs.get("fill_mode") is not None:
        choices = (
            _FILL_MODES_2D
            if effective_dimensions == "2D"
            else (_FILL_MODES_3D if effective_dimensions == "3D" else _FILL_MODES_2D + _FILL_MODES_3D)
        )
        changes["fill_mode"] = _check_enum(kwargs["fill_mode"], "fill_mode", choices)
    if kwargs.get("resolution_u") is not None:
        changes["resolution_u"] = _check_int(kwargs["resolution_u"], "resolution_u", 1, 128)
    if kwargs.get("render_resolution_u") is not None:
        changes["render_resolution_u"] = _check_int(kwargs["render_resolution_u"], "render_resolution_u", 1, 128)
    for key, minimum, maximum in (
        ("extrude", 0.0, 100.0),
        ("bevel_depth", 0.0, 100.0),
        ("twist_smooth", -100.0, 100.0),
    ):
        if kwargs.get(key) is not None:
            changes[key] = _check_real(kwargs[key], key, minimum, maximum)
    for key, minimum, maximum in (("bevel_resolution", 0, 32),):
        if kwargs.get(key) is not None:
            changes[key] = _check_int(kwargs[key], key, minimum, maximum)
    if kwargs.get("bevel_mode") is not None:
        changes["bevel_mode"] = _check_enum(kwargs["bevel_mode"], "bevel_mode", _BEVEL_MODES)
    if kwargs.get("twist_mode") is not None:
        changes["twist_mode"] = _check_enum(kwargs["twist_mode"], "twist_mode", _TWIST_MODES)
    if kwargs.get("bevel_object") is not None:
        changes["bevel_object"] = _object(
            _bpy(), _check_name(kwargs["bevel_object"], "bevel_object"), ("CURVE",), "bevel_object"
        )
    if kwargs.get("taper_object") is not None:
        changes["taper_object"] = _object(
            _bpy(), _check_name(kwargs["taper_object"], "taper_object"), ("CURVE",), "taper_object"
        )
    for key in _OPTIONAL_BOOL_PROPS:
        if kwargs.get(key) is not None:
            changes[key] = _check_bool(kwargs[key], key)
    return changes


def _assign_optional(data: Any, changes: dict) -> list[str]:
    unsupported = []
    for key, value in changes.items():
        if hasattr(data, key):
            setattr(data, key, value)
        elif key in _OPTIONAL_BOOL_PROPS or key in (
            "bevel_object",
            "taper_object",
            "bevel_mode",
            "twist_mode",
            "twist_smooth",
        ):
            unsupported.append(key)
        else:
            raise ValueError(f"Host does not support property {key!r}.")
    return unsupported


def create_curve(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    if bpy.data.objects.get(name) is not None or name in bpy.data.curves:
        return _error(f"Object or curve data-block already exists: {name}.", "name_exists", name=name)
    dimensions = _check_enum(kwargs.get("dimensions", "3D"), "dimensions", ("2D", "3D"))
    specs = _spline_specs(kwargs.get("splines"), dimensions)
    changes = _curve_changes(kwargs, dimensions)
    before = _capture_selection(bpy)
    data = None
    obj = None
    try:
        data = bpy.data.curves.new(name, type="CURVE")
        data.dimensions = dimensions
        unsupported = _assign_optional(data, changes)
        for spec in specs:
            _apply_spline_spec(data, spec)
        for spline, spec in zip(data.splines, specs):
            _verify_spline(spline, spec)
        if data.dimensions != dimensions:
            raise RuntimeError("Curve dimensions readback mismatch.")
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Created curve {name}.",
            object=_object_summary(obj, bpy),
            curve=_curve_summary(data),
            unsupported_properties=unsupported,
        )
        return apply_readback(
            envelope,
            "native_curve_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and data.dimensions == dimensions,
            expected=True,
            description=f"curve object {name} linked with matching dimensions",
        )
    except Exception as exc:
        _owned_object_from_data(bpy, data, bpy.data.curves, name)
        return skill_exception(exc, message=f"Failed to create curve {name}.")


def _capture_splines_extra(data: Any) -> list[dict]:
    """Capture writable spline and point attributes omitted from _spline_summary."""
    captured = []
    for spline in data.splines:
        attrs = {attr: getattr(spline, attr) for attr in _SPLINE_EXTRA_ATTRS if hasattr(spline, attr)}
        if spline.type == "BEZIER":
            points = [
                {attr: getattr(point, attr) for attr in _BEZIER_POINT_EXTRA_ATTRS if hasattr(point, attr)}
                for point in spline.bezier_points
            ]
        else:
            points = [
                {attr: getattr(point, attr) for attr in _POLY_POINT_EXTRA_ATTRS if hasattr(point, attr)}
                for point in spline.points
            ]
        captured.append({"type": spline.type, "attrs": attrs, "points": points})
    return captured


def _metaball_family_base(name: str) -> str:
    """Return Blender's metaball family base name by stripping a trailing numeric suffix."""
    base, sep, suffix = name.rpartition(".")
    return base if sep and suffix.isdigit() else name


def edit_curve_splines(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    obj = _object(bpy, name, ("CURVE",), "Curve")
    data = obj.data
    dimensions = _check_enum(kwargs["dimensions"], "dimensions", ("2D", "3D")) if kwargs.get("dimensions") else None
    specs = _spline_specs(kwargs["splines"], dimensions or data.dimensions)
    changes = _curve_changes(kwargs, data.dimensions)
    snapshot = _curve_summary(data)
    extra_snapshot = _capture_splines_extra(data)
    bevel_object = getattr(data, "bevel_object", None)
    taper_object = getattr(data, "taper_object", None)
    before = _capture_selection(bpy)
    splines_mutated = False

    def restore(restore_splines: bool) -> None:
        if restore_splines:
            data.splines.clear()
            for raw, extra in zip(snapshot["splines"], extra_snapshot):
                if raw["type"] == "BEZIER":
                    spline = data.splines.new("BEZIER")
                    spline.use_cyclic_u = raw["cyclic"]
                    spline.bezier_points.add(len(raw["controls"]) - 1)
                    for point, control, pt_extra in zip(spline.bezier_points, raw["controls"], extra["points"]):
                        point.handle_left_type = control["handle_left_type"]
                        point.handle_right_type = control["handle_right_type"]
                        point.co = control["co"]
                        point.handle_left = control["handle_left"]
                        point.handle_right = control["handle_right"]
                        point.radius = control["radius"]
                        point.tilt = control["tilt"]
                        for attr, value in pt_extra.items():
                            setattr(point, attr, value)
                else:
                    spline = data.splines.new(raw["type"])
                    spline.use_cyclic_u = raw["cyclic"]
                    spline.points.add(len(raw["controls"]) - 1)
                    for point, control, pt_extra in zip(spline.points, raw["controls"], extra["points"]):
                        point.co = tuple(control["co"]) + (1.0,)
                        point.weight = control.get("weight", 1.0)
                        point.radius = control["radius"]
                        point.tilt = control["tilt"]
                        for attr, value in pt_extra.items():
                            setattr(point, attr, value)
                if hasattr(spline, "resolution_u"):
                    spline.resolution_u = raw["resolution_u"]
                if raw["type"] == "NURBS":
                    spline.order_u = raw["order_u"]
                    spline.use_endpoint_u = raw["endpoint_u"]
                    if raw["radius_interpolation"] is not None and hasattr(spline, "radius_interpolation"):
                        spline.radius_interpolation = raw["radius_interpolation"]
                for attr, value in extra["attrs"].items():
                    if hasattr(spline, attr):
                        setattr(spline, attr, value)
        for key, value in snapshot.items():
            if key in ("splines", "spline_count", "bevel_object", "taper_object"):
                continue
            if hasattr(data, key) and getattr(data, key) != value:
                setattr(data, key, value)
        if hasattr(data, "bevel_object"):
            data.bevel_object = bevel_object
        if hasattr(data, "taper_object"):
            data.taper_object = taper_object
        if _curve_summary(data) != snapshot or (restore_splines and _capture_splines_extra(data) != extra_snapshot):
            raise RuntimeError("Failed to restore the original curve state.")

    try:
        unsupported = _assign_optional(data, changes)
        splines_mutated = True
        data.splines.clear()
        for spec in specs:
            _apply_spline_spec(data, spec)
        for spline, spec in zip(data.splines, specs):
            _verify_spline(spline, spec)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Replaced splines on curve {name}.",
            object=_object_summary(obj, bpy),
            curve=_curve_summary(data),
            unsupported_properties=unsupported,
        )
        return apply_readback(
            envelope,
            "native_spline_readback",
            read=lambda: len(data.splines),
            expected=len(specs),
            description=f"spline count on curve {name} matches request",
        )
    except Exception as exc:
        restore(splines_mutated)
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to edit splines on curve {name}.")


def set_curve_properties(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    obj = _object(bpy, name, ("CURVE",), "Curve")
    data = obj.data
    changes = _curve_changes(kwargs, data.dimensions)
    if not changes:
        return _error("No curve properties were provided.", "empty_update", name=name)
    before = _capture_selection(bpy)
    previous = {key: getattr(data, key, None) for key in changes}
    try:
        unsupported = _assign_optional(data, changes)
        for key, value in changes.items():
            if key not in unsupported and hasattr(data, key):
                actual = getattr(data, key)
                actual_name = actual.name if key.endswith("_object") and actual is not None else actual
                expected_name = value.name if key.endswith("_object") and value is not None else value
                if isinstance(expected_name, float):
                    if not _close(actual_name, expected_name):
                        raise RuntimeError(f"Curve property {key} readback mismatch.")
                elif actual_name != expected_name:
                    raise RuntimeError(f"Curve property {key} readback mismatch.")
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Updated curve properties on {name}.",
            object=_object_summary(obj, bpy),
            curve=_curve_summary(data, include_points=False),
            unsupported_properties=unsupported,
        )
        return apply_readback(
            envelope,
            "native_property_readback",
            read=lambda: name in bpy.data.objects and obj.data is data,
            expected=True,
            description=f"curve properties read back on {name}",
        )
    except Exception as exc:
        for key, value in previous.items():
            if hasattr(data, key):
                setattr(data, key, value)
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to update curve properties on {name}.")


def _text_changes(kwargs: dict) -> dict:
    changes: dict = {}
    if kwargs.get("body") is not None:
        body = kwargs["body"]
        if not isinstance(body, str) or not body or len(body) > _MAX_TEXT_LENGTH:
            raise ValueError(f"body must be a non-empty string of at most {_MAX_TEXT_LENGTH} characters.")
        if any(ord(char) < 32 and char not in "\n\t" for char in body):
            raise ValueError("body must not contain control characters other than newline or tab.")
        changes["body"] = body
    for key, minimum, maximum in (
        ("size", 1e-4, 1000.0),
        ("extrude", 0.0, 100.0),
        ("bevel_depth", 0.0, 100.0),
        ("space_character", 0.1, 10.0),
        ("space_word", 0.1, 10.0),
        ("space_line", 0.1, 10.0),
        ("offset", -100.0, 100.0),
        ("shear", -1.0, 1.0),
    ):
        if kwargs.get(key) is not None:
            changes[key] = _check_real(kwargs[key], key, minimum, maximum)
    if kwargs.get("bevel_resolution") is not None:
        changes["bevel_resolution"] = _check_int(kwargs["bevel_resolution"], "bevel_resolution", 0, 32)
    if kwargs.get("align_x") is not None:
        changes["align_x"] = _check_enum(kwargs["align_x"], "align_x", _ALIGN_X)
    if kwargs.get("align_y") is not None:
        changes["align_y"] = _check_enum(kwargs["align_y"], "align_y", _ALIGN_Y)
    if kwargs.get("font_name") is not None:
        font = _bpy().data.fonts.get(_check_name(kwargs["font_name"], "font_name"))
        if font is None:
            raise ValueError(f"Font not found: {kwargs['font_name']}.")
        changes["font"] = font
    return changes


def _text_readback(data: Any, changes: dict) -> None:
    for key, value in changes.items():
        actual = getattr(data, key)
        if isinstance(value, float):
            if not _close(actual, value):
                raise RuntimeError(f"Text property {key} readback mismatch.")
        elif actual != value:
            raise RuntimeError(f"Text property {key} readback mismatch.")


def create_text_data(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    if bpy.data.objects.get(name) is not None or name in bpy.data.curves:
        return _error(f"Object or font data-block already exists: {name}.", "name_exists", name=name)
    changes = _text_changes(kwargs)
    changes.setdefault("body", "Text")
    before = _capture_selection(bpy)
    data = None
    obj = None
    try:
        data = bpy.data.curves.new(name, type="FONT")
        for key, value in changes.items():
            setattr(data, key, value)
        _text_readback(data, changes)
        font = data.font
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Created text object {name}.",
            object=_object_summary(obj, bpy),
            text=_text_summary(data, font),
        )
        return apply_readback(
            envelope,
            "native_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and obj.type == "FONT",
            expected=True,
            description=f"text object {name} created and linked",
        )
    except Exception as exc:
        _owned_object_from_data(bpy, data, bpy.data.curves, name)
        return skill_exception(exc, message=f"Failed to create text object {name}.")


def set_text_properties(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    obj = _object(bpy, name, ("FONT",), "Text")
    data = obj.data
    changes = _text_changes(kwargs)
    if not changes:
        return _error("No text properties were provided.", "empty_update", name=name)
    before = _capture_selection(bpy)
    previous = {key: getattr(data, key) for key in changes}
    try:
        for key, value in changes.items():
            setattr(data, key, value)
        _text_readback(data, changes)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Updated text object {name}.",
            object=_object_summary(obj, bpy),
            text=_text_summary(data, data.font),
        )
        return apply_readback(
            envelope,
            "native_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and obj.type == "FONT",
            expected=True,
            description=f"text properties read back on {name}",
        )
    except Exception as exc:
        for key, value in previous.items():
            setattr(data, key, value)
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to update text object {name}.")


def _metaball_changes(kwargs: dict) -> dict:
    changes: dict = {}
    for key, minimum, maximum in (
        ("resolution", 0.05, 100.0),
        ("render_resolution", 0.05, 100.0),
        ("threshold", 0.01, 5.0),
    ):
        if kwargs.get(key) is not None:
            changes[key] = _check_real(kwargs[key], key, minimum, maximum)
    if kwargs.get("update_method") is not None:
        changes["update_method"] = _check_enum(kwargs["update_method"], "update_method", _META_UPDATE)
    return changes


def _euler_to_quaternion(euler: list[float]) -> list[float]:
    """Convert XYZ Euler angles (radians) to a normalized (w, x, y, z) quaternion."""
    cx, sx = math.cos(euler[0] / 2.0), math.sin(euler[0] / 2.0)
    cy, sy = math.cos(euler[1] / 2.0), math.sin(euler[1] / 2.0)
    cz, sz = math.cos(euler[2] / 2.0), math.sin(euler[2] / 2.0)
    return [
        cx * cy * cz + sx * sy * sz,
        sx * cy * cz - cx * sy * sz,
        cx * sy * cz + sx * cy * sz,
        cx * cy * sz - sx * sy * cz,
    ]


def _element_spec(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping.")
    spec = {
        "type": _check_enum(value.get("type", "BALL"), f"{label}.type", _META_TYPES),
        "co": _vec3_list(value.get("co"), f"{label}.co"),
    }
    for key, minimum, maximum in (
        ("radius", 1e-4, 1000.0),
        ("stiffness", 0.01, 10.0),
        ("size_x", 1e-4, 20.0),
        ("size_y", 1e-4, 20.0),
        ("size_z", 1e-4, 20.0),
    ):
        if value.get(key) is not None:
            spec[key] = _check_real(value[key], f"{label}.{key}", minimum, maximum)
    if value.get("rotation") is not None:
        rotation = _vec3(value["rotation"], f"{label}.rotation", -1e6, 1e6)
        spec["rotation"] = _euler_to_quaternion(rotation)
    if value.get("use_negative") is not None:
        spec["use_negative"] = _check_bool(value["use_negative"], f"{label}.use_negative")
    return spec


def _element_specs(value: Any) -> list[dict]:
    if not isinstance(value, (list, tuple)) or not 1 <= len(value) <= _MAX_ELEMENTS:
        raise ValueError(f"elements must contain 1 to {_MAX_ELEMENTS} element specs.")
    return [_element_spec(item, f"elements[{index}]") for index, item in enumerate(value)]


def _apply_element(element: Any, spec: dict) -> None:
    element.type = spec["type"]
    element.co = spec["co"]
    for key in ("radius", "stiffness", "size_x", "size_y", "size_z", "rotation", "use_negative", "hide"):
        if key in spec:
            setattr(element, key, spec[key])


def _verify_elements(data: Any, specs: list[dict]) -> None:
    if len(data.elements) != len(specs):
        raise RuntimeError("Metaball element count readback mismatch.")
    for element, spec in zip(data.elements, specs):
        if element.type != spec["type"]:
            raise RuntimeError("Metaball element type readback mismatch.")
        if not _vec3_close(element.co, spec["co"]):
            raise RuntimeError("Metaball element coordinate readback mismatch.")
        for key in ("radius", "stiffness", "size_x", "size_y", "size_z"):
            if key in spec and not _close(getattr(element, key), spec[key]):
                raise RuntimeError(f"Metaball element {key} readback mismatch.")
        if "rotation" in spec and not _vec3_close(element.rotation, spec["rotation"]):
            raise RuntimeError("Metaball element rotation readback mismatch.")
        if "use_negative" in spec and bool(element.use_negative) != spec["use_negative"]:
            raise RuntimeError("Metaball element use_negative readback mismatch.")
        if "hide" in spec and bool(element.hide) != spec["hide"]:
            raise RuntimeError("Metaball element hide readback mismatch.")


def create_metaball(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    if bpy.data.objects.get(name) is not None or name in bpy.data.metaballs:
        return _error(f"Object or metaball data-block already exists: {name}.", "name_exists", name=name)
    specs = _element_specs(kwargs.get("elements"))
    changes = _metaball_changes(kwargs)
    before = _capture_selection(bpy)
    data = None
    obj = None
    try:
        data = bpy.data.metaballs.new(name)
        for key, value in changes.items():
            setattr(data, key, value)
        for spec in specs:
            _apply_element(data.elements.new(type=spec["type"]), spec)
        _verify_elements(data, specs)
        for key, value in changes.items():
            actual = getattr(data, key)
            if isinstance(value, float) and not _close(actual, value):
                raise RuntimeError(f"Metaball property {key} readback mismatch.")
            if isinstance(value, str) and actual != value:
                raise RuntimeError(f"Metaball property {key} readback mismatch.")
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Created metaball object {name}.",
            object=_object_summary(obj, bpy),
            metaball=_metaball_summary(data),
        )
        return apply_readback(
            envelope,
            "native_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and len(data.elements) == len(specs),
            expected=True,
            description=f"metaball object {name} created with expected element count",
        )
    except Exception as exc:
        _owned_object_from_data(bpy, data, bpy.data.metaballs, name)
        return skill_exception(exc, message=f"Failed to create metaball object {name}.")


def edit_metaball_elements(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    obj = _object(bpy, name, ("META",), "Metaball")
    data = obj.data
    specs = _element_specs(kwargs.get("elements"))
    before = _capture_selection(bpy)
    snapshot = [
        {
            "type": element.type,
            "co": [float(v) for v in element.co],
            "radius": float(element.radius),
            "stiffness": float(element.stiffness),
            "size_x": float(element.size_x),
            "size_y": float(element.size_y),
            "size_z": float(element.size_z),
            "rotation": [float(v) for v in element.rotation],
            "use_negative": bool(element.use_negative),
            "hide": bool(element.hide),
        }
        for element in data.elements
    ]

    def restore():
        data.elements.clear()
        for spec in snapshot:
            _apply_element(data.elements.new(type=spec["type"]), spec)

    try:
        data.elements.clear()
        for spec in specs:
            _apply_element(data.elements.new(type=spec["type"]), spec)
        _verify_elements(data, specs)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Replaced elements on metaball {name}.",
            object=_object_summary(obj, bpy),
            metaball=_metaball_summary(data),
        )
        return apply_readback(
            envelope,
            "native_element_readback",
            read=lambda: len(data.elements),
            expected=len(specs),
            description=f"element count on metaball {name} matches request",
        )
    except Exception as exc:
        restore()
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to edit metaball elements on {name}.")


def set_metaball_properties(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    obj = _object(bpy, name, ("META",), "Metaball")
    data = obj.data
    changes = _metaball_changes(kwargs)
    if not changes:
        return _error("No metaball properties were provided.", "empty_update", name=name)
    before = _capture_selection(bpy)
    previous = {key: getattr(data, key) for key in changes}
    try:
        for key, value in changes.items():
            setattr(data, key, value)
            actual = getattr(data, key)
            if isinstance(value, float) and not _close(actual, value):
                raise RuntimeError(f"Metaball property {key} readback mismatch.")
            if isinstance(value, str) and actual != value:
                raise RuntimeError(f"Metaball property {key} readback mismatch.")
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Updated metaball properties on {name}.",
            object=_object_summary(obj, bpy),
            metaball=_metaball_summary(data, include_elements=False),
        )
        return apply_readback(
            envelope,
            "native_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and obj.type == "META",
            expected=True,
            description=f"metaball properties read back on {name}",
        )
    except Exception as exc:
        for key, value in previous.items():
            setattr(data, key, value)
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to update metaball properties on {name}.")


def _volume_changes(kwargs: dict) -> dict:
    changes: dict = {}
    if kwargs.get("filepath") is not None:
        changes["filepath"] = _check_dirpath(kwargs["filepath"], "filepath")
    for key in ("is_sequence", "display_use_slice"):
        if kwargs.get(key) is not None:
            changes[key] = _check_bool(kwargs[key], key)
    for key, minimum, maximum in (
        ("frame_start", -100000, 100000),
        ("frame_offset", -100000, 100000),
        ("frame_duration", 1, 100000),
    ):
        if kwargs.get(key) is not None:
            changes[key] = _check_int(kwargs[key], key, minimum, maximum)
    if kwargs.get("sequence_mode") is not None:
        changes["sequence_mode"] = _check_enum(kwargs["sequence_mode"], "sequence_mode", ("CLIP", "REPEAT", "EXTEND"))
    if kwargs.get("display_density") is not None:
        changes["display_density"] = _check_real(kwargs["display_density"], "display_density", 0.0, 1000.0)
    if kwargs.get("display_interpolation_method") is not None:
        changes["display_interpolation_method"] = _check_enum(
            kwargs["display_interpolation_method"], "display_interpolation_method", _DISPLAY_INTERPOLATION
        )
    if kwargs.get("display_slice_axis") is not None:
        changes["display_slice_axis"] = _check_enum(kwargs["display_slice_axis"], "display_slice_axis", _SLICE_AXIS)
    if kwargs.get("display_slice_depth") is not None:
        changes["display_slice_depth"] = _check_real(kwargs["display_slice_depth"], "display_slice_depth", 0.0, 1.0)
    if kwargs.get("display_wireframe_type") is not None:
        changes["display_wireframe_type"] = _check_enum(
            kwargs["display_wireframe_type"], "display_wireframe_type", _DISPLAY_WIREFRAME
        )
    if kwargs.get("display_wireframe_detail") is not None:
        changes["display_wireframe_detail"] = _check_enum(
            kwargs["display_wireframe_detail"], "display_wireframe_detail", ("COARSE", "FINE")
        )
    if kwargs.get("render_step_size") is not None:
        changes["render_step_size"] = _check_real(kwargs["render_step_size"], "render_step_size", 0.0, 100.0)
    if kwargs.get("render_precision") is not None:
        changes["render_precision"] = _check_enum(kwargs["render_precision"], "render_precision", _RENDER_PRECISION)
    if kwargs.get("render_space") is not None:
        changes["render_space"] = _check_enum(kwargs["render_space"], "render_space", _RENDER_SPACE)
    if kwargs.get("render_clipping") is not None:
        changes["render_clipping"] = _check_real(kwargs["render_clipping"], "render_clipping", 1e-6, 1000.0)
    return changes


def _split_volume_changes(changes: dict) -> tuple[dict, dict, dict]:
    data_changes = {}
    display_changes = {}
    render_changes = {}
    for key, value in changes.items():
        if key.startswith("display_"):
            display_changes[key[len("display_") :]] = value
        elif key.startswith("render_"):
            render_changes[key[len("render_") :]] = value
        else:
            data_changes[key] = value
    return data_changes, display_changes, render_changes


def _apply_volume_changes(data: Any, changes: dict) -> list[str]:
    data_changes, display_changes, render_changes = _split_volume_changes(changes)
    unsupported: list[str] = []
    for target, group in ((data, data_changes), (data.display, display_changes), (data.render, render_changes)):
        for key, value in group.items():
            if hasattr(target, key):
                setattr(target, key, value)
            else:
                unsupported.append(
                    ("display_" if group is display_changes else "render_" if group is render_changes else "") + key
                )
    return unsupported


def _verify_volume_changes(data: Any, changes: dict, unsupported: list[str]) -> None:
    data_changes, display_changes, render_changes = _split_volume_changes(changes)
    for target, group, prefix in (
        (data, data_changes, ""),
        (data.display, display_changes, "display_"),
        (data.render, render_changes, "render_"),
    ):
        for key, value in group.items():
            if prefix + key in unsupported:
                continue
            actual = getattr(target, key)
            if isinstance(value, float) and not _close(actual, value):
                raise RuntimeError(f"Volume property {prefix}{key} readback mismatch.")
            if isinstance(value, (int, bool, str)) and actual != value:
                raise RuntimeError(f"Volume property {prefix}{key} readback mismatch.")


def create_volume(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    if bpy.data.objects.get(name) is not None or name in bpy.data.volumes:
        return _error(f"Object or volume data-block already exists: {name}.", "name_exists", name=name)
    changes = _volume_changes(kwargs)
    before = _capture_selection(bpy)
    data = None
    obj = None
    try:
        data = bpy.data.volumes.new(name)
        unsupported = _apply_volume_changes(data, changes)
        _verify_volume_changes(data, changes, unsupported)
        obj = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(obj)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Created volume object {name}.",
            object=_object_summary(obj, bpy),
            volume=_volume_summary(data),
            unsupported_properties=unsupported,
        )
        return apply_readback(
            envelope,
            "native_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and obj.type == "VOLUME",
            expected=True,
            description=f"volume object {name} created and linked",
        )
    except Exception as exc:
        _owned_object_from_data(bpy, data, bpy.data.volumes, name)
        return skill_exception(exc, message=f"Failed to create volume object {name}.")


def set_volume_properties(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    obj = _object(bpy, name, ("VOLUME",), "Volume")
    data = obj.data
    changes = _volume_changes(kwargs)
    if not changes:
        return _error("No volume properties were provided.", "empty_update", name=name)
    before = _capture_selection(bpy)
    data_changes, display_changes, render_changes = _split_volume_changes(changes)
    previous_data = {key: getattr(data, key) for key in data_changes}
    previous_display = {key: getattr(data.display, key) for key in display_changes}
    previous_render = {key: getattr(data.render, key) for key in render_changes}
    try:
        unsupported = _apply_volume_changes(data, changes)
        _verify_volume_changes(data, changes, unsupported)
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Updated volume object {name}.",
            object=_object_summary(obj, bpy),
            volume=_volume_summary(data),
            unsupported_properties=unsupported,
        )
        return apply_readback(
            envelope,
            "native_readback",
            read=lambda: name in bpy.data.objects and obj.data is data and obj.type == "VOLUME",
            expected=True,
            description=f"volume properties read back on {name}",
        )
    except Exception as exc:
        # Resolve data.display and data.render fresh on rollback; Blender returns
        # ephemeral RNA wrappers whose id() is not stable across accesses.
        for target, group in ((data, previous_data), (data.display, previous_display), (data.render, previous_render)):
            for key, value in group.items():
                if hasattr(target, key):
                    setattr(target, key, value)
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to update volume object {name}.")


def relink_volume(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    filepath = _check_dirpath(kwargs.get("filepath"), "filepath")
    obj = _object(bpy, name, ("VOLUME",), "Volume")
    data = obj.data
    previous = data.filepath
    was_loaded = bool(data.grids.is_loaded)
    before = _capture_selection(bpy)
    try:
        data.filepath = filepath
        if data.filepath != filepath:
            raise RuntimeError("Volume filepath readback mismatch.")
        load_fn = getattr(data.grids, "load", None)
        if callable(load_fn):
            loaded = load_fn()
            error_message = getattr(data.grids, "error_message", "")
            if loaded is False or error_message:
                raise RuntimeError(f"OpenVDB grid load error: {error_message or 'load returned False'}")
        elif bool(data.grids.is_loaded) and getattr(data.grids, "error_message", ""):
            raise RuntimeError(f"OpenVDB grid load error: {data.grids.error_message}")
        _check_selection_unchanged(bpy, before)
        envelope = skill_success(
            f"Relinked volume {name} to a new filepath.",
            previous_filepath=previous,
            object=_object_summary(obj, bpy),
            volume=_volume_summary(data),
        )
        return apply_readback(
            envelope,
            "native_filepath_readback",
            read=lambda: data.filepath,
            expected=filepath,
            description=f"volume {name} filepath matches target",
        )
    except Exception as exc:
        data.filepath = previous
        if was_loaded:
            load_fn = getattr(data.grids, "load", None)
            if callable(load_fn):
                load_fn()
        _check_selection_unchanged(bpy, before)
        return skill_exception(exc, message=f"Failed to relink volume {name}.")


def inspect_typed_data(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    include_controls = _check_bool(kwargs.get("include_points", True), "include_points")
    max_grids = _check_int(kwargs.get("max_grids", _MAX_GRIDS), "max_grids", 1, _MAX_GRIDS)
    obj = _object(bpy, name, ("CURVE", "FONT", "META", "VOLUME"), "Typed data")
    data = obj.data
    summary = {"object": _object_summary(obj, bpy)}
    if obj.type == "CURVE":
        summary["curve"] = _curve_summary(data, include_points=include_controls)
    elif obj.type == "FONT":
        summary["text"] = _text_summary(data, data.font, include_body=include_controls)
    elif obj.type == "META":
        summary["metaball"] = _metaball_summary(data, include_elements=include_controls)
    else:
        volume = _volume_summary(data, include_grids=False)
        volume["grids"] = [{"name": grid.name, "data_type": grid.data_type} for grid in islice(data.grids, max_grids)]
        volume["grids_truncated"] = len(data.grids) > max_grids
        summary["volume"] = volume
    return skill_success(
        f"Inspected {obj.type.lower()} object {name}.",
        **summary,
    )


def convert_typed_data(bpy: Any, kwargs: dict) -> dict:
    name = _check_name(kwargs.get("name"))
    target = _check_enum(kwargs.get("target"), "target", _CONVERT_TARGETS)
    obj = _object(bpy, name, ("CURVE", "FONT", "META"), "Convertible")
    if obj.type not in _CONVERT_SOURCES.get(target, ()):
        return _error(
            f"Cannot convert {obj.type} object {name} to {target}.",
            "unsupported_conversion",
            name=name,
            source_type=obj.type,
            target=target,
        )
    source_type = obj.type
    source_data_name = obj.data.name
    if source_type == "META" and target == "MESH":
        family = _metaball_family_base(name)
        siblings = sorted(
            item.name
            for item in bpy.data.objects
            if item is not obj and item.type == "META" and _metaball_family_base(item.name) == family
        )
        if siblings:
            return _error(
                f"Cannot convert metaball {name}: multi-object family shares basis {family!r} ({', '.join(siblings)}).",
                "metaball_family_conflict",
                name=name,
                family=family,
                family_members=sorted([name] + siblings),
            )
    if source_type in ("CURVE", "FONT"):
        shared_objects = sorted(
            item.name for item in bpy.data.objects if item is not obj and getattr(item, "data", None) is obj.data
        )
        data_users = int(getattr(obj.data, "users", 1))
        if shared_objects or data_users > 1:
            return _error(
                f"Cannot convert {name}: data-block {source_data_name!r} is shared (users={data_users}).",
                "shared_datablock",
                name=name,
                data_name=source_data_name,
                shared_objects=shared_objects,
                data_users=data_users,
            )
    selected_names = {item.name for item in bpy.context.selected_objects}
    active_before = bpy.context.view_layer.objects.active
    active_name_before = active_before.name if active_before is not None else None
    # Blender replaces the source metaball object during metaball-to-mesh conversion;
    # exclude that removed source when verifying the rest of the host scene state.
    excluded = (name,) if source_type == "META" and target == "MESH" else ()
    before_selection = _capture_selection(bpy, excluded)
    created = None
    committed = False
    converted = None
    converted_summary = None
    mesh_summary = None
    error_result = None
    try:
        for item in bpy.context.selected_objects:
            item.select_set(False)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        _check_result(bpy.ops.object.convert(target=target))
        converted = bpy.data.objects.get(name)
        if converted is None:
            # Metaball conversion replaces the source object with a newly named mesh.
            active = bpy.context.view_layer.objects.active
            if (
                active is not None
                and active.type == target
                and active.name not in selected_names
                and active.data is not None
                and (active.data.name not in bpy.data.metaballs or bpy.data.metaballs[active.data.name].users == 0)
            ):
                converted = active
                created = converted
                committed = True
        elif converted.type == target and converted.data is not None:
            committed = True
        if source_type == "META" and target == "MESH" and bpy.data.objects.get(name) is None:
            committed = True
        if converted is None or converted.type != target or converted.data is None:
            raise RuntimeError(f"Conversion did not produce a {target} object for {name}.")
        if created is not None:
            converted.name = name
            created = converted
        mesh_summary = {
            "vertex_count": len(converted.data.vertices),
            "edge_count": len(converted.data.edges),
            "polygon_count": len(converted.data.polygons),
        }
        converted_summary = _object_summary(converted, bpy)
    except Exception as exc:
        if not committed and created is not None and created.name in bpy.data.objects:
            bpy.data.objects.remove(created, do_unlink=True)
        if committed:
            converted_name = converted.name if converted is not None and converted.name in bpy.data.objects else None
            error_result = skill_exception(
                exc,
                message=f"Converted {name} to {target}, but readback failed.",
                committed=True,
                name=name,
                previous_type=source_type,
                previous_data_name=source_data_name,
                converted_name=converted_name,
                target_type=target,
            )
        else:
            error_result = skill_exception(exc, message=f"Failed to convert {name} to {target}.")
    finally:
        for item in list(bpy.context.selected_objects):
            if item.name not in selected_names and item.name in bpy.data.objects:
                item.select_set(False)
        restored = [bpy.data.objects[n] for n in selected_names if n in bpy.data.objects]
        for item in restored:
            item.select_set(True)
        if active_name_before is not None and active_name_before in bpy.data.objects:
            bpy.context.view_layer.objects.active = bpy.data.objects[active_name_before]
        else:
            bpy.context.view_layer.objects.active = None
    if error_result is not None:
        return error_result
    try:
        _check_selection_unchanged(bpy, before_selection, excluded)
    except Exception as exc:
        return _error(
            f"Converted {name} to {target}, but host scene state changed unexpectedly: {exc}",
            "selection_restore_failed",
            committed=True,
            name=name,
            previous_type=source_type,
            previous_data_name=source_data_name,
            object=converted_summary,
            converted=converted.type,
            target_type=target,
            geometry=mesh_summary,
            restore_error=str(exc),
        )
    envelope = skill_success(
        f"Converted {name} from {source_type} to {target}.",
        name=name,
        previous_type=source_type,
        previous_data_name=source_data_name,
        object=converted_summary,
        converted=converted.type,
        target_type=target,
        geometry=mesh_summary,
    )
    return apply_readback(
        envelope,
        "native_type_readback",
        read=lambda: converted.type,
        expected=target,
        description=f"converted object {name} has type {target}",
    )
