"""Read-only Blender Grease Pencil inspection and capability-reporting helpers.

Python 3.7 syntax-compatible (Blender 2.83+) and free of top-level ``bpy``
imports so offline tests can exercise all helpers with deterministic Blender
doubles.

Legacy GPencil (Blender 3.x / ``GPENCIL``) and Grease Pencil v3 (Blender 4.3+ /
5.x / ``GREASEPENCIL``) differ in object types, layer naming, frame stroke
storage, stroke flags, point attributes, and conversion operators. Every helper
keeps those differences explicit via ``data_model`` and model-specific field
names rather than flattening them behind ambiguous labels.
"""

from __future__ import annotations

import itertools
from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from dcc_mcp_blender._datablock_identity import (
    format_blender_version,
    parse_blender_version,
)

DATA_MODEL_V3 = "grease_pencil_v3"
DATA_MODEL_LEGACY = "legacy_gpencil"
DATA_MODEL_NONE = "none"

LEGACY_OBJECT_TYPE = "GPENCIL"
V3_OBJECT_TYPE = "GREASEPENCIL"

SUPPORTED_READ_FIELDS: Dict[str, Dict[str, List[str]]] = {
    DATA_MODEL_LEGACY: {
        "object": ["name", "type", "material_slots", "layers", "active_layer", "active_frame"],
        "data_block": [
            "layers",
            "materials",
            "onion_factor",
            "onion_mode",
            "ghost_before_range",
            "ghost_after_range",
            "use_ghost_custom_colors",
            "before_color",
            "after_color",
            "use_onion_fade",
            "use_onion_loop",
            "onion_keyframe_type",
            "stroke_depth_order",
        ],
        "layer": [
            "info",
            "hide",
            "lock",
            "opacity",
            "blend_mode",
            "use_masks",
            "mask_layers",
            "use_onion_skinning",
            "use_lights",
            "pass_index",
            "channel_color",
            "select",
            "parent",
            "parent_bone",
            "active_frame",
            "frames",
        ],
        "frame": ["frame_number", "keyframe_type", "select", "strokes"],
        "stroke": [
            "material_index",
            "use_cyclic",
            "display_mode",
            "line_width",
            "hardness",
            "select",
            "points",
        ],
        "point": [
            "co",
            "pressure",
            "strength",
            "delta_time",
            "select",
            "vertex_color",
            "uv_factor",
            "uv_rotation",
        ],
    },
    DATA_MODEL_V3: {
        "object": ["name", "type", "material_slots", "layers", "layer_groups", "active_layer", "active_frame"],
        "data_block": [
            "layers",
            "layer_groups",
            "materials",
            "onion_factor",
            "onion_mode",
            "ghost_before_range",
            "ghost_after_range",
            "use_ghost_custom_colors",
            "before_color",
            "after_color",
            "use_onion_fade",
            "use_onion_loop",
            "onion_keyframe_type",
            "stroke_depth_order",
        ],
        "layer": [
            "name",
            "hide",
            "lock",
            "lock_frame",
            "opacity",
            "blend_mode",
            "use_masks",
            "mask_layers",
            "use_onion_skinning",
            "use_lights",
            "pass_index",
            "channel_color",
            "select",
            "parent",
            "parent_bone",
            "parent_group",
            "viewlayer_render",
            "ignore_locked_materials",
            "radius_offset",
            "tint_color",
            "tint_factor",
            "current_frame",
            "frames",
        ],
        "layer_group": [
            "name",
            "hide",
            "lock",
            "use_masks",
            "use_onion_skinning",
            "color_tag",
            "is_expanded",
            "select",
            "parent_group",
            "children",
        ],
        "frame": ["frame_number", "keyframe_type", "select", "drawing"],
        "drawing": ["strokes", "attributes", "color_attributes"],
        "stroke": [
            "material_index",
            "cyclic",
            "curve_type",
            "hide_stroke",
            "select",
            "start_cap",
            "end_cap",
            "softness",
            "fill_color",
            "fill_opacity",
            "points",
        ],
        "point": [
            "position",
            "radius",
            "opacity",
            "rotation",
            "delta_time",
            "select",
            "vertex_color",
        ],
    },
    DATA_MODEL_NONE: {},
}

_DEFAULT_MAX_STROKES = 100
_DEFAULT_MAX_POINTS_PER_STROKE = 64
_DEFAULT_MAX_ATTRIBUTES = 64
_MAX_ALLOWED_STROKES = 2000
_MAX_ALLOWED_POINTS = 1024


def _safe_list_rgba_or_vec(value: Any) -> Optional[List[float]]:
    if value is None:
        return None
    try:
        return [round(float(v), 6) for v in value]
    except Exception:
        return None


def _safe_len(obj: Any) -> int:
    if obj is None:
        return 0
    try:
        return len(obj)
    except Exception:
        return 0


def _rna_identifier(obj: Any) -> Optional[str]:
    bl_rna = getattr(obj, "bl_rna", None)
    if bl_rna is None:
        return None
    ident = getattr(bl_rna, "identifier", None)
    return str(ident) if ident else None


def _object_type_enum_items(bpy_mod: Any) -> Optional[List[str]]:
    types_mod = getattr(bpy_mod, "types", None)
    obj_cls = getattr(types_mod, "Object", None)
    bl_rna = getattr(obj_cls, "bl_rna", None)
    props = getattr(bl_rna, "properties", None)
    if props is None:
        return None
    try:
        type_prop = props["type"] if isinstance(props, dict) or hasattr(props, "__getitem__") else None
    except Exception:
        type_prop = None
    enum_items = getattr(type_prop, "enum_items", None)
    if enum_items is None:
        return None
    items: List[str] = []
    for item in enum_items:
        ident = getattr(item, "identifier", None)
        if ident:
            items.append(str(ident))
    return items


def _has_op(ops_namespace: Any, op_name: str) -> bool:
    if ops_namespace is None:
        return False
    try:
        # Check dir() only: Blender bpy.ops sub-modules lazily return callable
        # proxies for arbitrary attribute names via __getattr__.
        return op_name in set(dir(ops_namespace))
    except Exception:
        return False


def _get_convert_targets(bpy_mod: Any) -> List[str]:
    object_ops = getattr(getattr(bpy_mod, "ops", None), "object", None)
    convert_op = getattr(object_ops, "convert", None)
    get_rna_type = getattr(convert_op, "get_rna_type", None)
    if not callable(get_rna_type):
        return []
    try:
        rna = get_rna_type()
        props = getattr(rna, "properties", None)
        target_prop = props["target"] if props is not None else None
        enum_items = getattr(target_prop, "enum_items", None)
        if enum_items is None:
            return []
        return [str(item.identifier) for item in enum_items if getattr(item, "identifier", None)]
    except Exception:
        return []


def _detect_host_data_models(bpy_mod: Any) -> Tuple[str, List[str]]:
    """Return ``(primary_data_model, available_data_models)`` for *bpy_mod*."""
    available: List[str] = []
    data_mod = getattr(bpy_mod, "data", None)

    enum_items = _object_type_enum_items(bpy_mod)
    if enum_items is not None:
        if V3_OBJECT_TYPE in enum_items:
            available.append(DATA_MODEL_V3)
        if LEGACY_OBJECT_TYPE in enum_items:
            available.append(DATA_MODEL_LEGACY)

    if data_mod is not None:
        if hasattr(data_mod, "grease_pencils_v3") and DATA_MODEL_V3 not in available:
            available.append(DATA_MODEL_V3)
        gp_coll = getattr(data_mod, "grease_pencils", None)
        if gp_coll is not None:
            ident = _rna_identifier(gp_coll)
            if ident == "BlendDataGreasePencilsV3":
                if DATA_MODEL_V3 not in available:
                    available.append(DATA_MODEL_V3)
            elif ident == "BlendDataGreasePencils":
                if DATA_MODEL_LEGACY not in available:
                    available.append(DATA_MODEL_LEGACY)
            elif not available:
                # Inspect objects/version when a minimal double omits bl_rna.
                version = parse_blender_version(bpy_mod)
                if version >= (4, 3, 0):
                    available.append(DATA_MODEL_V3)
                elif version >= (2, 80, 0):
                    available.append(DATA_MODEL_LEGACY)

    # Also inspect existing scene objects in case a double exposes only bpy.data.objects.
    if data_mod is not None:
        for obj in getattr(data_mod, "objects", None) or ():
            obj_type = getattr(obj, "type", None)
            if obj_type == V3_OBJECT_TYPE and DATA_MODEL_V3 not in available:
                available.append(DATA_MODEL_V3)
            elif obj_type == LEGACY_OBJECT_TYPE and DATA_MODEL_LEGACY not in available:
                available.append(DATA_MODEL_LEGACY)

    if DATA_MODEL_V3 in available:
        return DATA_MODEL_V3, available
    if DATA_MODEL_LEGACY in available:
        return DATA_MODEL_LEGACY, available
    return DATA_MODEL_NONE, []


def _detect_conversion_operators(bpy_mod: Any) -> Dict[str, Any]:
    """Report available Grease Pencil conversion operators without invoking them."""
    ops = getattr(bpy_mod, "ops", None)
    object_ops = getattr(ops, "object", None)
    gpencil_ops = getattr(ops, "gpencil", None)
    v3_ops = getattr(ops, "grease_pencil", None)

    has_object_convert = _has_op(object_ops, "convert")
    convert_targets = _get_convert_targets(bpy_mod) if has_object_convert else []
    has_legacy_convert = _has_op(gpencil_ops, "convert")
    has_v3_convert_curve_type = _has_op(v3_ops, "convert_curve_type")

    # Note: Blender 5.x still keeps bpy.ops.gpencil for annotations only.
    has_legacy_object_ops = any(
        _has_op(gpencil_ops, name) for name in ("layer_add", "draw", "convert", "stroke_smooth")
    )
    has_v3_object_ops = any(_has_op(v3_ops, name) for name in ("layer_add", "layer_group_add", "convert_curve_type"))

    return {
        "object_convert": {
            "available": has_object_convert,
            "operator": "bpy.ops.object.convert",
            "targets": convert_targets,
        },
        "legacy_gpencil_convert": {
            "available": has_legacy_convert,
            "operator": "bpy.ops.gpencil.convert",
        },
        "v3_convert_curve_type": {
            "available": has_v3_convert_curve_type,
            "operator": "bpy.ops.grease_pencil.convert_curve_type",
        },
        "any_available": bool(has_object_convert or has_legacy_convert or has_v3_convert_curve_type),
        "namespaces": {
            "bpy_ops_gpencil_present": gpencil_ops is not None,
            "bpy_ops_gpencil_has_object_ops": has_legacy_object_ops,
            "bpy_ops_grease_pencil_present": v3_ops is not None,
            "bpy_ops_grease_pencil_has_object_ops": has_v3_object_ops,
        },
    }


def _object_data_model(obj: Any) -> Optional[str]:
    obj_type = getattr(obj, "type", None)
    if obj_type == V3_OBJECT_TYPE:
        return DATA_MODEL_V3
    if obj_type == LEGACY_OBJECT_TYPE:
        return DATA_MODEL_LEGACY
    return None


def _layer_name(layer: Any, data_model: str) -> Tuple[str, str]:
    """Return ``(name, name_source)`` keeping legacy ``info`` vs v3 ``name`` explicit."""
    if data_model == DATA_MODEL_LEGACY:
        if hasattr(layer, "info"):
            return str(getattr(layer, "info") or ""), "info"
        return str(getattr(layer, "name", "") or ""), "name"
    if hasattr(layer, "name"):
        return str(getattr(layer, "name") or ""), "name"
    return str(getattr(layer, "info", "") or ""), "info"


def _active_layer_of(gp_data: Any) -> Any:
    layers = getattr(gp_data, "layers", None)
    if layers is None:
        return None
    active = getattr(layers, "active", None)
    if active is not None:
        return active
    active_index = getattr(layers, "active_index", None)
    if isinstance(active_index, int):
        try:
            layer_list = list(layers)
            if 0 <= active_index < len(layer_list):
                return layer_list[active_index]
        except Exception:
            return None
    return None


def _active_frame_of(layer: Any, data_model: str) -> Any:
    if layer is None:
        return None
    if data_model == DATA_MODEL_V3:
        current_frame = getattr(layer, "current_frame", None)
        if callable(current_frame):
            try:
                return current_frame()
            except Exception:
                return None
        return current_frame
    return getattr(layer, "active_frame", None)


def _reiterable_collection(coll: Any) -> Any:
    if coll is None:
        return ()
    if hasattr(coll, "__len__"):
        return coll
    return list(coll)


def _frame_strokes_and_storage(frame: Any, data_model: str) -> Tuple[Any, str]:
    if frame is None:
        return (), "none"
    if data_model == DATA_MODEL_V3:
        drawing = getattr(frame, "drawing", None)
        if drawing is not None:
            strokes = getattr(drawing, "strokes", None)
            return _reiterable_collection(strokes), "frame.drawing.strokes"
        return (), "frame.drawing.strokes"
    strokes = getattr(frame, "strokes", None)
    return _reiterable_collection(strokes), "frame.strokes"


def _extract_onion_skin(gp_data: Any) -> Dict[str, Any]:
    fields = (
        "onion_factor",
        "onion_mode",
        "ghost_before_range",
        "ghost_after_range",
        "use_ghost_custom_colors",
        "before_color",
        "after_color",
        "use_onion_fade",
        "use_onion_loop",
        "onion_keyframe_type",
        "stroke_depth_order",
    )
    settings: Dict[str, Any] = {}
    for field in fields:
        if hasattr(gp_data, field):
            raw = getattr(gp_data, field)
            if field in ("before_color", "after_color"):
                settings[field] = _safe_list_rgba_or_vec(raw)
            else:
                settings[field] = raw
    return {
        "supported": bool(settings),
        "settings": settings,
    }


def _extract_masks(layer: Any) -> List[Dict[str, Any]]:
    mask_layers = getattr(layer, "mask_layers", None)
    if mask_layers is None:
        return []
    result: List[Dict[str, Any]] = []
    for mask in mask_layers:
        result.append(
            {
                "name": str(getattr(mask, "name", "") or ""),
                "hide": getattr(mask, "hide", None),
                "invert": getattr(mask, "invert", None),
            }
        )
    return result


def _extract_layer_groups(gp_data: Any, data_model: str) -> Dict[str, Any]:
    if data_model != DATA_MODEL_V3:
        return {
            "supported": False,
            "groups": [],
        }
    groups_coll = getattr(gp_data, "layer_groups", None)
    if groups_coll is None:
        return {
            "supported": False,
            "groups": [],
        }
    groups: List[Dict[str, Any]] = []
    for order_index, group in enumerate(groups_coll):
        parent_group = getattr(group, "parent_group", None)
        children_raw = getattr(group, "children", None)
        if children_raw is None:
            # Blender 4.3-5.0 (including 4.5 LTS) lacks GreasePencilLayerGroup.children.
            child_names: Optional[List[str]] = None
        else:
            child_names = [
                str(getattr(child, "name", "") or getattr(child, "info", "") or "") for child in children_raw
            ]
        groups.append(
            {
                "name": str(getattr(group, "name", "") or ""),
                "order_index": order_index,
                "hide": getattr(group, "hide", None),
                "lock": getattr(group, "lock", None),
                "select": getattr(group, "select", None),
                "use_masks": getattr(group, "use_masks", None),
                "use_onion_skinning": getattr(group, "use_onion_skinning", None),
                "color_tag": getattr(group, "color_tag", None),
                "is_expanded": getattr(group, "is_expanded", None),
                "parent_group": str(getattr(parent_group, "name", "") or "") if parent_group is not None else None,
                "children": child_names,
            }
        )
    return {
        "supported": True,
        "groups": groups,
    }


def _extract_drawing_attributes(drawing: Any, max_attributes: int = _DEFAULT_MAX_ATTRIBUTES) -> Dict[str, Any]:
    if drawing is None:
        return {"supported": False, "attributes": [], "color_attributes": [], "truncated": False}

    def _summarize_attr_coll(coll: Any) -> Tuple[List[Dict[str, Any]], bool]:
        if coll is None:
            return [], False
        items = list(coll)
        truncated = len(items) > max_attributes
        summaries: List[Dict[str, Any]] = []
        for attr in items[:max_attributes]:
            summaries.append(
                {
                    "name": str(getattr(attr, "name", "") or ""),
                    "data_type": getattr(attr, "data_type", None),
                    "domain": getattr(attr, "domain", None),
                    "length": _safe_len(getattr(attr, "data", None)),
                }
            )
        return summaries, truncated

    attrs, attrs_trunc = _summarize_attr_coll(getattr(drawing, "attributes", None))
    color_attrs, color_trunc = _summarize_attr_coll(getattr(drawing, "color_attributes", None))
    return {
        "supported": True,
        "attributes": attrs,
        "color_attributes": color_attrs,
        "truncated": bool(attrs_trunc or color_trunc),
    }


def _extract_point_summary(
    points: Any,
    data_model: str,
    *,
    include_points: bool,
    max_points: int,
) -> Dict[str, Any]:
    points_coll = () if points is None else points
    total_points = _safe_len(points_coll)
    if not include_points or max_points <= 0:
        return {
            "total_points": total_points,
            "returned_points": 0,
            "truncated": total_points > 0,
            "samples": [],
        }

    limited = itertools.islice(points_coll, max_points)
    samples: List[Dict[str, Any]] = []
    for idx, pt in enumerate(limited):
        if data_model == DATA_MODEL_V3:
            sample: Dict[str, Any] = {
                "index": idx,
                "position": _safe_list_rgba_or_vec(getattr(pt, "position", None)),
                "radius": getattr(pt, "radius", None),
                "opacity": getattr(pt, "opacity", None),
                "rotation": getattr(pt, "rotation", None),
                "delta_time": getattr(pt, "delta_time", None),
                "select": getattr(pt, "select", None),
                "vertex_color": _safe_list_rgba_or_vec(getattr(pt, "vertex_color", None)),
            }
        else:
            sample = {
                "index": idx,
                "co": _safe_list_rgba_or_vec(getattr(pt, "co", None)),
                "pressure": getattr(pt, "pressure", None),
                "strength": getattr(pt, "strength", None),
                "delta_time": getattr(pt, "delta_time", None),
                "select": getattr(pt, "select", None),
                "vertex_color": _safe_list_rgba_or_vec(getattr(pt, "vertex_color", None)),
                "uv_factor": getattr(pt, "uv_factor", None),
                "uv_rotation": getattr(pt, "uv_rotation", None),
            }
        samples.append(sample)

    return {
        "total_points": total_points,
        "returned_points": len(samples),
        "truncated": total_points > len(samples),
        "samples": samples,
    }


def _extract_stroke_summary(
    stroke: Any,
    data_model: str,
    index: int,
    *,
    include_points: bool,
    max_points: int,
) -> Dict[str, Any]:
    points = _reiterable_collection(getattr(stroke, "points", None))
    point_summary = _extract_point_summary(
        points,
        data_model,
        include_points=include_points,
        max_points=max_points,
    )
    base: Dict[str, Any] = {
        "index": index,
        "material_index": getattr(stroke, "material_index", None),
        "select": getattr(stroke, "select", None),
        "point_count": point_summary["total_points"],
        "points": point_summary,
    }
    if data_model == DATA_MODEL_V3:
        base.update(
            {
                "cyclic": getattr(stroke, "cyclic", None),
                "curve_type": getattr(stroke, "curve_type", None),
                "hide_stroke": getattr(stroke, "hide_stroke", None),
                "start_cap": getattr(stroke, "start_cap", None),
                "end_cap": getattr(stroke, "end_cap", None),
                "softness": getattr(stroke, "softness", None),
                "fill_opacity": getattr(stroke, "fill_opacity", None),
                "fill_color": _safe_list_rgba_or_vec(getattr(stroke, "fill_color", None)),
            }
        )
    else:
        base.update(
            {
                "use_cyclic": getattr(stroke, "use_cyclic", None),
                "display_mode": getattr(stroke, "display_mode", None),
                "line_width": getattr(stroke, "line_width", None),
                "hardness": getattr(stroke, "hardness", None),
            }
        )
    return base


def _extract_layer_summary(
    layer: Any,
    data_model: str,
    order_index: int,
    *,
    is_active: bool,
    include_geometry_counts: bool = True,
) -> Dict[str, Any]:
    name, name_source = _layer_name(layer, data_model)
    frames = list(getattr(layer, "frames", None) or ())
    frame_numbers: List[int] = []
    stroke_count = 0
    point_count = 0
    for frame in frames:
        fn = getattr(frame, "frame_number", None)
        if fn is not None:
            frame_numbers.append(int(fn))
        if include_geometry_counts:
            strokes, _ = _frame_strokes_and_storage(frame, data_model)
            stroke_count += _safe_len(strokes)
            for stroke in strokes:
                point_count += _safe_len(getattr(stroke, "points", None))

    active_frame = _active_frame_of(layer, data_model)
    active_frame_number: Optional[int] = None
    if active_frame is not None:
        active_fn = getattr(active_frame, "frame_number", None)
        if active_fn is not None:
            active_frame_number = int(active_fn)
    parent = getattr(layer, "parent", None)
    parent_group = getattr(layer, "parent_group", None) if data_model == DATA_MODEL_V3 else None

    summary: Dict[str, Any] = {
        "name": name,
        "name_source": name_source,
        "order_index": order_index,
        "is_active": is_active,
        "hide": getattr(layer, "hide", None),
        "lock": getattr(layer, "lock", None),
        "select": getattr(layer, "select", None),
        "opacity": getattr(layer, "opacity", None),
        "blend_mode": getattr(layer, "blend_mode", None),
        "use_masks": getattr(layer, "use_masks", None),
        "masks": _extract_masks(layer),
        "use_onion_skinning": getattr(layer, "use_onion_skinning", None),
        "use_lights": getattr(layer, "use_lights", None),
        "pass_index": getattr(layer, "pass_index", None),
        "channel_color": _safe_list_rgba_or_vec(getattr(layer, "channel_color", None)),
        "parent": str(getattr(parent, "name", "") or "") if parent is not None else None,
        "parent_bone": getattr(layer, "parent_bone", None),
        "active_frame_number": active_frame_number,
        "frame_count": len(frames),
        "frame_numbers": frame_numbers,
        "stroke_count": stroke_count,
        "point_count": point_count,
    }
    if data_model == DATA_MODEL_V3:
        summary.update(
            {
                "lock_frame": getattr(layer, "lock_frame", None),
                "parent_group": str(getattr(parent_group, "name", "") or "") if parent_group is not None else None,
                "viewlayer_render": getattr(layer, "viewlayer_render", None),
                "ignore_locked_materials": getattr(layer, "ignore_locked_materials", None),
                "radius_offset": getattr(layer, "radius_offset", None),
                "tint_color": _safe_list_rgba_or_vec(getattr(layer, "tint_color", None)),
                "tint_factor": getattr(layer, "tint_factor", None),
            }
        )
    return summary


def _find_gp_object(bpy_mod: Any, object_name: str) -> Tuple[Any, Optional[str], Optional[Dict[str, Any]]]:
    data_mod = getattr(bpy_mod, "data", None)
    objects = getattr(data_mod, "objects", None)
    if objects is None:
        return None, None, skill_error("Blender objects unavailable", "bpy.data.objects is missing.")
    obj = objects.get(object_name) if hasattr(objects, "get") else None
    if obj is None:
        for candidate in objects:
            if getattr(candidate, "name", None) == object_name:
                obj = candidate
                break
    if obj is None:
        host_model, _ = _detect_host_data_models(bpy_mod)
        return (
            None,
            None,
            skill_error(
                "Object not found",
                "No Blender object named '{}'.".format(object_name),
                object_name=object_name,
                data_model=host_model,
            ),
        )

    data_model = _object_data_model(obj)
    if data_model is None:
        host_model, _ = _detect_host_data_models(bpy_mod)
        return (
            None,
            None,
            skill_error(
                "Not a Grease Pencil object",
                "Object '{}' has type '{}', expected '{}' or '{}'.".format(
                    object_name,
                    getattr(obj, "type", None),
                    LEGACY_OBJECT_TYPE,
                    V3_OBJECT_TYPE,
                ),
                object_name=object_name,
                object_type=getattr(obj, "type", None),
                data_model=host_model,
            ),
        )

    if getattr(obj, "data", None) is None:
        return (
            None,
            None,
            skill_error(
                "Grease Pencil data missing",
                "Object '{}' has no attached Grease Pencil data-block.".format(object_name),
                object_name=object_name,
                data_model=data_model,
            ),
        )
    return obj, data_model, None


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < minimum:
        return minimum
    if parsed > maximum:
        return maximum
    return parsed


def get_grease_pencil_capabilities() -> dict:
    """Report Blender version, available Grease Pencil data model, read fields, and conversion ops."""
    try:
        import bpy

        data_model, available_models = _detect_host_data_models(bpy)
        conversion_ops = _detect_conversion_operators(bpy)
        read_fields = SUPPORTED_READ_FIELDS.get(data_model, {})
        read_fields_by_model = {
            model: SUPPORTED_READ_FIELDS[model] for model in available_models if model in SUPPORTED_READ_FIELDS
        }

        return skill_success(
            "Detected Grease Pencil capability model: {}".format(data_model),
            blender_version=format_blender_version(bpy),
            data_model=data_model,
            available_data_models=available_models,
            object_types={
                DATA_MODEL_LEGACY: LEGACY_OBJECT_TYPE,
                DATA_MODEL_V3: V3_OBJECT_TYPE,
            },
            supported_read_fields=read_fields,
            supported_read_fields_by_model=read_fields_by_model,
            layer_groups_supported=data_model == DATA_MODEL_V3,
            drawing_attributes_supported=data_model == DATA_MODEL_V3,
            conversion_operators=conversion_ops,
        )
    except Exception as exc:
        return skill_exception(exc)


def list_grease_pencil_objects() -> dict:
    """List Grease Pencil objects with explicit data-model tag, counts, and active summary."""
    try:
        import bpy

        host_model, available_models = _detect_host_data_models(bpy)
        objects_coll = getattr(getattr(bpy, "data", None), "objects", None) or ()
        entries: List[Dict[str, Any]] = []

        for obj in objects_coll:
            obj_model = _object_data_model(obj)
            if obj_model is None:
                continue
            gp_data = getattr(obj, "data", None)
            layers = list(getattr(gp_data, "layers", None) or ()) if gp_data is not None else []
            material_slots = getattr(obj, "material_slots", None)
            active_layer = _active_layer_of(gp_data) if gp_data is not None else None
            active_layer_name: Optional[str] = None
            active_layer_name_source: Optional[str] = None
            active_frame_number: Optional[int] = None
            if active_layer is not None:
                active_layer_name, active_layer_name_source = _layer_name(active_layer, obj_model)
                active_frame = _active_frame_of(active_layer, obj_model)
                if active_frame is not None and getattr(active_frame, "frame_number", None) is not None:
                    active_frame_number = int(getattr(active_frame, "frame_number"))

            entries.append(
                {
                    "name": str(getattr(obj, "name", "") or ""),
                    "object_type": getattr(obj, "type", None),
                    "data_model": obj_model,
                    "data_name": str(getattr(gp_data, "name", "") or "") if gp_data is not None else None,
                    "layer_count": len(layers),
                    "layer_group_count": (
                        _safe_len(getattr(gp_data, "layer_groups", None))
                        if obj_model == DATA_MODEL_V3 and gp_data is not None
                        else 0
                    ),
                    "material_slot_count": _safe_len(material_slots),
                    "active_layer_name": active_layer_name,
                    "active_layer_name_source": active_layer_name_source,
                    "active_frame_number": active_frame_number,
                }
            )

        return skill_success(
            "Found {} Grease Pencil object(s)".format(len(entries)),
            blender_version=format_blender_version(bpy),
            data_model=host_model,
            available_data_models=available_models,
            object_count=len(entries),
            objects=entries,
        )
    except Exception as exc:
        return skill_exception(exc)


def inspect_grease_pencil_object(object_name: str) -> dict:
    """Inspect layers, layer groups (v3), onion skin, masks, frames, and counts for an object."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        active_layer = _active_layer_of(gp_data)
        layers_raw = list(getattr(gp_data, "layers", None) or ())
        layer_summaries: List[Dict[str, Any]] = []
        total_frames = 0
        total_strokes = 0
        total_points = 0
        for order_index, layer in enumerate(layers_raw):
            summary = _extract_layer_summary(
                layer,
                data_model,
                order_index,
                is_active=(layer is active_layer),
            )
            layer_summaries.append(summary)
            total_frames += summary["frame_count"]
            total_strokes += summary["stroke_count"]
            total_points += summary["point_count"]

        layer_groups = _extract_layer_groups(gp_data, data_model)
        onion_skin = _extract_onion_skin(gp_data)
        material_slots = [
            {
                "index": idx,
                "name": str(getattr(getattr(slot, "material", None), "name", "") or getattr(slot, "name", "") or ""),
            }
            for idx, slot in enumerate(getattr(obj, "material_slots", None) or ())
        ]

        return skill_success(
            "Inspected {} object '{}'".format(data_model, object_name),
            blender_version=format_blender_version(bpy),
            object_name=str(getattr(obj, "name", object_name)),
            object_type=getattr(obj, "type", None),
            data_model=data_model,
            data_name=str(getattr(gp_data, "name", "") or ""),
            counts={
                "layers": len(layer_summaries),
                "layer_groups": len(layer_groups["groups"]),
                "material_slots": len(material_slots),
                "frames": total_frames,
                "strokes": total_strokes,
                "points": total_points,
            },
            material_slots=material_slots,
            onion_skin=onion_skin,
            layer_groups=layer_groups,
            layers=layer_summaries,
        )
    except Exception as exc:
        return skill_exception(exc)


def inspect_grease_pencil_layer(
    object_name: str,
    layer_name: str,
    frame_number: Optional[int] = None,
    max_strokes: int = _DEFAULT_MAX_STROKES,
    max_points_per_stroke: int = _DEFAULT_MAX_POINTS_PER_STROKE,
    include_points: bool = True,
) -> dict:
    """Inspect frames, strokes, and bounded point/attribute summaries for a named layer."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        active_layer = _active_layer_of(gp_data)
        layers_raw = list(getattr(gp_data, "layers", None) or ())
        target_layer = None
        target_order_index = -1
        for order_index, layer in enumerate(layers_raw):
            name, _ = _layer_name(layer, data_model)
            if name == layer_name:
                target_layer = layer
                target_order_index = order_index
                break

        if target_layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' ({}) has no layer named '{}'.".format(object_name, data_model, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        bounded_max_strokes = _clamp_int(max_strokes, _DEFAULT_MAX_STROKES, 0, _MAX_ALLOWED_STROKES)
        bounded_max_points = _clamp_int(max_points_per_stroke, _DEFAULT_MAX_POINTS_PER_STROKE, 0, _MAX_ALLOWED_POINTS)

        frames_raw = list(getattr(target_layer, "frames", None) or ())
        if frame_number is not None:
            target_fn = int(frame_number)
            selected_frames = [
                f
                for f in frames_raw
                if getattr(f, "frame_number", None) is not None and int(getattr(f, "frame_number")) == target_fn
            ]
            if not selected_frames:
                return skill_error(
                    "Frame not found",
                    "Layer '{}' on object '{}' ({}) has no frame {}.".format(
                        layer_name,
                        object_name,
                        data_model,
                        target_fn,
                    ),
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=target_fn,
                    data_model=data_model,
                )
        else:
            selected_frames = frames_raw

        layer_summary = _extract_layer_summary(
            target_layer,
            data_model,
            target_order_index,
            is_active=(target_layer is active_layer),
            include_geometry_counts=(frame_number is not None),
        )

        frame_summaries: List[Dict[str, Any]] = []
        total_strokes = 0
        total_points = 0
        for frame in selected_frames:
            strokes_raw, storage_kind = _frame_strokes_and_storage(frame, data_model)
            stroke_total = _safe_len(strokes_raw)
            point_total = sum(_safe_len(getattr(s, "points", None)) for s in strokes_raw)
            total_strokes += stroke_total
            total_points += point_total

            limited_strokes = itertools.islice(strokes_raw, bounded_max_strokes) if bounded_max_strokes > 0 else ()
            stroke_summaries = [
                _extract_stroke_summary(
                    stroke,
                    data_model,
                    idx,
                    include_points=bool(include_points),
                    max_points=bounded_max_points,
                )
                for idx, stroke in enumerate(limited_strokes)
            ]

            raw_fn = getattr(frame, "frame_number", None)
            frame_entry: Dict[str, Any] = {
                "frame_number": int(raw_fn) if raw_fn is not None else None,
                "keyframe_type": getattr(frame, "keyframe_type", None),
                "select": getattr(frame, "select", None),
                "stroke_storage": storage_kind,
                "stroke_count": stroke_total,
                "returned_stroke_count": len(stroke_summaries),
                "strokes_truncated": stroke_total > len(stroke_summaries),
                "point_count": point_total,
                "strokes": stroke_summaries,
            }
            if data_model == DATA_MODEL_V3:
                frame_entry["drawing_attributes"] = _extract_drawing_attributes(getattr(frame, "drawing", None))
            else:
                frame_entry["drawing_attributes"] = {
                    "supported": False,
                    "attributes": [],
                    "color_attributes": [],
                    "truncated": False,
                }
            frame_summaries.append(frame_entry)

        if frame_number is None:
            layer_summary["stroke_count"] = total_strokes
            layer_summary["point_count"] = total_points

        return skill_success(
            "Inspected layer '{}' on {} object '{}'".format(layer_name, data_model, object_name),
            blender_version=format_blender_version(bpy),
            object_name=str(getattr(obj, "name", object_name)),
            object_type=getattr(obj, "type", None),
            data_model=data_model,
            layer=layer_summary,
            bounds={
                "max_strokes": bounded_max_strokes,
                "max_points_per_stroke": bounded_max_points,
                "include_points": bool(include_points),
            },
            counts={
                "frames": len(frame_summaries),
                "strokes": total_strokes,
                "points": total_points,
            },
            frames=frame_summaries,
        )
    except Exception as exc:
        return skill_exception(exc)
