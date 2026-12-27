"""Typed Blender Grease Pencil authoring, mutation, material, onion-skin, and conversion helpers.

Python 3.7 syntax-compatible (Blender 2.83+) and free of top-level ``bpy``
imports so offline tests can exercise all helpers with deterministic Blender
doubles.

Legacy GPencil (Blender 3.x / ``GPENCIL``) and Grease Pencil v3 (Blender 4.3+ /
5.x / ``GREASEPENCIL``) differ in object types, layer naming, frame stroke
storage, stroke flags, point attributes, layer groups, and conversion
operators. Every helper keeps those differences explicit via ``data_model``
and model-specific field names rather than hiding them behind ambiguous
behavior.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from dcc_mcp_blender._grease_pencil_ops import (
    DATA_MODEL_LEGACY,
    DATA_MODEL_NONE,
    DATA_MODEL_V3,
    LEGACY_OBJECT_TYPE,
    V3_OBJECT_TYPE,
    _active_frame_of,
    _detect_conversion_operators,
    _detect_host_data_models,
    _extract_onion_skin,
    _find_gp_object,
    _frame_strokes_and_storage,
    _has_op,
    _layer_name,
    _reiterable_collection,
    _safe_len,
)

MAX_STROKE_POINTS = 1024
MAX_POINT_EDITS = 1024
VALID_FRAME_ACTIONS = ("create", "select", "duplicate", "delete")
VALID_CONVERT_TARGETS = ("MESH", "CURVE")
VALID_ORDER_MOVES = ("UP", "DOWN")


def _scene_gp_object_count(bpy_mod: Any) -> int:
    data_mod = getattr(bpy_mod, "data", None)
    objects = getattr(data_mod, "objects", None) or ()
    count = 0
    for obj in objects:
        if getattr(obj, "type", None) in (LEGACY_OBJECT_TYPE, V3_OBJECT_TYPE):
            count += 1
    return count


def _count_gp_geometry(gp_data: Any, data_model: str) -> Dict[str, int]:
    """Return ``layer_count``, ``frame_count``, ``stroke_count``, ``point_count`` for *gp_data*."""
    layers = list(getattr(gp_data, "layers", None) or ())
    frame_count = 0
    stroke_count = 0
    point_count = 0
    for layer in layers:
        frames = list(getattr(layer, "frames", None) or ())
        frame_count += len(frames)
        for frame in frames:
            strokes, _ = _frame_strokes_and_storage(frame, data_model)
            stroke_count += _safe_len(strokes)
            for stroke in strokes:
                point_count += _safe_len(getattr(stroke, "points", None))
    return {
        "layer_count": len(layers),
        "frame_count": frame_count,
        "stroke_count": stroke_count,
        "point_count": point_count,
    }


def _readback_counts(bpy_mod: Any, gp_data: Any, data_model: str) -> Dict[str, int]:
    counts = _count_gp_geometry(gp_data, data_model)
    counts["object_count"] = _scene_gp_object_count(bpy_mod)
    return counts


def _find_layer(gp_data: Any, layer_name: str, data_model: str) -> Tuple[Any, int]:
    layers = list(getattr(gp_data, "layers", None) or ())
    for idx, layer in enumerate(layers):
        name, _ = _layer_name(layer, data_model)
        if name == layer_name:
            return layer, idx
    return None, -1


def _find_layer_group(gp_data: Any, group_name: str) -> Any:
    groups = getattr(gp_data, "layer_groups", None)
    if groups is None:
        return None
    for group in groups:
        if str(getattr(group, "name", "") or "") == group_name:
            return group
    return None


def _find_frame(layer: Any, frame_number: int) -> Any:
    frames = getattr(layer, "frames", None) or ()
    target = int(frame_number)
    for frame in frames:
        if int(getattr(frame, "frame_number", -999999)) == target:
            return frame
    return None


def _resolve_target_frame(layer: Any, data_model: str, frame_number: Optional[int]) -> Any:
    if frame_number is not None:
        return _find_frame(layer, int(frame_number))
    return _active_frame_of(layer, data_model)


def _link_object_to_scene(bpy_mod: Any, obj: Any, collection_name: Optional[str] = None) -> None:
    data_mod = getattr(bpy_mod, "data", None)
    context_mod = getattr(bpy_mod, "context", None)
    target_coll = None
    if collection_name:
        collections = getattr(data_mod, "collections", None)
        if collections is not None and hasattr(collections, "get"):
            target_coll = collections.get(collection_name)
    if target_coll is None:
        scene = getattr(context_mod, "scene", None)
        target_coll = getattr(scene, "collection", None)
    if target_coll is not None:
        objs_coll = getattr(target_coll, "objects", None)
        link = getattr(objs_coll, "link", None)
        if callable(link):
            link(obj)


def _gp_datablocks_collection(bpy_mod: Any, data_model: str) -> Any:
    data_mod = getattr(bpy_mod, "data", None)
    if data_mod is None:
        return None
    if data_model == DATA_MODEL_V3 and hasattr(data_mod, "grease_pencils_v3"):
        return getattr(data_mod, "grease_pencils_v3")
    return getattr(data_mod, "grease_pencils", None)


def _new_layer(
    gp_data: Any,
    name: str,
    data_model: str,
    *,
    set_active: bool = True,
    layer_group: Any = None,
) -> Any:
    layers = getattr(gp_data, "layers", None)
    if layers is None or not callable(getattr(layers, "new", None)):
        raise RuntimeError("Grease Pencil data-block does not expose layers.new().")
    kwargs: Dict[str, Any] = {"set_active": set_active}
    if layer_group is not None and data_model == DATA_MODEL_V3:
        kwargs["layer_group"] = layer_group
    try:
        layer = layers.new(name, **kwargs)
    except TypeError:
        try:
            layer = layers.new(name, set_active=set_active)
        except TypeError:
            layer = layers.new(name)
        if layer_group is not None and hasattr(layer, "parent_group"):
            layer.parent_group = layer_group
    if data_model == DATA_MODEL_LEGACY and hasattr(layer, "info") and not getattr(layer, "info", ""):
        layer.info = name
    elif data_model == DATA_MODEL_V3 and hasattr(layer, "name") and not getattr(layer, "name", ""):
        layer.name = name
    if set_active and hasattr(layers, "active"):
        try:
            layers.active = layer
        except Exception:
            pass
    return layer


def _new_frame(layer: Any, frame_number: int) -> Any:
    frames = getattr(layer, "frames", None)
    if frames is None or not callable(getattr(frames, "new", None)):
        raise RuntimeError("Layer does not expose frames.new().")
    return frames.new(int(frame_number))


def _set_point_attrs(
    pt: Any,
    spec: Dict[str, Any],
    data_model: str,
) -> List[str]:
    """Apply point attributes from *spec* onto *pt*, returning applied field names."""
    applied: List[str] = []
    if data_model == DATA_MODEL_V3:
        coords = spec.get("position")
        if coords is None:
            coords = spec.get("co")
        if coords is not None and hasattr(pt, "position"):
            pt.position = tuple(float(v) for v in coords)
            applied.append("position")
        radius = spec.get("radius")
        if radius is not None and hasattr(pt, "radius"):
            pt.radius = float(radius)
            applied.append("radius")
        opacity = spec.get("opacity")
        if opacity is None:
            opacity = spec.get("strength")
        if opacity is not None and hasattr(pt, "opacity"):
            pt.opacity = float(opacity)
            applied.append("opacity")
        if spec.get("rotation") is not None and hasattr(pt, "rotation"):
            pt.rotation = float(spec["rotation"])
            applied.append("rotation")
        if spec.get("delta_time") is not None and hasattr(pt, "delta_time"):
            pt.delta_time = float(spec["delta_time"])
            applied.append("delta_time")
        if spec.get("select") is not None and hasattr(pt, "select"):
            pt.select = bool(spec["select"])
            applied.append("select")
        if spec.get("vertex_color") is not None and hasattr(pt, "vertex_color"):
            pt.vertex_color = tuple(float(v) for v in spec["vertex_color"])
            applied.append("vertex_color")
    else:
        coords = spec.get("co")
        if coords is None:
            coords = spec.get("position")
        if coords is not None and hasattr(pt, "co"):
            pt.co = tuple(float(v) for v in coords)
            applied.append("co")
        pressure = spec.get("pressure")
        if pressure is not None and hasattr(pt, "pressure"):
            pt.pressure = float(pressure)
            applied.append("pressure")
        strength = spec.get("strength")
        if strength is None:
            strength = spec.get("opacity")
        if strength is not None and hasattr(pt, "strength"):
            pt.strength = float(strength)
            applied.append("strength")
        if spec.get("delta_time") is not None and hasattr(pt, "delta_time"):
            pt.delta_time = float(spec["delta_time"])
            applied.append("delta_time")
        if spec.get("select") is not None and hasattr(pt, "select"):
            pt.select = bool(spec["select"])
            applied.append("select")
        if spec.get("vertex_color") is not None and hasattr(pt, "vertex_color"):
            pt.vertex_color = tuple(float(v) for v in spec["vertex_color"])
            applied.append("vertex_color")
        if spec.get("uv_factor") is not None and hasattr(pt, "uv_factor"):
            pt.uv_factor = float(spec["uv_factor"])
            applied.append("uv_factor")
        if spec.get("uv_rotation") is not None and hasattr(pt, "uv_rotation"):
            pt.uv_rotation = float(spec["uv_rotation"])
            applied.append("uv_rotation")
    return applied


def _copy_point_attrs(src_pt: Any, dst_pt: Any, data_model: str) -> None:
    if data_model == DATA_MODEL_V3:
        for attr in ("position", "radius", "opacity", "rotation", "delta_time", "select", "vertex_color"):
            if hasattr(src_pt, attr) and hasattr(dst_pt, attr):
                val = getattr(src_pt, attr)
                if attr in ("position", "vertex_color") and val is not None:
                    setattr(dst_pt, attr, tuple(float(v) for v in val))
                else:
                    setattr(dst_pt, attr, val)
    else:
        for attr in (
            "co",
            "pressure",
            "strength",
            "delta_time",
            "select",
            "vertex_color",
            "uv_factor",
            "uv_rotation",
        ):
            if hasattr(src_pt, attr) and hasattr(dst_pt, attr):
                val = getattr(src_pt, attr)
                if attr in ("co", "vertex_color") and val is not None:
                    setattr(dst_pt, attr, tuple(float(v) for v in val))
                else:
                    setattr(dst_pt, attr, val)


def _add_stroke_to_frame(
    frame: Any,
    point_count: int,
    data_model: str,
) -> Any:
    if data_model == DATA_MODEL_V3:
        drawing = getattr(frame, "drawing", None)
        if drawing is None or not callable(getattr(drawing, "add_strokes", None)):
            raise RuntimeError("Grease Pencil v3 frame.drawing.add_strokes() is unavailable.")
        before = _safe_len(getattr(drawing, "strokes", None))
        drawing.add_strokes([int(point_count)])
        strokes = _reiterable_collection(getattr(drawing, "strokes", None))
        if _safe_len(strokes) <= before:
            raise RuntimeError("Grease Pencil v3 add_strokes() did not create a stroke.")
        return strokes[-1]
    strokes = getattr(frame, "strokes", None)
    if strokes is None or not callable(getattr(strokes, "new", None)):
        raise RuntimeError("Legacy GPencil frame.strokes.new() is unavailable.")
    stroke = strokes.new()
    points = getattr(stroke, "points", None)
    if points is not None and callable(getattr(points, "add", None)):
        points.add(int(point_count))
    return stroke


def _remove_stroke_from_frame(frame: Any, stroke_index: int, data_model: str) -> None:
    if data_model == DATA_MODEL_V3:
        drawing = getattr(frame, "drawing", None)
        if drawing is None or not callable(getattr(drawing, "remove_strokes", None)):
            raise RuntimeError("Grease Pencil v3 frame.drawing.remove_strokes() is unavailable.")
        drawing.remove_strokes(indices=(int(stroke_index),))
        return
    strokes = getattr(frame, "strokes", None)
    if strokes is None or not callable(getattr(strokes, "remove", None)):
        raise RuntimeError("Legacy GPencil frame.strokes.remove() is unavailable.")
    stroke = _reiterable_collection(strokes)[int(stroke_index)]
    strokes.remove(stroke)


def _exposed_conversion_operator_names(conversion_ops: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    for key in ("object_convert", "legacy_gpencil_convert", "v3_convert_curve_type"):
        entry = conversion_ops.get(key) or {}
        if entry.get("available"):
            op_name = entry.get("operator")
            if op_name:
                names.append(str(op_name))
    return names


def create_grease_pencil_object(
    name: str,
    location: Optional[List[float]] = None,
    collection_name: Optional[str] = None,
    initial_layer_name: Optional[str] = "Lines",
    initial_frame_number: Optional[int] = 1,
) -> dict:
    """Create a Grease Pencil object using the host's native data model."""
    try:
        import bpy

        data_model, _ = _detect_host_data_models(bpy)
        if data_model == DATA_MODEL_NONE:
            return skill_error(
                "Grease Pencil unsupported",
                "This Blender host exposes neither legacy GPENCIL nor Grease Pencil v3.",
                data_model=DATA_MODEL_NONE,
            )

        gp_coll = _gp_datablocks_collection(bpy, data_model)
        if gp_coll is None or not callable(getattr(gp_coll, "new", None)):
            return skill_error(
                "Grease Pencil data collection unavailable",
                "Host does not expose a writable Grease Pencil datablock collection.",
                data_model=data_model,
            )

        gp_data = gp_coll.new(name)
        obj = bpy.data.objects.new(name, gp_data)
        if location is not None:
            obj.location = tuple(float(v) for v in location)
        _link_object_to_scene(bpy, obj, collection_name=collection_name)

        created_layer_name: Optional[str] = None
        created_frame_number: Optional[int] = None
        if initial_layer_name:
            layer = _new_layer(gp_data, initial_layer_name, data_model, set_active=True)
            created_layer_name, _ = _layer_name(layer, data_model)
            if initial_frame_number is not None:
                frame = _new_frame(layer, int(initial_frame_number))
                created_frame_number = int(getattr(frame, "frame_number", initial_frame_number))

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Created Grease Pencil object '{}' ({})".format(obj.name, data_model),
            data_model=data_model,
            object_name=str(obj.name),
            object_type=str(getattr(obj, "type", "")),
            data_block_name=str(getattr(gp_data, "name", "")),
            initial_layer_name=created_layer_name,
            initial_frame_number=created_frame_number,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create Grease Pencil object")


def create_grease_pencil_layer(
    object_name: str,
    layer_name: str,
    layer_group: Optional[str] = None,
    set_active: bool = True,
) -> dict:
    """Create a layer on a Grease Pencil object, rejecting layer_group on legacy GPencil."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        if layer_group is not None and data_model != DATA_MODEL_V3:
            return skill_error(
                "Layer groups unsupported",
                "layer_group is only supported on grease_pencil_v3, not {}.".format(data_model),
                object_name=object_name,
                layer_group=layer_group,
                data_model=data_model,
            )

        gp_data = obj.data
        existing, _ = _find_layer(gp_data, layer_name, data_model)
        if existing is not None:
            return skill_error(
                "Layer already exists",
                "Object '{}' already has a layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        target_group = None
        if layer_group is not None:
            target_group = _find_layer_group(gp_data, layer_group)
            if target_group is None:
                return skill_error(
                    "Layer group not found",
                    "Object '{}' has no layer group named '{}'.".format(object_name, layer_group),
                    object_name=object_name,
                    layer_group=layer_group,
                    data_model=data_model,
                )

        layer = _new_layer(
            gp_data,
            layer_name,
            data_model,
            set_active=bool(set_active),
            layer_group=target_group,
        )

        actual_name, name_source = _layer_name(layer, data_model)
        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Created layer '{}' on '{}'".format(actual_name, object_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=actual_name,
            name_source=name_source,
            parent_group=layer_group,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create Grease Pencil layer")


def create_grease_pencil_layer_group(
    object_name: str,
    group_name: str,
    parent_group: Optional[str] = None,
) -> dict:
    """Create a Grease Pencil v3 layer group; fails explicitly on legacy GPencil."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        if data_model != DATA_MODEL_V3:
            return skill_error(
                "Layer groups unsupported",
                "Layer groups are only supported on grease_pencil_v3, not {}.".format(data_model),
                object_name=object_name,
                group_name=group_name,
                data_model=data_model,
            )

        gp_data = obj.data
        groups = getattr(gp_data, "layer_groups", None)
        if groups is None or not callable(getattr(groups, "new", None)):
            return skill_error(
                "Layer groups unavailable",
                "Object '{}' does not expose layer_groups.new().".format(object_name),
                object_name=object_name,
                data_model=data_model,
            )

        if _find_layer_group(gp_data, group_name) is not None:
            return skill_error(
                "Layer group already exists",
                "Object '{}' already has a layer group named '{}'.".format(object_name, group_name),
                object_name=object_name,
                group_name=group_name,
                data_model=data_model,
            )

        parent = None
        if parent_group is not None:
            parent = _find_layer_group(gp_data, parent_group)
            if parent is None:
                return skill_error(
                    "Parent layer group not found",
                    "Object '{}' has no layer group named '{}'.".format(object_name, parent_group),
                    object_name=object_name,
                    parent_group=parent_group,
                    data_model=data_model,
                )

        if parent is not None:
            try:
                group = groups.new(group_name, parent_group=parent)
            except TypeError:
                group = groups.new(group_name)
                if hasattr(group, "parent_group"):
                    group.parent_group = parent
        else:
            group = groups.new(group_name)

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Created layer group '{}' on '{}'".format(group_name, object_name),
            data_model=data_model,
            object_name=object_name,
            group_name=str(getattr(group, "name", group_name)),
            parent_group=parent_group,
            layer_group_count=_safe_len(groups),
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to create Grease Pencil layer group")


def update_grease_pencil_layer(
    object_name: str,
    layer_name: str,
    hide: Optional[bool] = None,
    lock: Optional[bool] = None,
    opacity: Optional[float] = None,
    blend_mode: Optional[str] = None,
    select: Optional[bool] = None,
    use_onion_skinning: Optional[bool] = None,
    move: Optional[str] = None,
    add_mask_layer: Optional[str] = None,
    remove_mask_layer: Optional[str] = None,
    invert_mask_layer: Optional[str] = None,
    mask_invert: Optional[bool] = None,
) -> dict:
    """Update layer flags, ordering, onion-skin toggle, and mask settings."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        layer, _ = _find_layer(gp_data, layer_name, data_model)
        if layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        updated_fields: List[str] = []
        bool_updates = (
            ("hide", hide),
            ("lock", lock),
            ("select", select),
            ("use_onion_skinning", use_onion_skinning),
        )
        for attr, val in bool_updates:
            if val is not None and hasattr(layer, attr):
                setattr(layer, attr, bool(val))
                updated_fields.append(attr)
        if opacity is not None and hasattr(layer, "opacity"):
            layer.opacity = max(0.0, min(1.0, float(opacity)))
            updated_fields.append("opacity")
        if blend_mode is not None and hasattr(layer, "blend_mode"):
            layer.blend_mode = str(blend_mode)
            updated_fields.append("blend_mode")

        if move is not None:
            direction = str(move).upper()
            if direction not in VALID_ORDER_MOVES:
                return skill_error(
                    "Invalid move direction",
                    "move must be 'UP' or 'DOWN', got '{}'.".format(move),
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )
            layers = getattr(gp_data, "layers", None)
            move_fn = getattr(layers, "move", None)
            if callable(move_fn):
                move_fn(layer, type=direction)
                updated_fields.append("move")
            else:
                return skill_error(
                    "Layer reordering unavailable",
                    "Host layers collection does not expose move(layer, type=...).",
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )

        mask_layers = getattr(layer, "mask_layers", None)
        if add_mask_layer is not None:
            if mask_layers is None or not callable(getattr(mask_layers, "add", None)):
                return skill_error(
                    "Mask layers unavailable",
                    "Layer '{}' does not support mask_layers.add().".format(layer_name),
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )
            mask_target, _ = _find_layer(gp_data, add_mask_layer, data_model)
            if mask_target is None:
                return skill_error(
                    "Mask target layer not found",
                    "Object '{}' has no layer named '{}'.".format(object_name, add_mask_layer),
                    object_name=object_name,
                    mask_layer=add_mask_layer,
                    data_model=data_model,
                )
            mask_layers.add(mask_target)
            if hasattr(layer, "use_masks"):
                layer.use_masks = True
            updated_fields.append("add_mask_layer")

        if remove_mask_layer is not None:
            if mask_layers is None:
                return skill_error(
                    "Mask layers unavailable",
                    "Layer '{}' does not expose mask_layers.".format(layer_name),
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )
            found_mask = None
            for m in mask_layers:
                if str(getattr(m, "name", "") or "") == remove_mask_layer:
                    found_mask = m
                    break
            if found_mask is None:
                return skill_error(
                    "Mask not found",
                    "Layer '{}' has no mask named '{}'.".format(layer_name, remove_mask_layer),
                    object_name=object_name,
                    mask_layer=remove_mask_layer,
                    data_model=data_model,
                )
            mask_layers.remove(found_mask)
            updated_fields.append("remove_mask_layer")

        if invert_mask_layer is not None:
            if mask_layers is None:
                return skill_error(
                    "Mask layers unavailable",
                    "Layer '{}' does not expose mask_layers.".format(layer_name),
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )
            found_mask = None
            for m in mask_layers:
                if str(getattr(m, "name", "") or "") == invert_mask_layer:
                    found_mask = m
                    break
            if found_mask is None:
                return skill_error(
                    "Mask not found",
                    "Layer '{}' has no mask named '{}'.".format(layer_name, invert_mask_layer),
                    object_name=object_name,
                    mask_layer=invert_mask_layer,
                    data_model=data_model,
                )
            if hasattr(found_mask, "invert"):
                found_mask.invert = (not bool(found_mask.invert)) if mask_invert is None else bool(mask_invert)
            updated_fields.append("invert_mask_layer")

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Updated layer '{}' on '{}'".format(layer_name, object_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=layer_name,
            updated_fields=updated_fields,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to update Grease Pencil layer")


def manage_grease_pencil_frame(
    object_name: str,
    layer_name: str,
    action: str,
    frame_number: int,
    target_frame_number: Optional[int] = None,
    confirm_delete: bool = False,
) -> dict:
    """Create, select, duplicate, or delete a Grease Pencil frame."""
    try:
        import bpy

        act = str(action).lower()
        if act not in VALID_FRAME_ACTIONS:
            return skill_error(
                "Invalid frame action",
                "action must be one of {}, got '{}'.".format(VALID_FRAME_ACTIONS, action),
                object_name=object_name,
                layer_name=layer_name,
                data_model=DATA_MODEL_NONE,
            )

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        layer, _ = _find_layer(gp_data, layer_name, data_model)
        if layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        fn = int(frame_number)
        if act == "create":
            if _find_frame(layer, fn) is not None:
                return skill_error(
                    "Frame already exists",
                    "Layer '{}' already has frame {}.".format(layer_name, fn),
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=fn,
                    data_model=data_model,
                )
            _new_frame(layer, fn)
        elif act == "select":
            frame = _find_frame(layer, fn)
            if frame is None:
                return skill_error(
                    "Frame not found",
                    "Layer '{}' has no frame {}.".format(layer_name, fn),
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=fn,
                    data_model=data_model,
                )
            if hasattr(frame, "select"):
                frame.select = True
            scene = getattr(getattr(bpy, "context", None), "scene", None)
            frame_set = getattr(scene, "frame_set", None)
            if callable(frame_set):
                frame_set(fn)
        elif act == "duplicate":
            frame = _find_frame(layer, fn)
            if frame is None:
                return skill_error(
                    "Frame not found",
                    "Layer '{}' has no frame {}.".format(layer_name, fn),
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=fn,
                    data_model=data_model,
                )
            dst_fn = fn + 1 if target_frame_number is None else int(target_frame_number)
            if _find_frame(layer, dst_fn) is not None:
                return skill_error(
                    "Target frame already exists",
                    "Layer '{}' already has frame {}.".format(layer_name, dst_fn),
                    object_name=object_name,
                    layer_name=layer_name,
                    target_frame_number=dst_fn,
                    data_model=data_model,
                )
            frames = getattr(layer, "frames", None)
            copy_fn = getattr(frames, "copy", None)
            if callable(copy_fn):
                if data_model == DATA_MODEL_V3:
                    copy_fn(fn, dst_fn)
                else:
                    new_frame = copy_fn(frame)
                    if hasattr(new_frame, "frame_number"):
                        new_frame.frame_number = dst_fn
            else:
                new_frame = _new_frame(layer, dst_fn)
                src_strokes, _ = _frame_strokes_and_storage(frame, data_model)
                for src_stroke in src_strokes:
                    src_pts = _reiterable_collection(getattr(src_stroke, "points", None))
                    dst_stroke = _add_stroke_to_frame(new_frame, _safe_len(src_pts), data_model)
                    dst_pts = _reiterable_collection(getattr(dst_stroke, "points", None))
                    for src_pt, dst_pt in zip(src_pts, dst_pts):
                        _copy_point_attrs(src_pt, dst_pt, data_model)
            fn = dst_fn
        elif act == "delete":
            if not confirm_delete:
                return skill_error(
                    "Delete confirmation required",
                    "Deleting a Grease Pencil frame requires confirm_delete=True.",
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=fn,
                    data_model=data_model,
                )
            frame = _find_frame(layer, fn)
            if frame is None:
                return skill_error(
                    "Frame not found",
                    "Layer '{}' has no frame {}.".format(layer_name, fn),
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=fn,
                    data_model=data_model,
                )
            frames = getattr(layer, "frames", None)
            if frames is None or not callable(getattr(frames, "remove", None)):
                return skill_error(
                    "Frame deletion unavailable",
                    "Layer '{}' does not expose frames.remove().".format(layer_name),
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )
            if data_model == DATA_MODEL_V3:
                frames.remove(fn)
            else:
                frames.remove(frame)

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Frame {} action '{}' succeeded on '{}/{}'".format(fn, act, object_name, layer_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=layer_name,
            action=act,
            frame_number=fn,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to manage Grease Pencil frame")


def add_grease_pencil_stroke(
    object_name: str,
    layer_name: str,
    points: List[Dict[str, Any]],
    frame_number: Optional[int] = None,
    cyclic: bool = False,
    material_index: int = 0,
    line_width: Optional[float] = None,
) -> dict:
    """Add a stroke with bounded points to a Grease Pencil layer/frame."""
    try:
        import bpy

        if not isinstance(points, list) or len(points) == 0:
            return skill_error(
                "Invalid points",
                "points must be a non-empty list of point dictionaries.",
                object_name=object_name,
                layer_name=layer_name,
                data_model=DATA_MODEL_NONE,
            )
        if len(points) > MAX_STROKE_POINTS:
            return skill_error(
                "Point count exceeds bound",
                "Stroke has {} points; maximum allowed is {}.".format(len(points), MAX_STROKE_POINTS),
                object_name=object_name,
                layer_name=layer_name,
                requested_points=len(points),
                max_points=MAX_STROKE_POINTS,
                data_model=DATA_MODEL_NONE,
            )

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        layer, _ = _find_layer(gp_data, layer_name, data_model)
        if layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        frame = _resolve_target_frame(layer, data_model, frame_number)
        if frame is None:
            return skill_error(
                "Frame not found",
                "No target frame found on layer '{}'.".format(layer_name),
                object_name=object_name,
                layer_name=layer_name,
                frame_number=frame_number,
                data_model=data_model,
            )

        # Validate and normalize all point specs before creating the stroke so
        # invalid fields fail atomically without leaving an empty stroke behind.
        parsed_points: List[Dict[str, Any]] = []
        for idx_pt, spec in enumerate(points):
            if not isinstance(spec, dict):
                return skill_error(
                    "Invalid point entry",
                    "Point {} must be a dictionary.".format(idx_pt),
                    object_name=object_name,
                    layer_name=layer_name,
                    point_index=idx_pt,
                    data_model=data_model,
                )
            norm: Dict[str, Any] = {}
            for key in ("position", "co", "vertex_color"):
                if spec.get(key) is not None:
                    try:
                        norm[key] = [float(v) for v in spec[key]]
                    except Exception:
                        return skill_error(
                            "Invalid point vector",
                            "Point {} field '{}' must be a sequence of numbers.".format(idx_pt, key),
                            object_name=object_name,
                            layer_name=layer_name,
                            point_index=idx_pt,
                            field=key,
                            data_model=data_model,
                        )
            for key in (
                "radius",
                "opacity",
                "strength",
                "pressure",
                "rotation",
                "delta_time",
                "uv_factor",
                "uv_rotation",
            ):
                if spec.get(key) is not None:
                    try:
                        norm[key] = float(spec[key])
                    except Exception:
                        return skill_error(
                            "Invalid point value",
                            "Point {} field '{}' must be numeric.".format(idx_pt, key),
                            object_name=object_name,
                            layer_name=layer_name,
                            point_index=idx_pt,
                            field=key,
                            data_model=data_model,
                        )
            if spec.get("select") is not None:
                norm["select"] = bool(spec["select"])
            parsed_points.append(norm)

        stroke = _add_stroke_to_frame(frame, len(parsed_points), data_model)
        if hasattr(stroke, "material_index"):
            stroke.material_index = int(material_index)
        if data_model == DATA_MODEL_V3:
            if hasattr(stroke, "cyclic"):
                stroke.cyclic = bool(cyclic)
        else:
            if hasattr(stroke, "use_cyclic"):
                stroke.use_cyclic = bool(cyclic)
            if line_width is not None and hasattr(stroke, "line_width"):
                stroke.line_width = int(round(float(line_width)))

        dst_points = _reiterable_collection(getattr(stroke, "points", None))
        for dst_pt, spec in zip(dst_points, parsed_points):
            _set_point_attrs(dst_pt, spec, data_model)

        strokes, _ = _frame_strokes_and_storage(frame, data_model)
        stroke_index = _safe_len(strokes) - 1
        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Added stroke {} ({} points) to '{}/{}'".format(stroke_index, len(points), object_name, layer_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=layer_name,
            frame_number=int(getattr(frame, "frame_number", frame_number or 0)),
            stroke_index=stroke_index,
            added_point_count=len(points),
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to add Grease Pencil stroke")


def edit_grease_pencil_stroke(
    object_name: str,
    layer_name: str,
    stroke_index: int,
    frame_number: Optional[int] = None,
    cyclic: Optional[bool] = None,
    material_index: Optional[int] = None,
    line_width: Optional[float] = None,
    point_updates: Optional[List[Dict[str, Any]]] = None,
) -> dict:
    """Update stroke attributes and bounded point entries preserving model-specific semantics."""
    try:
        import bpy

        if point_updates is not None and len(point_updates) > MAX_POINT_EDITS:
            return skill_error(
                "Point edit count exceeds bound",
                "Received {} point edits; maximum allowed is {}.".format(len(point_updates), MAX_POINT_EDITS),
                object_name=object_name,
                layer_name=layer_name,
                data_model=DATA_MODEL_NONE,
            )

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        layer, _ = _find_layer(gp_data, layer_name, data_model)
        if layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        frame = _resolve_target_frame(layer, data_model, frame_number)
        if frame is None:
            return skill_error(
                "Frame not found",
                "No target frame found on layer '{}'.".format(layer_name),
                object_name=object_name,
                layer_name=layer_name,
                frame_number=frame_number,
                data_model=data_model,
            )

        strokes, _ = _frame_strokes_and_storage(frame, data_model)
        idx = int(stroke_index)
        if idx < 0 or idx >= _safe_len(strokes):
            return skill_error(
                "Stroke index out of range",
                "Stroke index {} out of range (count={}).".format(idx, _safe_len(strokes)),
                object_name=object_name,
                layer_name=layer_name,
                stroke_index=idx,
                data_model=data_model,
            )

        stroke = strokes[idx]
        # Pre-validate all point indices and field values before mutating stroke
        # attributes or any earlier point.
        pts = _reiterable_collection(getattr(stroke, "points", None))
        pt_len = _safe_len(pts)
        validated_updates: List[Tuple[int, Dict[str, Any]]] = []
        if point_updates:
            for upd in point_updates:
                if not isinstance(upd, dict):
                    return skill_error(
                        "Invalid point update",
                        "Each point_updates entry must be a dictionary.",
                        object_name=object_name,
                        layer_name=layer_name,
                        stroke_index=idx,
                        data_model=data_model,
                    )
                p_idx = int(upd.get("index", -1))
                if p_idx < 0 or p_idx >= pt_len:
                    return skill_error(
                        "Point index out of range",
                        "Point index {} out of range (count={}).".format(p_idx, pt_len),
                        object_name=object_name,
                        layer_name=layer_name,
                        stroke_index=idx,
                        point_index=p_idx,
                        data_model=data_model,
                    )
                norm: Dict[str, Any] = {}
                for key in ("position", "co", "vertex_color"):
                    if upd.get(key) is not None:
                        try:
                            norm[key] = [float(v) for v in upd[key]]
                        except Exception:
                            return skill_error(
                                "Invalid point vector",
                                "Point {} field '{}' must be a sequence of numbers.".format(p_idx, key),
                                object_name=object_name,
                                layer_name=layer_name,
                                stroke_index=idx,
                                point_index=p_idx,
                                field=key,
                                data_model=data_model,
                            )
                for key in (
                    "radius",
                    "opacity",
                    "strength",
                    "pressure",
                    "rotation",
                    "delta_time",
                    "uv_factor",
                    "uv_rotation",
                ):
                    if upd.get(key) is not None:
                        try:
                            norm[key] = float(upd[key])
                        except Exception:
                            return skill_error(
                                "Invalid point value",
                                "Point {} field '{}' must be numeric.".format(p_idx, key),
                                object_name=object_name,
                                layer_name=layer_name,
                                stroke_index=idx,
                                point_index=p_idx,
                                field=key,
                                data_model=data_model,
                            )
                if upd.get("select") is not None:
                    norm["select"] = bool(upd["select"])
                validated_updates.append((p_idx, norm))

        updated_fields: List[str] = []
        if material_index is not None and hasattr(stroke, "material_index"):
            stroke.material_index = int(material_index)
            updated_fields.append("material_index")
        if cyclic is not None:
            if data_model == DATA_MODEL_V3 and hasattr(stroke, "cyclic"):
                stroke.cyclic = bool(cyclic)
                updated_fields.append("cyclic")
            elif data_model == DATA_MODEL_LEGACY and hasattr(stroke, "use_cyclic"):
                stroke.use_cyclic = bool(cyclic)
                updated_fields.append("use_cyclic")
        if line_width is not None and data_model == DATA_MODEL_LEGACY and hasattr(stroke, "line_width"):
            stroke.line_width = int(round(float(line_width)))
            updated_fields.append("line_width")

        edited_points = 0
        for p_idx, norm in validated_updates:
            _set_point_attrs(pts[p_idx], norm, data_model)
            edited_points += 1

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Edited stroke {} on '{}/{}'".format(idx, object_name, layer_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=layer_name,
            stroke_index=idx,
            updated_fields=updated_fields,
            edited_point_count=edited_points,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to edit Grease Pencil stroke")


def duplicate_grease_pencil_stroke(
    object_name: str,
    layer_name: str,
    stroke_index: int,
    frame_number: Optional[int] = None,
) -> dict:
    """Duplicate an existing stroke on a frame and return updated readback counts."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        layer, _ = _find_layer(gp_data, layer_name, data_model)
        if layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        frame = _resolve_target_frame(layer, data_model, frame_number)
        if frame is None:
            return skill_error(
                "Frame not found",
                "No target frame found on layer '{}'.".format(layer_name),
                object_name=object_name,
                layer_name=layer_name,
                frame_number=frame_number,
                data_model=data_model,
            )

        strokes, _ = _frame_strokes_and_storage(frame, data_model)
        idx = int(stroke_index)
        if idx < 0 or idx >= _safe_len(strokes):
            return skill_error(
                "Stroke index out of range",
                "Stroke index {} out of range (count={}).".format(idx, _safe_len(strokes)),
                object_name=object_name,
                layer_name=layer_name,
                stroke_index=idx,
                data_model=data_model,
            )

        src = strokes[idx]
        src_pts = _reiterable_collection(getattr(src, "points", None))
        dst = _add_stroke_to_frame(frame, _safe_len(src_pts), data_model)
        if hasattr(src, "material_index") and hasattr(dst, "material_index"):
            dst.material_index = int(src.material_index)
        if data_model == DATA_MODEL_V3:
            if hasattr(src, "cyclic") and hasattr(dst, "cyclic"):
                dst.cyclic = bool(src.cyclic)
        else:
            if hasattr(src, "use_cyclic") and hasattr(dst, "use_cyclic"):
                dst.use_cyclic = bool(src.use_cyclic)
            if hasattr(src, "line_width") and hasattr(dst, "line_width"):
                dst.line_width = int(src.line_width)

        dst_pts = _reiterable_collection(getattr(dst, "points", None))
        for s_pt, d_pt in zip(src_pts, dst_pts):
            _copy_point_attrs(s_pt, d_pt, data_model)

        new_strokes, _ = _frame_strokes_and_storage(frame, data_model)
        new_index = _safe_len(new_strokes) - 1
        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Duplicated stroke {} -> {} on '{}/{}'".format(idx, new_index, object_name, layer_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=layer_name,
            source_stroke_index=idx,
            new_stroke_index=new_index,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to duplicate Grease Pencil stroke")


def delete_grease_pencil_stroke(
    object_name: str,
    layer_name: str,
    stroke_index: int,
    frame_number: Optional[int] = None,
    confirm_delete: bool = False,
) -> dict:
    """Delete a stroke from a frame; fails closed unless confirm_delete=True."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        if not confirm_delete:
            return skill_error(
                "Delete confirmation required",
                "Deleting a Grease Pencil stroke requires confirm_delete=True.",
                object_name=object_name,
                layer_name=layer_name,
                stroke_index=int(stroke_index),
                data_model=data_model,
            )

        gp_data = obj.data
        layer, _ = _find_layer(gp_data, layer_name, data_model)
        if layer is None:
            return skill_error(
                "Layer not found",
                "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                object_name=object_name,
                layer_name=layer_name,
                data_model=data_model,
            )

        frame = _resolve_target_frame(layer, data_model, frame_number)
        if frame is None:
            return skill_error(
                "Frame not found",
                "No target frame found on layer '{}'.".format(layer_name),
                object_name=object_name,
                layer_name=layer_name,
                frame_number=frame_number,
                data_model=data_model,
            )

        strokes, _ = _frame_strokes_and_storage(frame, data_model)
        idx = int(stroke_index)
        if idx < 0 or idx >= _safe_len(strokes):
            return skill_error(
                "Stroke index out of range",
                "Stroke index {} out of range (count={}).".format(idx, _safe_len(strokes)),
                object_name=object_name,
                layer_name=layer_name,
                stroke_index=idx,
                data_model=data_model,
            )

        _remove_stroke_from_frame(frame, idx, data_model)
        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Deleted stroke {} from '{}/{}'".format(idx, object_name, layer_name),
            data_model=data_model,
            object_name=object_name,
            layer_name=layer_name,
            deleted_stroke_index=idx,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to delete Grease Pencil stroke")


def assign_grease_pencil_material(
    object_name: str,
    material_name: str,
    show_stroke: bool = True,
    show_fill: bool = False,
    stroke_color: Optional[List[float]] = None,
    fill_color: Optional[List[float]] = None,
    layer_name: Optional[str] = None,
    frame_number: Optional[int] = None,
    stroke_index: Optional[int] = None,
) -> dict:
    """Create or reuse a Grease Pencil material slot and optionally assign it to a stroke."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        materials_db = getattr(bpy.data, "materials", None)
        if materials_db is None:
            return skill_error(
                "Materials collection unavailable",
                "bpy.data.materials is missing.",
                object_name=object_name,
                data_model=data_model,
            )

        mat = materials_db.get(material_name) if hasattr(materials_db, "get") else None
        created = False
        if mat is None:
            mat = materials_db.new(name=material_name)
            created = True
        if getattr(mat, "grease_pencil", None) is None:
            create_gp_style = getattr(materials_db, "create_gpencil_data", None)
            if callable(create_gp_style):
                create_gp_style(mat)
            else:
                return skill_error(
                    "Grease Pencil material data unavailable",
                    "Material '{}' lacks grease_pencil data and host cannot create it.".format(material_name),
                    object_name=object_name,
                    material_name=material_name,
                    data_model=data_model,
                )

        gp_style = getattr(mat, "grease_pencil", None)
        if gp_style is not None:
            if hasattr(gp_style, "show_stroke"):
                gp_style.show_stroke = bool(show_stroke)
            if hasattr(gp_style, "show_fill"):
                gp_style.show_fill = bool(show_fill)
            if stroke_color is not None and hasattr(gp_style, "color"):
                gp_style.color = tuple(float(v) for v in stroke_color)
            if fill_color is not None and hasattr(gp_style, "fill_color"):
                gp_style.fill_color = tuple(float(v) for v in fill_color)

        obj_mats = getattr(gp_data, "materials", None)
        slot_index = -1
        if obj_mats is not None:
            for idx, existing in enumerate(obj_mats):
                if existing is mat or getattr(existing, "name", None) == material_name:
                    slot_index = idx
                    break
            if slot_index < 0 and callable(getattr(obj_mats, "append", None)):
                obj_mats.append(mat)
                slot_index = _safe_len(obj_mats) - 1

        assigned_to_stroke = False
        if layer_name is not None and stroke_index is not None and slot_index >= 0:
            layer, _ = _find_layer(gp_data, layer_name, data_model)
            if layer is None:
                return skill_error(
                    "Layer not found",
                    "Object '{}' has no layer named '{}'.".format(object_name, layer_name),
                    object_name=object_name,
                    layer_name=layer_name,
                    data_model=data_model,
                )
            frame = _resolve_target_frame(layer, data_model, frame_number)
            if frame is None:
                return skill_error(
                    "Frame not found",
                    "No target frame found on layer '{}'.".format(layer_name),
                    object_name=object_name,
                    layer_name=layer_name,
                    frame_number=frame_number,
                    data_model=data_model,
                )
            strokes, _ = _frame_strokes_and_storage(frame, data_model)
            s_idx = int(stroke_index)
            if s_idx < 0 or s_idx >= _safe_len(strokes):
                return skill_error(
                    "Stroke index out of range",
                    "Stroke index {} out of range (count={}).".format(s_idx, _safe_len(strokes)),
                    object_name=object_name,
                    layer_name=layer_name,
                    stroke_index=s_idx,
                    data_model=data_model,
                )
            if hasattr(strokes[s_idx], "material_index"):
                strokes[s_idx].material_index = slot_index
                assigned_to_stroke = True

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Assigned material '{}' (slot {}) on '{}'".format(material_name, slot_index, object_name),
            data_model=data_model,
            object_name=object_name,
            material_name=material_name,
            material_created=created,
            material_index=slot_index,
            assigned_to_stroke=assigned_to_stroke,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to assign Grease Pencil material")


def configure_grease_pencil_onion_skin(
    object_name: str,
    onion_factor: Optional[float] = None,
    onion_mode: Optional[str] = None,
    ghost_before_range: Optional[int] = None,
    ghost_after_range: Optional[int] = None,
    use_onion_fade: Optional[bool] = None,
    use_onion_loop: Optional[bool] = None,
    use_ghost_custom_colors: Optional[bool] = None,
    before_color: Optional[List[float]] = None,
    after_color: Optional[List[float]] = None,
) -> dict:
    """Update onion-skin settings on a Grease Pencil datablock."""
    try:
        import bpy

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        gp_data = obj.data
        updated_fields: List[str] = []
        if onion_factor is not None and hasattr(gp_data, "onion_factor"):
            gp_data.onion_factor = max(0.0, min(1.0, float(onion_factor)))
            updated_fields.append("onion_factor")
        if onion_mode is not None and hasattr(gp_data, "onion_mode"):
            gp_data.onion_mode = str(onion_mode)
            updated_fields.append("onion_mode")
        if ghost_before_range is not None and hasattr(gp_data, "ghost_before_range"):
            gp_data.ghost_before_range = max(0, int(ghost_before_range))
            updated_fields.append("ghost_before_range")
        if ghost_after_range is not None and hasattr(gp_data, "ghost_after_range"):
            gp_data.ghost_after_range = max(0, int(ghost_after_range))
            updated_fields.append("ghost_after_range")
        for attr, val in (
            ("use_onion_fade", use_onion_fade),
            ("use_onion_loop", use_onion_loop),
            ("use_ghost_custom_colors", use_ghost_custom_colors),
        ):
            if val is not None and hasattr(gp_data, attr):
                setattr(gp_data, attr, bool(val))
                updated_fields.append(attr)
        if before_color is not None and hasattr(gp_data, "before_color"):
            gp_data.before_color = tuple(float(v) for v in before_color)
            updated_fields.append("before_color")
        if after_color is not None and hasattr(gp_data, "after_color"):
            gp_data.after_color = tuple(float(v) for v in after_color)
            updated_fields.append("after_color")

        counts = _readback_counts(bpy, gp_data, data_model)
        return skill_success(
            "Updated onion-skin settings on '{}'".format(object_name),
            data_model=data_model,
            object_name=object_name,
            updated_fields=updated_fields,
            onion_skin=_extract_onion_skin(gp_data),
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to configure Grease Pencil onion skin")


def convert_grease_pencil(
    object_name: str,
    target: str,
    keep_original: bool = False,
) -> dict:
    """Convert a Grease Pencil object to MESH or CURVE only via a verified host operator."""
    try:
        import bpy

        norm_target = str(target).upper()
        if norm_target not in VALID_CONVERT_TARGETS:
            return skill_error(
                "Invalid conversion target",
                "target must be one of {}, got '{}'.".format(VALID_CONVERT_TARGETS, target),
                object_name=object_name,
                target=norm_target,
                data_model=DATA_MODEL_NONE,
            )

        obj, data_model, err = _find_gp_object(bpy, object_name)
        if err is not None:
            return err

        conversion_ops = _detect_conversion_operators(bpy)
        exposed_ops = _exposed_conversion_operator_names(conversion_ops)

        ops = getattr(bpy, "ops", None)
        object_ops = getattr(ops, "object", None)
        gpencil_ops = getattr(ops, "gpencil", None)

        used_operator: Optional[str] = None
        if _has_op(object_ops, "convert"):
            supported_targets = (conversion_ops.get("object_convert") or {}).get("targets") or []
            if not supported_targets or norm_target in supported_targets:
                used_operator = "bpy.ops.object.convert"
        elif data_model == DATA_MODEL_LEGACY and _has_op(gpencil_ops, "convert"):
            used_operator = "bpy.ops.gpencil.convert"

        if used_operator is None:
            return skill_error(
                "Conversion operator unavailable",
                "No verified conversion operator for target '{}' on data_model '{}'.".format(norm_target, data_model),
                object_name=object_name,
                target=norm_target,
                data_model=data_model,
                exposed_operators=exposed_ops,
            )

        context = getattr(bpy, "context", None)
        view_layer = getattr(context, "view_layer", None)
        prev_selected = list(getattr(context, "selected_objects", None) or ())
        prev_active = getattr(getattr(view_layer, "objects", None), "active", None)
        try:
            for sel_obj in prev_selected:
                if hasattr(sel_obj, "select_set"):
                    try:
                        sel_obj.select_set(False)
                    except Exception:
                        pass
            if view_layer is not None and hasattr(view_layer, "objects"):
                try:
                    view_layer.objects.active = obj
                except Exception:
                    pass
            if hasattr(obj, "select_set"):
                try:
                    obj.select_set(True)
                except Exception:
                    pass

            if used_operator == "bpy.ops.object.convert":
                result = object_ops.convert(target=norm_target, keep_original=bool(keep_original))
            else:
                conv_type = "PATH" if norm_target == "CURVE" else "POLY"
                result = gpencil_ops.convert(type=conv_type, use_timing_data=False)
        finally:
            if hasattr(obj, "select_set"):
                try:
                    obj.select_set(False)
                except Exception:
                    pass
            for sel_obj in prev_selected:
                if hasattr(sel_obj, "select_set"):
                    try:
                        sel_obj.select_set(True)
                    except Exception:
                        pass
            if view_layer is not None and hasattr(view_layer, "objects"):
                try:
                    view_layer.objects.active = prev_active
                except Exception:
                    pass

        op_result_list = list(result) if isinstance(result, (set, list, tuple)) else [str(result)]
        if "FINISHED" not in op_result_list:
            return skill_error(
                "Conversion did not finish",
                "Operator {} returned {} instead of FINISHED.".format(used_operator, op_result_list),
                object_name=object_name,
                target=norm_target,
                used_operator=used_operator,
                operator_result=op_result_list,
                data_model=data_model,
                exposed_operators=exposed_ops,
            )

        converted_object_type = str(getattr(obj, "type", ""))
        counts = _readback_counts(bpy, obj.data, data_model)
        return skill_success(
            "Converted '{}' to {} via {}".format(object_name, norm_target, used_operator),
            data_model=data_model,
            object_name=object_name,
            target=norm_target,
            converted_object_type=converted_object_type,
            used_operator=used_operator,
            operator_result=op_result_list,
            exposed_operators=exposed_ops,
            **counts,
        )
    except Exception as exc:
        return skill_exception(exc, message="Failed to convert Grease Pencil object")
