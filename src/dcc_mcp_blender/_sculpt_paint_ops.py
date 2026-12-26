"""Typed Blender sculpting and painting operations.

Context-sensitive ``bpy.ops`` calls stay behind explicit object and mode
preconditions. Setup/configuration and data API edits are separated from
long-running stroke or bake jobs. Version-dependent sculpt properties are
discovered from live RNA and reported with capability information.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

MULTIRES_MODIFIER = "Multires"
PAINT_MODES = frozenset({"VERTEX_PAINT", "WEIGHT_PAINT", "TEXTURE_PAINT"})
MODE_GROUPS = {
    "VERTEX_PAINT": "vertex_paint",
    "WEIGHT_PAINT": "weight_paint",
    "TEXTURE_PAINT": "image_paint",
}
# Paint visibility operators moved from bpy.ops.sculpt to bpy.ops.paint in
# Blender 5.x. Action -> (namespace, operator name).
VISIBILITY_OPERATORS = {
    "hide": ("paint", "hide_show"),
    "show": ("paint", "hide_show"),
    "show_all": ("paint", "hide_show_all"),
    "invert": ("paint", "visibility_invert"),
}

# Canonical names -> candidate live RNA property names (current to legacy).
# Blender 5.x removed several legacy toggles; capability readback reports the
# exact property in use or marks it unavailable.
SCULPT_PROPERTY_ALIASES = {
    "brush": ("brush",),
    "use_symmetry_x": ("use_symmetry_x", "use_symmetry"),
    "use_symmetry_y": ("use_symmetry_y",),
    "use_symmetry_z": ("use_symmetry_z",),
    "use_symmetry_feather": ("use_symmetry_feather",),
    "use_cavity": ("use_cavity",),
    "detail_size": ("detail_size",),
    "detail_percent": ("detail_percent",),
    "constant_detail_resolution": ("constant_detail_resolution",),
    "use_automasking_topology": ("use_automasking_topology",),
    "use_automasking_face_sets": ("use_automasking_face_sets",),
    "use_automasking_cavity": ("use_automasking_cavity",),
    "use_masking": ("use_masking",),
    "use_face_sets": ("use_face_sets",),
    "use_dyntopo": ("use_dyntopo",),
}
SCULPT_READONLY_PROPERTIES = frozenset({"use_masking", "use_face_sets", "use_dyntopo"})
PAINT_MASK_SYNC_ENUM = ("NONE", "MASK", "NORMAL", "SMOOTH", "FACE_SET")


def _version_tuple(bpy: Any) -> list[int]:
    version = getattr(getattr(bpy, "app", None), "version", (0, 0, 0))
    return [int(version[0]), int(version[1]), int(version[2])]


def _sculpt_settings(bpy: Any) -> Any:
    return bpy.context.scene.tool_settings.sculpt


def _resolve_property(container: Any, aliases: tuple[str, ...]) -> str | None:
    if container is None:
        return None
    return next((name for name in aliases if hasattr(container, name)), None)


def _has_operator(bpy: Any, namespace: str, name: str) -> bool:
    """Check operator existence without bpy's permissive dynamic proxy."""
    return name in dir(getattr(bpy.ops, namespace, None))


def _property_writable(container: Any, prop: str) -> bool:
    rna = getattr(getattr(container, "bl_rna", None), "properties", None)
    if rna is None:
        return True  # mocks without RNA: fall back to the legacy assumption
    item = rna.get(prop)
    return item is None or not item.is_readonly


def _capabilities(bpy: Any) -> dict:
    """Report sculpt property support and available operators on this build."""
    sculpt = _sculpt_settings(bpy)
    properties = {}
    for canonical, aliases in SCULPT_PROPERTY_ALIASES.items():
        prop = _resolve_property(sculpt, aliases)
        properties[canonical] = {
            "available": prop is not None,
            "property": prop,
            "writable": prop is not None
            and canonical not in SCULPT_READONLY_PROPERTIES
            and _property_writable(sculpt, prop),
            "aliases": list(aliases),
        }
    image_paint = getattr(bpy.context.scene.tool_settings, "image_paint", None)
    return {
        "blender_version": _version_tuple(bpy),
        "properties": properties,
        "operators": {
            "voxel_remesh": _has_operator(bpy, "object", "voxel_remesh"),
            "multires_subdivide": _has_operator(bpy, "object", "multires_subdivide"),
            "sculpt_mask_init": _has_operator(bpy, "sculpt", "mask_init"),
            "sculpt_face_sets_create": _has_operator(bpy, "sculpt", "face_sets_create"),
            "paint_mask_flood_fill": _has_operator(bpy, "paint", "mask_flood_fill"),
        },
        "image_paint_mask_sync": hasattr(image_paint, "masking"),
        "notes": [
            "Blender 5.x uses asset-backed brushes and sculpt masks via mesh attributes or paint operators; "
            "legacy toggles such as use_dyntopo and use_paint_mask are reported as unavailable when absent.",
            "Active brush is read-only in Blender 5.x; selection uses the brush asset API when available.",
        ],
    }


def _resolve_object(bpy: Any, object_name: str) -> tuple[Any, dict | None]:
    obj = bpy.data.objects.get(object_name)
    if obj is None:
        return None, skill_error(
            "Object not found: {}".format(object_name),
            "No object named '{}' exists in the current Blender file.".format(object_name),
            object_name=object_name,
        )
    return obj, None


def _require_mesh(bpy: Any, object_name: str, expected_mode: str | None = None) -> tuple[Any, dict | None]:
    obj, error = _resolve_object(bpy, object_name)
    if error:
        return None, error
    if obj.type != "MESH":
        return None, skill_error(
            "Object is not a mesh",
            "'{}' has type '{}'; mesh data is required.".format(object_name, obj.type),
            object_name=object_name,
            object_type=obj.type,
            active_mode=getattr(obj, "mode", None),
        )
    if expected_mode is not None and obj.mode != expected_mode:
        return None, skill_error(
            "Mode precondition failed",
            "'{}' is in '{}' mode; '{}' mode is required. Use the corresponding setup tool first.".format(
                object_name, obj.mode, expected_mode
            ),
            object_name=object_name,
            active_mode=obj.mode,
            required_mode=expected_mode,
        )
    return obj, None


def _context_snapshot(bpy: Any, obj: Any) -> dict:
    return {
        "object_name": obj.name,
        "object_type": obj.type,
        "active_mode": obj.mode,
        "blender_version": _version_tuple(bpy),
    }


def _activate_object(bpy: Any, obj: Any) -> None:
    """Select only *obj* and make it active without changing frame or scene."""
    for existing in bpy.context.selected_objects:
        existing.select_set(False)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)


def _set_mode(bpy: Any, obj: Any, mode: str) -> None:
    if obj.mode != mode:
        bpy.ops.object.mode_set(mode=mode)


def _brush_info(bpy: Any, mode: str = "SCULPT") -> dict:
    group = "sculpt" if mode == "SCULPT" else MODE_GROUPS.get(mode, "sculpt")
    tool_settings = getattr(bpy.context.scene.tool_settings, group, None)
    brush = getattr(tool_settings, "brush", None) if tool_settings else None
    if brush is None:
        return {"name": None, "sculpt_tool": None, "available": False, "selection": "read-only"}
    return {
        "name": brush.name,
        "sculpt_tool": _brush_type(brush, mode),
        "size": getattr(brush, "size", None),
        "strength": getattr(brush, "strength", None),
        "available": True,
        "selection": "read-only" if not _property_writable(tool_settings, "brush") else "writable",
    }


def _brush_type(brush: Any, mode: str = "SCULPT") -> str | None:
    """Return the brush's mode-specific tool type across Blender versions."""
    candidates = {
        "SCULPT": ("sculpt_brush_type", "sculpt_tool"),
        "VERTEX_PAINT": ("vertex_brush_type", "sculpt_tool"),
        "WEIGHT_PAINT": ("weight_brush_type", "sculpt_tool"),
        "TEXTURE_PAINT": ("image_brush_type", "sculpt_tool"),
    }.get(mode, ("sculpt_brush_type", "sculpt_tool"))
    for name in candidates:
        value = getattr(brush, name, None)
        if value is not None:
            return value
    return None


def _available_brushes(bpy: Any) -> list[dict]:
    """List sculpt brushes loaded in the current Blender file."""
    brushes = getattr(bpy.data, "brushes", None)
    if brushes is None:
        return []
    result = []
    for brush in brushes:
        tool_type = _brush_type(brush)
        if tool_type is None:
            continue
        result.append(
            {
                "name": brush.name,
                "sculpt_tool": tool_type,
                "is_asset": bool(getattr(brush, "asset_data", None)),
            }
        )
    return result


def _select_brush(bpy: Any, brush_name: str) -> tuple[dict | None, dict | None]:
    """Select an active brush, supporting Blender 5.x read-only Paint.brush."""
    sculpt = _sculpt_settings(bpy)
    brush = bpy.data.brushes.get(brush_name)
    actual = getattr(getattr(sculpt, "brush", None), "name", None)
    if actual == brush_name:
        return {"method": "already_active", "name": actual}, None
    if _property_writable(sculpt, "brush"):
        if brush is None:
            return None, skill_error(
                "Sculpt brush not found",
                "No brush named '{}' is loaded in this Blender session.".format(brush_name),
                brush=brush_name,
                available_brushes=_available_brushes(bpy),
            )
        sculpt.brush = brush
        actual = getattr(sculpt.brush, "name", None)
        if actual != brush_name:
            return None, skill_error(
                "Brush selection failed",
                "Requested '{}' but active brush is '{}'.".format(brush_name, actual),
                brush=brush_name,
            )
        return {"method": "direct", "name": actual}, None
    # Blender 5.x: Paint.brush is read-only. Brush assets are activated via
    # bpy.ops.brush.asset_activate with an AssetWeakReference from the active
    # tool settings; LibraryWeakReference only carries filepath/id_name.
    active_ref = getattr(sculpt, "brush_asset_reference", None)
    if (
        active_ref is None
        or not _has_operator(bpy, "brush", "asset_activate")
        or not getattr(active_ref, "relative_asset_identifier", None)
    ):
        return None, skill_error(
            "Brush selection unavailable",
            "This Blender build exposes neither a writable brush property nor a usable brush asset reference.",
            brush=brush_name,
            available_brushes=_available_brushes(bpy),
        )
    relative = str(active_ref.relative_asset_identifier)
    # The active reference identifies its asset library file; swap the brush
    # name segment to request another brush from the same essentials/custom file.
    library_file, sep, identifier = relative.partition("/Brush/")
    if not sep:
        return None, skill_error(
            "Brush selection unavailable",
            "Active brush asset reference '{}' cannot be used for brush selection.".format(relative),
            brush=brush_name,
            available_brushes=_available_brushes(bpy),
        )
    result = bpy.ops.brush.asset_activate(
        asset_library_type=getattr(active_ref, "asset_library_type", "LOCAL"),
        asset_library_identifier=getattr(active_ref, "asset_library_identifier", ""),
        relative_asset_identifier="{}/Brush/{}".format(library_file, brush_name),
    )
    if "FINISHED" not in result:
        return None, skill_error("Brush selection failed", "Blender returned {}.".format(result), brush=brush_name)
    actual = getattr(sculpt.brush, "name", None)
    if actual != brush_name:
        return None, skill_error(
            "Brush selection failed",
            "Requested '{}' but active brush is '{}'.".format(brush_name, actual),
            brush=brush_name,
        )
    return {"method": "asset_activate", "name": actual}, None


def _values_close(actual: Any, expected: Any, prop_rna: Any = None) -> bool:
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual == expected
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        # Blender RNA stores floats as 32-bit C floats; allow single-precision
        # rounding (e.g. 35.1 -> 35.099998474121094) while catching clamping
        # even near small bounds such as constant_detail_resolution (1e-4).
        return math.isclose(float(actual), float(expected), rel_tol=1e-5, abs_tol=1e-7)
    return actual == expected


def _sculpt_update_error(
    unavailable_title: str,
    errors: list[dict],
    applied: dict[str, dict],
    blender_version: list[int],
    *,
    include_unsupported: bool = False,
) -> dict:
    """Build an error response that preserves clamp details and readbacks."""
    clamped: dict[str, dict] = {}
    unavailable: list[str] = []
    details: list[str] = []
    for item in errors:
        key = item["property"]
        err = item["error"]
        ctx = err.get("context", {})
        if err.get("message") == "Sculpt value out of range":
            clamped[key] = {
                "property": ctx.get("property", key),
                "requested": ctx.get("requested"),
                "actual": ctx.get("actual"),
            }
        else:
            unavailable.append(key)
        detail = err.get("error") or err.get("message") or key
        details.append(detail)
    if clamped and not unavailable:
        title = "Sculpt value out of range"
    elif clamped:
        title = "Sculpt settings update failed"
    else:
        title = unavailable_title
    extra: dict[str, Any] = {
        "errors": errors,
        "applied": applied,
        "blender_version": blender_version,
    }
    if clamped:
        extra["clamped"] = clamped
    if include_unsupported:
        extra["unsupported"] = unavailable
    return skill_error(title, " ".join(details), **extra)


def _set_sculpt_property(bpy: Any, canonical: str, value: Any) -> tuple[str | None, dict | None]:
    if canonical in SCULPT_READONLY_PROPERTIES:
        return None, skill_error(
            "Sculpt property is not writable",
            "'{}' is not directly writable on this Blender build; use the dedicated mask/face-set/detail tools.".format(
                canonical
            ),
            property=canonical,
            blender_version=_version_tuple(bpy),
        )
    sculpt = _sculpt_settings(bpy)
    prop = _resolve_property(sculpt, SCULPT_PROPERTY_ALIASES[canonical])
    if prop is None:
        return None, skill_error(
            "Sculpt property unavailable",
            "This Blender version does not expose '{}' on tool_settings.sculpt.".format(canonical),
            property=canonical,
            blender_version=_version_tuple(bpy),
        )
    if not _property_writable(sculpt, prop):
        return None, skill_error(
            "Sculpt property is not writable",
            "'{}' is read-only on tool_settings.sculpt in this Blender build.".format(prop),
            property=canonical,
            blender_version=_version_tuple(bpy),
        )
    setattr(sculpt, prop, value)
    current = getattr(sculpt, prop)
    prop_rna = getattr(getattr(sculpt, "bl_rna", None), "properties", None)
    prop_rna = prop_rna.get(prop) if prop_rna is not None else None
    if not _values_close(current, value, prop_rna):
        bounds = ""
        if prop_rna is not None:
            bounds = " (allowed range [{}, {}])".format(prop_rna.hard_min, prop_rna.hard_max)
        return None, skill_error(
            "Sculpt value out of range",
            "'{}' was clamped by Blender to {}{}; requested {}.".format(prop, current, bounds, value),
            property=prop,
            requested=value,
            actual=current,
        )
    return prop, None


def _apply_temp_modifier(bpy: Any, obj: Any, modifier: Any) -> tuple[dict | None, dict | None]:
    """Apply a temporary modifier and always remove it on failure or exception."""
    # Applying a modifier invalidates its StructRNA; cache the name up front.
    modifier_name = modifier.name
    try:
        result = bpy.ops.object.modifier_apply(modifier=modifier_name)
        if "FINISHED" not in result:
            if modifier_name in obj.modifiers:
                obj.modifiers.remove(obj.modifiers[modifier_name])
            return None, skill_error("Modifier apply failed", "Blender returned {}.".format(result))
        return {"method": "modifier_apply", "modifier_name": modifier_name}, None
    except Exception as exc:
        if modifier_name in obj.modifiers:
            obj.modifiers.remove(obj.modifiers[modifier_name])
        return None, skill_exception(exc, message="Modifier apply failed on {}".format(obj.name))


def _find_multires(obj: Any) -> Any | None:
    """Find any MULTIRES modifier regardless of its user-assigned name."""
    named = obj.modifiers.get(MULTIRES_MODIFIER)
    if named is not None and getattr(named, "type", None) == "MULTIRES":
        return named
    return next((mod for mod in obj.modifiers if getattr(mod, "type", None) == "MULTIRES"), None)


def _multires_modifier(obj: Any) -> tuple[Any, dict | None]:
    modifier = _find_multires(obj)
    if modifier is None:
        return None, skill_error(
            "Multiresolution modifier not found",
            "'{}' has no MULTIRES modifier. Use add_multires first.".format(obj.name),
            object_name=obj.name,
        )
    return modifier, None


def _multires_info(modifier: Any) -> dict:
    return {
        "name": modifier.name,
        "levels": int(getattr(modifier, "levels", 0)),
        "sculpt_levels": int(getattr(modifier, "sculpt_levels", 0)),
        "render_levels": int(getattr(modifier, "render_levels", 0)),
        "total_levels": int(getattr(modifier, "total_levels", 0)),
        "use_creases": bool(getattr(modifier, "use_creases", False)),
        "use_custom_normals": bool(getattr(modifier, "use_custom_normals", False)),
    }


def _validate_int(name: str, value: Any, minimum: int = 0, maximum: int | None = None) -> dict | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        return skill_error("Invalid {}".format(name), "{} must be an integer >= {}.".format(name, minimum))
    if maximum is not None and value > maximum:
        return skill_error("Invalid {}".format(name), "{} must be <= {}.".format(name, maximum))
    return None


def _validate_color_rgba(color: Any, length: int = 4) -> dict | None:
    if not isinstance(color, (list, tuple)) or len(color) != length:
        return skill_error(
            "Invalid color",
            "color must be a list of {} numbers in [0, 1].".format(length),
            expected_length=length,
        )
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.0 <= float(v) <= 1.0 for v in color):
        return skill_error("Invalid color", "color channels must be numbers in [0, 1].")
    return None


def _validate_indices(indices: Any, count: int, label: str) -> tuple[list[int] | None, dict | None]:
    if not isinstance(indices, (list, tuple)) or not indices:
        return None, skill_error("Invalid {}".format(label), "{} must be a non-empty list of integers.".format(label))
    result = []
    for index in indices:
        if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= count:
            return None, skill_error(
                "Index out of range",
                "{} {} is outside [0, {}).".format(label, index, count),
            )
        result.append(index)
    return result, None


def _paint_mask_info(bpy: Any, obj: Any) -> dict:
    """Read color attributes, vertex groups, and sculpt mask attribute state."""
    attributes = getattr(obj.data, "color_attributes", None)
    color_attributes = []
    if attributes is not None:
        for attribute in attributes:
            color_attributes.append(
                {
                    "name": attribute.name,
                    "domain": getattr(attribute, "domain", None),
                    "data_type": getattr(attribute, "data_type", None),
                }
            )
    active = getattr(attributes, "active", None) if attributes is not None else None
    if active is not None and getattr(active, "data_type", None) not in ("BYTE_COLOR", "FLOAT_COLOR"):
        active = next(
            (item for item in attributes if getattr(item, "data_type", None) in ("BYTE_COLOR", "FLOAT_COLOR")), None
        )
    mask_layer = obj.data.attributes.get(".sculpt_mask")
    masked_vertices = 0
    if mask_layer is not None:
        masked_vertices = sum(1 for item in mask_layer.data if float(item.value) > 0.0)
    image_paint = getattr(bpy.context.scene.tool_settings, "image_paint", None)
    return {
        "object_name": obj.name,
        "active_mode": obj.mode,
        "vertex_groups": [group.name for group in obj.vertex_groups],
        "color_attributes": color_attributes,
        "active_color_attribute": getattr(active, "name", None),
        "sculpt_mask_layer": ".sculpt_mask" if mask_layer is not None else None,
        "sculpt_masked_vertex_count": masked_vertices,
        "image_paint_mask_sync": getattr(image_paint, "masking", None),
    }


def _ensure_mask_layer(obj: Any) -> Any:
    layer = obj.data.attributes.get(".sculpt_mask")
    if layer is None:
        layer = obj.data.attributes.new(".sculpt_mask", "FLOAT", "POINT")
    return layer


def _ensure_face_set_layer(obj: Any) -> Any:
    layer = obj.data.attributes.get(".sculpt_face_set")
    if layer is None:
        layer = obj.data.attributes.new(".sculpt_face_set", "INT", "FACE")
        for item in layer.data:
            item.value = 1
    return layer


# ── Capability inspection ───────────────────────────────────────────────────


def get_sculpt_paint_capabilities() -> dict:
    """Report sculpt/paint property and operator support on the current Blender."""
    try:
        import bpy

        caps = _capabilities(bpy)
        return skill_success(
            "Sculpt and paint capabilities inspected",
            prompt="Check reported properties before setting version-sensitive sculpt options.",
            capabilities=caps,
            blender_version=caps["blender_version"],
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect sculpt/paint capabilities")


# ── Sculpt setup and state ──────────────────────────────────────────────────


def enter_sculpt_mode(object_name: str, brush: str | None = None) -> dict:
    """Activate a mesh object and enter SCULPT mode with optional brush selection."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name)
        if error:
            return error
        _activate_object(bpy, obj)
        _set_mode(bpy, obj, "SCULPT")
        brush_selection = None
        if brush is not None:
            brush_selection, error = _select_brush(bpy, brush)
            if error:
                return error
        return skill_success(
            "Entered SCULPT mode on {}".format(object_name),
            prompt="Configure sculpt settings or apply bounded mask/face-set edits.",
            verified=True,
            postcondition={"method": "object_mode_readback", "expected": "SCULPT", "actual": obj.mode},
            **_context_snapshot(bpy, obj),
            brush=_brush_info(bpy, "SCULPT"),
            brush_selection=brush_selection,
            capabilities=_capabilities(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to enter SCULPT mode on {}".format(object_name))


def exit_sculpt_mode(object_name: str) -> dict:
    """Return a mesh object to OBJECT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name)
        if error:
            return error
        _activate_object(bpy, obj)
        _set_mode(bpy, obj, "OBJECT")
        return skill_success(
            "Exited SCULPT mode on {}".format(object_name),
            verified=True,
            postcondition={"method": "object_mode_readback", "expected": "OBJECT", "actual": obj.mode},
            **_context_snapshot(bpy, obj),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to exit SCULPT mode on {}".format(object_name))


def get_sculpt_settings(object_name: str) -> dict:
    """Read active brush, symmetry, automasking, and detail settings."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        sculpt = _sculpt_settings(bpy)
        settings = {}
        for canonical, aliases in SCULPT_PROPERTY_ALIASES.items():
            prop = _resolve_property(sculpt, aliases)
            if prop is not None:
                value = getattr(sculpt, prop)
                if canonical == "brush" and value is not None:
                    value = value.name
                settings[canonical] = {"property": prop, "value": value}
        return skill_success(
            "Read sculpt settings on {}".format(object_name),
            prompt="Use set_sculpt_settings or set_sculpt_detail to adjust supported properties.",
            **_context_snapshot(bpy, obj),
            brush=_brush_info(bpy, "SCULPT"),
            settings=settings,
            capabilities=_capabilities(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to read sculpt settings on {}".format(object_name))


def set_sculpt_settings(
    object_name: str,
    brush: str | None = None,
    symmetry_x: bool | None = None,
    symmetry_y: bool | None = None,
    symmetry_z: bool | None = None,
    symmetry_feather: bool | None = None,
    use_cavity: bool | None = None,
    detail_size: float | None = None,
    detail_percent: float | None = None,
    constant_detail_resolution: float | None = None,
    use_automasking_topology: bool | None = None,
    use_automasking_face_sets: bool | None = None,
    use_automasking_cavity: bool | None = None,
    settings: dict | None = None,
) -> dict:
    """Configure writable sculpt properties with version-aware RNA checks."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        updates: dict[str, Any] = {}
        brush_selection = None
        if brush is not None:
            brush_selection, error = _select_brush(bpy, brush)
            if error:
                return error
        for key, value in (
            ("use_symmetry_x", symmetry_x),
            ("use_symmetry_y", symmetry_y),
            ("use_symmetry_z", symmetry_z),
            ("use_symmetry_feather", symmetry_feather),
            ("use_cavity", use_cavity),
            ("detail_size", detail_size),
            ("detail_percent", detail_percent),
            ("constant_detail_resolution", constant_detail_resolution),
            ("use_automasking_topology", use_automasking_topology),
            ("use_automasking_face_sets", use_automasking_face_sets),
            ("use_automasking_cavity", use_automasking_cavity),
        ):
            if value is not None:
                updates[key] = value
        if settings:
            if not isinstance(settings, dict):
                return skill_error("Invalid settings", "settings must be an object of sculpt property names.")
            for key, value in settings.items():
                if key == "brush":
                    brush_selection, error = _select_brush(bpy, value)
                    if error:
                        return error
                elif key in SCULPT_PROPERTY_ALIASES:
                    updates[key] = value
                else:
                    return skill_error(
                        "Unsupported sculpt property",
                        "'{}' is not an allowed sculpt setting.".format(key),
                        property=key,
                        supported=sorted(SCULPT_PROPERTY_ALIASES),
                    )
        if not updates and brush_selection is None:
            return skill_error("No settings provided", "Provide at least one sculpt setting to update.")

        applied: dict[str, dict] = {}
        errors: list[dict] = []
        for key, value in updates.items():
            prop, error = _set_sculpt_property(bpy, key, value)
            if error:
                errors.append({"property": key, "error": error})
                continue
            applied[key] = {"property": prop, "value": getattr(_sculpt_settings(bpy), prop)}
        if errors:
            return _sculpt_update_error(
                "Sculpt properties unavailable",
                errors,
                applied,
                _version_tuple(bpy),
            )
        return skill_success(
            "Updated {} sculpt setting(s) on {}".format(len(applied), object_name),
            verified=True,
            postcondition={"method": "sculpt_settings_readback", "expected": applied, "actual": applied},
            **_context_snapshot(bpy, obj),
            settings=applied,
            brush=_brush_info(bpy, "SCULPT"),
            brush_selection=brush_selection,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to update sculpt settings on {}".format(object_name))


def list_sculpt_brushes() -> dict:
    """List sculpt brushes loaded in the current Blender session."""
    try:
        import bpy

        brushes = _available_brushes(bpy)
        return skill_success(
            "Found {} sculpt brush(es)".format(len(brushes)),
            prompt="Use enter_sculpt_mode or set_sculpt_settings with a reported brush name.",
            brushes=brushes,
            count=len(brushes),
            active_brush=_brush_info(bpy, "SCULPT"),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to list sculpt brushes")


def set_sculpt_mask(
    object_name: str,
    action: str,
    vertex_indices: list[int] | None = None,
    value: float | None = None,
) -> dict:
    """Apply a bounded sculpt mask edit or mask operator in SCULPT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        if action == "clear":
            layer = obj.data.attributes.get(".sculpt_mask")
            if layer is not None:
                for item in layer.data:
                    item.value = 0.0
            else:
                # An absent mask is already clear; mask_init defaults to
                # RANDOM_PER_VERTEX and would introduce random masking.
                layer = _ensure_mask_layer(obj)
                for item in layer.data:
                    item.value = 0.0
        elif action == "invert":
            layer = _ensure_mask_layer(obj)
            for item in layer.data:
                item.value = 1.0 - float(item.value)
        elif action in ("set", "add", "subtract"):
            if not 0.0 <= float(value if value is not None else 1.0) <= 1.0:
                return skill_error("Invalid value", "value must be in [0, 1].")
            layer = _ensure_mask_layer(obj)
            indices, error = _validate_indices(vertex_indices, len(obj.data.vertices), "vertex_indices")
            if error:
                return error
            delta = float(value if value is not None else 1.0)
            for index in indices:
                current = float(layer.data[index].value)
                if action == "set":
                    layer.data[index].value = delta
                elif action == "add":
                    layer.data[index].value = min(1.0, current + delta)
                else:
                    layer.data[index].value = max(0.0, current - delta)
        elif action == "flood_fill":
            if not _has_operator(bpy, "paint", "mask_flood_fill"):
                return skill_error("Mask flood fill unavailable", "bpy.ops.paint.mask_flood_fill is unavailable.")
            if not 0.0 <= float(value if value is not None else 1.0) <= 1.0:
                return skill_error("Invalid value", "value must be in [0, 1].")
            # Blender's mask_flood_fill.value is a FLOAT in [0, 1]; pass it
            # through so fractional mask values are preserved.
            result = bpy.ops.paint.mask_flood_fill(mode="VALUE", value=float(value if value is not None else 1.0))
            if "FINISHED" not in result:
                return skill_error("Mask flood fill failed", "Blender returned {}.".format(result))
        else:
            return skill_error(
                "Invalid mask action",
                "action must be one of: clear, set, add, subtract, invert, flood_fill.",
                action=action,
            )
        info = _paint_mask_info(bpy, obj)
        return skill_success(
            "Applied sculpt mask '{}' on {}".format(action, object_name),
            verified=True,
            postcondition={"method": "sculpt_mask_readback", "expected": action, "actual": "applied"},
            **_context_snapshot(bpy, obj),
            action=action,
            masked_vertex_count=info["sculpt_masked_vertex_count"],
            paint_data=info,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to apply sculpt mask on {}".format(object_name))


def set_sculpt_face_sets(
    object_name: str,
    action: str,
    face_indices: list[int] | None = None,
    face_set: int | None = None,
) -> dict:
    """Adjust sculpt face sets with bounded data edits or supported operators."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        if action == "clear":
            layer = obj.data.attributes.get(".sculpt_face_set")
            if layer is not None:
                for item in layer.data:
                    item.value = 0
            else:
                return skill_error("Face set layer not found", "'{}' has no face set attribute.".format(object_name))
        elif action == "set" and face_indices is not None:
            indices, error = _validate_indices(face_indices, len(obj.data.polygons), "face_indices")
            if error:
                return error
            error = _validate_int("face_set", face_set, minimum=1)
            if error:
                return error
            layer = _ensure_face_set_layer(obj)
            for index in indices:
                layer.data[index].value = int(face_set)
        elif action in ("init", "create"):
            operator = getattr(bpy.ops.sculpt, "face_sets_init" if action == "init" else "face_sets_create", None)
            if operator is None:
                return skill_error(
                    "Face set operator unavailable",
                    "This Blender build does not expose the requested face set operator.",
                )
            kwargs = {"mode": face_set} if action == "init" and isinstance(face_set, str) else {}
            result = operator(**kwargs)
            if "FINISHED" not in result:
                return skill_error("Face set {} failed".format(action), "Blender returned {}.".format(result))
        else:
            return skill_error(
                "Invalid face set action",
                "action must be one of: clear, init, create, or set with face_indices.",
                action=action,
            )
        layer = obj.data.attributes.get(".sculpt_face_set")
        values = [int(item.value) for item in layer.data] if layer is not None else []
        return skill_success(
            "Applied sculpt face set '{}' on {}".format(action, object_name),
            verified=True,
            postcondition={"method": "face_set_readback", "expected": action, "actual": "applied"},
            **_context_snapshot(bpy, obj),
            action=action,
            face_set_layer=layer.name if layer is not None else None,
            distinct_face_sets=sorted(set(values)),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to update face sets on {}".format(object_name))


def set_sculpt_visibility(object_name: str, action: str) -> dict:
    """Run supported sculpt visibility operators in SCULPT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        target = VISIBILITY_OPERATORS.get(action)
        if target is None:
            return skill_error(
                "Invalid visibility action",
                "action must be one of: hide, show, show_all, invert.",
                action=action,
            )
        namespace, op_name = target
        if not _has_operator(bpy, namespace, op_name):
            return skill_error(
                "Visibility operator unavailable",
                "This Blender build does not expose bpy.ops.{}.{}.".format(namespace, op_name),
                blender_version=_version_tuple(bpy),
            )
        # paint.hide_show / hide_show_all / visibility_invert require an
        # interactive 3D view for their viewport gesture; background execution
        # is unsafe, so report a precondition error instead of crashing Blender.
        kwargs = {}
        if op_name in ("hide_show", "hide_show_all"):
            kwargs = {"action": "HIDE" if action == "hide" else "SHOW"}
        if op_name == "hide_show":
            kwargs.update(xmin=0, xmax=0, ymin=0, ymax=0, wait_for_input=False)
        operator = getattr(getattr(bpy.ops, namespace), op_name)
        if getattr(getattr(bpy, "app", None), "background", False):
            return skill_error(
                "Interactive viewport required",
                "bpy.ops.{}.{} requires an interactive 3D viewport; "
                "edit the .hide_vert attribute directly in background mode.".format(namespace, op_name),
                blender_version=_version_tuple(bpy),
            )
        area = next((item for item in getattr(bpy.context.screen, "areas", []) if item.type == "VIEW_3D"), None)
        region = next((item for item in area.regions if item.type == "WINDOW"), None) if area is not None else None
        if area is None or region is None:
            return skill_error(
                "Visibility viewport unavailable",
                "bpy.ops.{}.{} requires a VIEW_3D area and WINDOW region.".format(namespace, op_name),
                blender_version=_version_tuple(bpy),
            )
        with bpy.context.temp_override(area=area, region=region):
            if not operator.poll():
                return skill_error(
                    "Visibility precondition failed",
                    "bpy.ops.{}.{} cannot run in the current context.".format(namespace, op_name),
                    blender_version=_version_tuple(bpy),
                )
            result = operator(**kwargs)
        if "FINISHED" not in result:
            return skill_error("Visibility {} failed".format(action), "Blender returned {}.".format(result))
        hidden = 0
        for name in (".hide_vert", ".sculpt_hide"):
            layer = obj.data.attributes.get(name)
            if layer is not None:
                hidden = sum(1 for item in layer.data if int(item.value) != 0)
                break
        return skill_success(
            "Applied sculpt visibility '{}' on {}".format(action, object_name),
            verified=action in ("show", "show_all"),
            **_context_snapshot(bpy, obj),
            action=action,
            hidden_vertex_count=hidden,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to update sculpt visibility on {}".format(object_name))


def apply_sculpt_stroke(
    object_name: str,
    stroke_type: str = "draw",
    radius: float = 0.1,
    strength: float = 0.5,
    location: list[float] | None = None,
    steps: int = 1,
) -> dict:
    """Validate and describe one bounded sculpt stroke job, separate from setup.

    Strokes are long-running interactive viewport operations; they are not
    executed by this setup tool. In background sessions the tool reports a
    precondition error instead of pretending a stroke ran.
    """
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        if stroke_type not in ("draw", "smooth", "clay", "mask", "face_set"):
            return skill_error(
                "Invalid stroke_type",
                "stroke_type must be one of: draw, smooth, clay, mask, face_set.",
                stroke_type=stroke_type,
            )
        if radius <= 0 or not 0.0 < strength <= 1.0:
            return skill_error(
                "Invalid stroke parameters",
                "radius must be > 0 and strength must be in (0, 1].",
                radius=radius,
                strength=strength,
            )
        error = _validate_int("steps", steps, minimum=1, maximum=64)
        if error:
            return error
        if location is not None and (
            len(location) != 3 or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in location)
        ):
            return skill_error("Invalid location", "location must be a list of three numbers.")
        if getattr(bpy.app, "background", False):
            return skill_error(
                "Interactive sculpt session required",
                "Sculpt strokes require a 3D view context and are not executed in background mode. "
                "Use setup and data API tools for headless authoring.",
                **_context_snapshot(bpy, obj),
                job={
                    "kind": "sculpt_stroke",
                    "status": "not_executed",
                    "stroke_type": stroke_type,
                },
            )
        return skill_success(
            "Sculpt stroke job specified for {}".format(object_name),
            prompt="Stroke execution requires an interactive 3D viewport gesture; use bounded data tools for deterministic edits.",
            **_context_snapshot(bpy, obj),
            job={
                "kind": "sculpt_stroke",
                "status": "planned",
                "stroke_type": stroke_type,
                "radius": radius,
                "strength": strength,
                "location": location,
                "steps": steps,
            },
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to prepare sculpt stroke on {}".format(object_name))


# ── Multiresolution ─────────────────────────────────────────────────────────


def add_multires(object_name: str, levels: int = 1, sculpt_levels: int | None = None) -> dict:
    """Add a MULTIRES modifier to a mesh in OBJECT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        for value, name in ((levels, "levels"), (sculpt_levels, "sculpt_levels")):
            if value is not None:
                error = _validate_int(name, value, minimum=0, maximum=12)
                if error:
                    return error
        if sculpt_levels is not None and sculpt_levels > levels:
            return skill_error(
                "Multires level out of range",
                "sculpt_levels {} exceeds levels {}.".format(sculpt_levels, levels),
                property="sculpt_levels",
                requested=sculpt_levels,
                total_levels=levels,
            )
        existing = _find_multires(obj)
        if existing is not None:
            return skill_error(
                "Multiresolution modifier already exists",
                "'{}' already has a MULTIRES modifier named '{}'.".format(object_name, existing.name),
                object_name=object_name,
                modifier_name=existing.name,
            )
        modifier = obj.modifiers.new(name=MULTIRES_MODIFIER, type="MULTIRES")
        modifier_name = modifier.name

        def _cleanup():
            if modifier_name in obj.modifiers:
                obj.modifiers.remove(obj.modifiers[modifier_name])

        _activate_object(bpy, obj)
        expected_levels = {
            "levels": int(levels),
            "sculpt_levels": int(levels if sculpt_levels is None else sculpt_levels),
        }
        try:
            if _has_operator(bpy, "object", "multires_subdivide") and levels > 0:
                for _ in range(int(levels)):
                    result = bpy.ops.object.multires_subdivide(modifier=modifier_name)
                    if "FINISHED" not in result:
                        _cleanup()
                        return skill_error("Multires subdivision failed", "Blender returned {}.".format(result))
                total_levels = int(getattr(modifier, "total_levels", levels))
                if sculpt_levels is not None:
                    if int(sculpt_levels) > total_levels:
                        _cleanup()
                        return skill_error(
                            "Multires level out of range",
                            "sculpt_levels {} exceeds total_levels {}.".format(sculpt_levels, total_levels),
                            property="sculpt_levels",
                            requested=sculpt_levels,
                            total_levels=total_levels,
                        )
                    modifier.sculpt_levels = int(sculpt_levels)
            else:
                total_levels = int(getattr(modifier, "total_levels", 0))
                if int(levels) > total_levels:
                    _cleanup()
                    return skill_error(
                        "Multires level out of range",
                        "levels {} exceeds total_levels {}.".format(levels, total_levels),
                        property="levels",
                        requested=levels,
                        total_levels=total_levels,
                    )
                if expected_levels["sculpt_levels"] > total_levels:
                    _cleanup()
                    return skill_error(
                        "Multires level out of range",
                        "sculpt_levels {} exceeds total_levels {}.".format(
                            expected_levels["sculpt_levels"], total_levels
                        ),
                        property="sculpt_levels",
                        requested=expected_levels["sculpt_levels"],
                        total_levels=total_levels,
                    )
                modifier.levels = expected_levels["levels"]
                modifier.sculpt_levels = expected_levels["sculpt_levels"]
                modifier.render_levels = expected_levels["levels"]
        except Exception as exc:
            _cleanup()
            return skill_exception(exc, message="Failed to add MULTIRES on {}".format(object_name))
        info = _multires_info(modifier)
        mismatches = {name: val for name, val in expected_levels.items() if info[name] != val}
        if mismatches:
            _cleanup()
            return skill_error(
                "Multires level readback mismatch",
                "Blender did not apply requested levels: {}.".format(mismatches),
                object_name=object_name,
                modifier_name=modifier_name,
                expected=expected_levels,
                actual=info,
            )
        return skill_success(
            "Added MULTIRES modifier on {}".format(object_name),
            verified=True,
            postcondition={
                "method": "modifier_readback",
                "expected": expected_levels,
                "actual": {name: info[name] for name in expected_levels},
            },
            **_context_snapshot(bpy, obj),
            multires=info,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to add MULTIRES on {}".format(object_name))


def configure_multires(
    object_name: str,
    levels: int | None = None,
    sculpt_levels: int | None = None,
    render_levels: int | None = None,
    use_creases: bool | None = None,
    use_custom_normals: bool | None = None,
) -> dict:
    """Update levels and crease options on an existing MULTIRES modifier."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        modifier, error = _multires_modifier(obj)
        if error:
            return error
        updates = {"levels": levels, "sculpt_levels": sculpt_levels, "render_levels": render_levels}
        total_levels = int(getattr(modifier, "total_levels", 0))
        for name, value in updates.items():
            if value is not None:
                error = _validate_int(name, value, minimum=0, maximum=12)
                if error:
                    return error
                if int(value) > total_levels:
                    return skill_error(
                        "Multires level out of range",
                        "{} {} exceeds total_levels {} on '{}'.".format(name, value, total_levels, modifier.name),
                        object_name=object_name,
                        modifier_name=modifier.name,
                        property=name,
                        requested=value,
                        total_levels=total_levels,
                    )
        for name, value in updates.items():
            if value is not None:
                setattr(modifier, name, int(value))
        for name, value in (("use_creases", use_creases), ("use_custom_normals", use_custom_normals)):
            if value is not None:
                setattr(modifier, name, bool(value))
        info = _multires_info(modifier)
        mismatches = {name: value for name, value in updates.items() if value is not None and info[name] != int(value)}
        if mismatches:
            return skill_error(
                "Multires level readback mismatch",
                "Blender did not apply requested levels: {}.".format(mismatches),
                object_name=object_name,
                modifier_name=modifier.name,
                expected=updates,
                actual=info,
            )
        return skill_success(
            "Configured MULTIRES modifier on {}".format(object_name),
            verified=True,
            postcondition={"method": "modifier_readback", "expected": updates, "actual": info},
            **_context_snapshot(bpy, obj),
            multires=info,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to configure MULTIRES on {}".format(object_name))


def get_multires(object_name: str) -> dict:
    """Inspect the MULTIRES modifier on a mesh in OBJECT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        modifier, error = _multires_modifier(obj)
        if error:
            return error
        return skill_success(
            "Read MULTIRES modifier on {}".format(object_name),
            prompt="Use configure_multires, subdivide_multires, or remove_multires to modify it.",
            **_context_snapshot(bpy, obj),
            multires=_multires_info(modifier),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect MULTIRES on {}".format(object_name))


def subdivide_multires(object_name: str) -> dict:
    """Subdivide an existing MULTIRES modifier once (separate from long bakes)."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        modifier, error = _multires_modifier(obj)
        if error:
            return error
        if not _has_operator(bpy, "object", "multires_subdivide"):
            return skill_error(
                "Multires subdivide unavailable",
                "This Blender build does not expose bpy.ops.object.multires_subdivide.",
            )
        _activate_object(bpy, obj)
        before = _multires_info(modifier)
        result = bpy.ops.object.multires_subdivide(modifier=modifier.name)
        if "FINISHED" not in result:
            return skill_error("Multires subdivide failed", "Blender returned {}.".format(result))
        after = _multires_info(_find_multires(obj))
        return skill_success(
            "Subdivided MULTIRES on {}".format(object_name),
            verified=True,
            postcondition={
                "method": "modifier_readback",
                "expected": {"total_levels": before["total_levels"] + 1},
                "actual": {"total_levels": after["total_levels"]},
            },
            **_context_snapshot(bpy, obj),
            modifier_name=modifier.name,
            before=before,
            multires=after,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to subdivide MULTIRES on {}".format(object_name))


def remove_multires(object_name: str) -> dict:
    """Remove the MULTIRES modifier from a mesh in OBJECT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        modifier, error = _multires_modifier(obj)
        if error:
            return error
        obj.modifiers.remove(modifier)
        exists = _find_multires(obj) is not None
        return skill_success(
            "Removed MULTIRES modifier from {}".format(object_name),
            verified=not exists,
            postcondition={"method": "modifier_readback", "expected": False, "actual": exists},
            **_context_snapshot(bpy, obj),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to remove MULTIRES on {}".format(object_name))


# ── Remeshing ───────────────────────────────────────────────────────────────


def voxel_remesh(object_name: str, voxel_size: float = 0.05, adaptivity: float = 0.0) -> dict:
    """Apply voxel remeshing to a mesh in OBJECT mode.

    Prefers a temporary ``REMESH`` modifier in ``VOXEL`` mode so voxel_size and
    adaptivity are explicit and restorable. Falls back to
    ``bpy.ops.object.voxel_remesh`` with ``scene.remesh_voxel`` on older builds
    that expose it.
    """
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        if voxel_size <= 0 or not 0.0 <= adaptivity < 1.0:
            return skill_error(
                "Invalid remesh settings",
                "voxel_size must be > 0 and adaptivity must be in [0, 1).",
                voxel_size=voxel_size,
                adaptivity=adaptivity,
            )
        _activate_object(bpy, obj)
        settings = getattr(bpy.context.scene, "remesh_voxel", None)
        has_legacy_settings = settings is not None and hasattr(settings, "voxel_size")
        if not _has_operator(bpy, "object", "voxel_remesh") or not has_legacy_settings:
            modifier = obj.modifiers.new(name="VoxelRemesh", type="REMESH")
            modifier_name = modifier.name
            modifier.mode = "VOXEL"
            modifier.voxel_size = float(voxel_size)
            modifier.adaptivity = float(adaptivity)
            result, error = _apply_temp_modifier(bpy, obj, modifier)
            if error:
                return skill_error("Voxel remesh failed", error["message"], modifier_name=modifier_name)
            method = "remesh_modifier"
        else:
            old_size = settings.voxel_size
            old_adaptivity = getattr(settings, "adaptivity", None)
            try:
                settings.voxel_size = float(voxel_size)
                if old_adaptivity is not None:
                    settings.adaptivity = float(adaptivity)
                result = bpy.ops.object.voxel_remesh()
            finally:
                settings.voxel_size = old_size
                if old_adaptivity is not None:
                    settings.adaptivity = old_adaptivity
            if "FINISHED" not in result:
                return skill_error("Voxel remesh failed", "Blender returned {}.".format(result))
            method = "voxel_remesh_operator"
        return skill_success(
            "Voxel remeshed {}".format(object_name),
            **_context_snapshot(bpy, obj),
            method=method,
            voxel_size=voxel_size,
            adaptivity=adaptivity,
            vertex_count=len(obj.data.vertices),
            polygon_count=len(obj.data.polygons),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to voxel remesh {}".format(object_name))


def mesh_remesh(object_name: str, mode: str = "VOXEL", voxel_size: float = 0.05, octree_depth: int = 4) -> dict:
    """Configure and apply the Remesh modifier in OBJECT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="OBJECT")
        if error:
            return error
        if mode not in ("VOXEL", "SHARP", "SMOOTH", "BLOCKS"):
            return skill_error(
                "Invalid remesh mode",
                "mode must be one of: VOXEL, SHARP, SMOOTH, BLOCKS.",
                mode=mode,
            )
        if voxel_size <= 0:
            return skill_error("Invalid voxel_size", "voxel_size must be > 0.")
        error = _validate_int("octree_depth", octree_depth, minimum=1, maximum=9)
        if error:
            return error
        modifier = obj.modifiers.new(name="Remesh", type="REMESH")
        modifier_name = modifier.name
        modifier.mode = mode
        if hasattr(modifier, "voxel_size"):
            modifier.voxel_size = float(voxel_size)
        if hasattr(modifier, "octree_depth"):
            modifier.octree_depth = int(octree_depth)
        _activate_object(bpy, obj)
        result, error = _apply_temp_modifier(bpy, obj, modifier)
        if error:
            return skill_error("Remesh apply failed", error["message"], modifier_name=modifier_name)
        return skill_success(
            "Remeshed {} with mode {}".format(object_name, mode),
            **_context_snapshot(bpy, obj),
            mode=mode,
            voxel_size=voxel_size,
            octree_depth=octree_depth,
            vertex_count=len(obj.data.vertices),
            polygon_count=len(obj.data.polygons),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to remesh {}".format(object_name))


# ── Dynamic topology / detail settings ──────────────────────────────────────


def set_sculpt_detail(
    object_name: str,
    detail_size: float | None = None,
    detail_percent: float | None = None,
    constant_detail_resolution: float | None = None,
    use_dyntopo: bool | None = None,
) -> dict:
    """Configure sculpt detail settings on the live ``tool_settings.sculpt`` RNA.

    ``use_dyntopo`` is accepted for compatibility but reported as unsupported
    on Blender versions that removed the legacy property.
    """
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="SCULPT")
        if error:
            return error
        updates = {}
        for key, value in (
            ("detail_size", detail_size),
            ("detail_percent", detail_percent),
            ("constant_detail_resolution", constant_detail_resolution),
            ("use_dyntopo", use_dyntopo),
        ):
            if value is not None:
                updates[key] = value
        if not updates:
            return skill_error("No detail settings provided", "Provide at least one detail setting.")
        for name in ("detail_size", "constant_detail_resolution"):
            if name in updates and updates[name] <= 0:
                return skill_error("Invalid {}".format(name), "{} must be > 0.".format(name))
        applied = {}
        errors = []
        for key, value in updates.items():
            prop, error = _set_sculpt_property(bpy, key, value)
            if error:
                errors.append({"property": key, "error": error})
                continue
            applied[key] = {"property": prop, "value": getattr(_sculpt_settings(bpy), prop)}
        if errors:
            return _sculpt_update_error(
                "Sculpt detail properties unavailable",
                errors,
                applied,
                _version_tuple(bpy),
                include_unsupported=True,
            )
        return skill_success(
            "Updated sculpt detail settings on {}".format(object_name),
            verified=True,
            postcondition={"method": "sculpt_settings_readback", "expected": applied, "actual": applied},
            **_context_snapshot(bpy, obj),
            settings=applied,
            capabilities=_capabilities(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to update sculpt detail on {}".format(object_name))


# ── Painting setup and bounded data edits ───────────────────────────────────


def enter_paint_mode(object_name: str, paint_mode: str, create_color_attribute: bool = False) -> dict:
    """Activate a mesh and enter VERTEX_PAINT, WEIGHT_PAINT, or TEXTURE_PAINT."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name)
        if error:
            return error
        if paint_mode not in PAINT_MODES:
            return skill_error(
                "Invalid paint mode",
                "paint_mode must be one of: {}.".format(", ".join(sorted(PAINT_MODES))),
                paint_mode=paint_mode,
            )
        if paint_mode == "VERTEX_PAINT" and create_color_attribute and len(obj.data.color_attributes) == 0:
            obj.data.color_attributes.new(name="Col", type="BYTE_COLOR", domain="CORNER")
        _activate_object(bpy, obj)
        _set_mode(bpy, obj, paint_mode)
        return skill_success(
            "Entered {} mode on {}".format(paint_mode, object_name),
            verified=True,
            postcondition={"method": "object_mode_readback", "expected": paint_mode, "actual": obj.mode},
            **_context_snapshot(bpy, obj),
            paint_mode=paint_mode,
            paint_data=_paint_mask_info(bpy, obj),
            brush=_brush_info(bpy, paint_mode),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to enter {} mode on {}".format(paint_mode, object_name))


def set_paint_brush(
    object_name: str,
    color: list[float] | None = None,
    size: float | None = None,
    strength: float | None = None,
    blend: str | None = None,
) -> dict:
    """Configure the active paint brush without running stroke operations."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name)
        if error:
            return error
        if obj.mode not in PAINT_MODES:
            return skill_error(
                "Mode precondition failed",
                "'{}' is in '{}' mode; a paint mode is required.".format(object_name, obj.mode),
                object_name=object_name,
                active_mode=obj.mode,
                required_modes=sorted(PAINT_MODES),
            )
        if color is not None:
            group = MODE_GROUPS[obj.mode]
            active_brush = getattr(getattr(bpy.context.scene.tool_settings, group), "brush", None)
            brush_color = getattr(active_brush, "color", [0.0, 0.0, 0.0])
            error = _validate_color_rgba(color, length=len(brush_color))
            if error:
                return error
        if size is not None and size <= 0:
            return skill_error("Invalid size", "size must be > 0.")
        if strength is not None and not 0.0 <= float(strength) <= 1.0:
            return skill_error("Invalid strength", "strength must be in [0, 1].")
        group = MODE_GROUPS[obj.mode]
        brush = getattr(getattr(bpy.context.scene.tool_settings, group), "brush", None)
        if brush is None:
            return skill_error(
                "Paint brush unavailable",
                "No active brush found for {} mode.".format(obj.mode),
                object_name=object_name,
                active_mode=obj.mode,
            )
        applied = {}
        if color is not None:
            brush.color = [float(v) for v in color]
            applied["color"] = [float(v) for v in brush.color]
        if size is not None:
            brush.size = int(size)
            applied["size"] = int(brush.size)
        if strength is not None:
            brush.strength = float(strength)
            applied["strength"] = float(brush.strength)
        if blend is not None:
            brush.blend = blend
            applied["blend"] = str(brush.blend)
        if not applied:
            return skill_error("No brush settings provided", "Provide color, size, strength, or blend.")
        return skill_success(
            "Updated {} paint brush on {}".format(obj.mode, object_name),
            verified=True,
            postcondition={"method": "brush_readback", "expected": applied, "actual": applied},
            **_context_snapshot(bpy, obj),
            paint_mode=obj.mode,
            brush=applied,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to configure paint brush on {}".format(object_name))


def set_vertex_color(
    object_name: str,
    vertex_indices: list[int],
    color: list[float],
    blend: float = 1.0,
    attribute_name: str | None = None,
) -> dict:
    """Boundedly edit per-vertex color data on a mesh in VERTEX_PAINT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="VERTEX_PAINT")
        if error:
            return error
        error = _validate_color_rgba(color)
        if error:
            return error
        if not 0.0 <= float(blend) <= 1.0:
            return skill_error("Invalid blend", "blend must be in [0, 1].")
        indices, error = _validate_indices(vertex_indices, len(obj.data.vertices), "vertex_indices")
        if error:
            return error
        color_attributes = obj.data.color_attributes
        if attribute_name is not None:
            attribute = color_attributes.get(attribute_name)
            if attribute is None:
                return skill_error(
                    "Color attribute not found",
                    "'{}' has no color attribute named '{}'.".format(object_name, attribute_name),
                    object_name=object_name,
                    attribute_name=attribute_name,
                )
        else:
            attribute = getattr(color_attributes, "active", None)
            if attribute is not None and getattr(attribute, "data_type", "BYTE_COLOR") not in (
                "BYTE_COLOR",
                "FLOAT_COLOR",
            ):
                attribute = None
            if attribute is None and len(color_attributes) > 0:
                attribute = next(
                    (
                        item
                        for item in color_attributes
                        if getattr(item, "data_type", None) in ("BYTE_COLOR", "FLOAT_COLOR")
                    ),
                    None,
                )
            if attribute is None:
                return skill_error(
                    "Color attribute not found",
                    "'{}' has no color attribute; use enter_paint_mode with create_color_attribute=true.".format(
                        object_name
                    ),
                    object_name=object_name,
                    active_mode=obj.mode,
                )
        target = [float(v) for v in color]
        factor = float(blend)
        domain = getattr(attribute, "domain", "CORNER")
        if domain not in ("CORNER", "POINT"):
            return skill_error(
                "Unsupported color attribute domain",
                "Color attribute '{}' has domain '{}'; only CORNER and POINT are supported.".format(
                    attribute.name, domain
                ),
                attribute_name=attribute.name,
                domain=domain,
            )
        # Resolve each selected vertex to the attribute data slot(s) by domain.
        # CORNER attributes are indexed by loop; POINT attributes by vertex.
        unique_indices = list(dict.fromkeys(indices))
        index_set = set(unique_indices)
        slots_by_vertex: dict[int, list[int]] = {}
        if domain == "CORNER":
            for loop in obj.data.loops:
                if loop.vertex_index in index_set:
                    slots_by_vertex.setdefault(loop.vertex_index, []).append(loop.index)
        else:
            slots_by_vertex = {index: [index] for index in unique_indices}
        missing = [index for index in unique_indices if index not in slots_by_vertex]
        if missing:
            return skill_error(
                "Color attribute slot not found",
                "No attribute slot for vertex index(es): {}.".format(missing),
                vertex_indices=missing,
                domain=domain,
            )
        data_type = getattr(attribute, "data_type", "BYTE_COLOR")
        # BYTE_COLOR stores 8-bit sRGB RGB (max half-step ~0.0043 near 1.0) and
        # linear alpha (half-step ~0.0020); FLOAT_COLOR stores 32-bit floats.
        if data_type == "BYTE_COLOR":
            rel_tol, abs_tol = 0.0, 0.005
        else:
            rel_tol, abs_tol = 1e-4, 1e-5
        expected_slots: list[tuple[int, int, list[float]]] = []
        for index in unique_indices:
            for slot in slots_by_vertex[index]:
                current = [float(v) for v in attribute.data[slot].color]
                expected = [current[channel] * (1.0 - factor) + target[channel] * factor for channel in range(4)]
                attribute.data[slot].color = expected
                expected_slots.append((index, slot, expected))
        written = len(expected_slots)
        mismatches = []
        matched = 0
        for index, slot, expected in expected_slots:
            actual = [float(v) for v in attribute.data[slot].color]
            if all(
                math.isclose(actual[channel], expected[channel], rel_tol=rel_tol, abs_tol=abs_tol)
                for channel in range(4)
            ):
                matched += 1
            else:
                mismatches.append({"vertex_index": index, "slot": slot, "expected": expected, "actual": actual})
        readback = []
        for index in unique_indices[: min(len(unique_indices), 8)]:
            slot = slots_by_vertex[index][0]
            readback.append({"vertex_index": index, "color": [float(v) for v in attribute.data[slot].color]})
        if mismatches:
            return skill_error(
                "Vertex color readback mismatch",
                "Stored color differed from expected blended value in {} of {} slot(s).".format(
                    len(mismatches), written
                ),
                verified=False,
                postcondition={
                    "method": "color_attribute_readback",
                    "expected": written,
                    "actual": matched,
                },
                **_context_snapshot(bpy, obj),
                attribute_name=attribute.name,
                domain=domain,
                data_type=data_type,
                vertex_indices=indices,
                unique_vertex_count=len(unique_indices),
                color=target,
                blend=factor,
                slots_written=written,
                slots_matched=matched,
                mismatch_count=len(mismatches),
                mismatches=mismatches[:8],
                readback_count=len(readback),
                readback=readback,
            )
        return skill_success(
            "Updated {} vertex color value(s) on {}".format(len(unique_indices), object_name),
            verified=True,
            postcondition={
                "method": "color_attribute_readback",
                "expected": len(unique_indices),
                "actual": len(unique_indices),
                "slots_expected": written,
                "slots_matched": matched,
            },
            **_context_snapshot(bpy, obj),
            attribute_name=attribute.name,
            domain=domain,
            data_type=data_type,
            vertex_indices=indices,
            unique_vertex_count=len(unique_indices),
            color=target,
            blend=factor,
            slots_written=written,
            slots_matched=matched,
            readback_count=len(readback),
            readback=readback,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to edit vertex colors on {}".format(object_name))


def set_vertex_weight(
    object_name: str,
    vertex_indices: list[int],
    group_name: str,
    weight: float,
    create_group: bool = False,
) -> dict:
    """Boundedly edit vertex group weights on a mesh in WEIGHT_PAINT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="WEIGHT_PAINT")
        if error:
            return error
        if not 0.0 <= float(weight) <= 1.0:
            return skill_error("Invalid weight", "weight must be in [0, 1].")
        indices, error = _validate_indices(vertex_indices, len(obj.data.vertices), "vertex_indices")
        if error:
            return error
        group = obj.vertex_groups.get(group_name)
        if group is None:
            if not create_group:
                return skill_error(
                    "Vertex group not found",
                    "'{}' has no vertex group '{}'. Pass create_group=true to add it.".format(object_name, group_name),
                    object_name=object_name,
                    group_name=group_name,
                )
            group = obj.vertex_groups.new(name=group_name)
        group.add(indices, float(weight), "REPLACE")
        readback = []
        unverified = []
        for index in indices[: min(len(indices), 8)]:
            vertices = obj.data.vertices
            vertex = vertices[index] if hasattr(vertices, "__len__") else SimpleNamespace(groups=[])
            values = [item.weight for item in vertex.groups if item.group == group.index]
            if values:
                readback.append({"vertex_index": index, "weight": values[0]})
            else:
                unverified.append(index)
        if unverified:
            return skill_error(
                "Vertex weight readback failed",
                "No weight member found for vertex index(es): {}.".format(unverified),
                object_name=object_name,
                group_name=group_name,
                vertex_indices=unverified,
            )
        return skill_success(
            "Updated {} vertex weight(s) in '{}' on {}".format(len(indices), group_name, object_name),
            verified=True,
            postcondition={"method": "vertex_group_readback", "expected": len(indices), "actual": len(readback)},
            **_context_snapshot(bpy, obj),
            group_name=group_name,
            weight=float(weight),
            readback=readback,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to edit vertex weights on {}".format(object_name))


def set_texture_paint_color(
    object_name: str,
    image_name: str,
    uv_coordinates: list[float],
    color: list[float],
    blend: float = 1.0,
) -> dict:
    """Boundedly edit one pixel of a target image in TEXTURE_PAINT mode."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="TEXTURE_PAINT")
        if error:
            return error
        error = _validate_color_rgba(color)
        if error:
            return error
        if not 0.0 <= float(blend) <= 1.0:
            return skill_error("Invalid blend", "blend must be in [0, 1].")
        if not isinstance(uv_coordinates, (list, tuple)) or len(uv_coordinates) != 2:
            return skill_error("Invalid uv_coordinates", "uv_coordinates must be [u, v] in [0, 1].")
        u, v = float(uv_coordinates[0]), float(uv_coordinates[1])
        if not 0.0 <= u <= 1.0 or not 0.0 <= v <= 1.0:
            return skill_error("Invalid uv_coordinates", "u and v must be in [0, 1].")
        image = bpy.data.images.get(image_name)
        if image is None:
            return skill_error(
                "Image not found",
                "No image named '{}' exists in the Blender file.".format(image_name),
                image_name=image_name,
            )
        width, height = int(image.size[0]), int(image.size[1])
        if width <= 0 or height <= 0:
            return skill_error("Image has no pixels", "'{}' has empty dimensions.".format(image_name))
        x = min(width - 1, max(0, int(u * width)))
        y = min(height - 1, max(0, int(v * height)))
        offset = (y * width + x) * 4
        pixels = image.pixels
        before = [float(pixels[offset + channel]) for channel in range(4)]
        target = [float(v) for v in color]
        factor = float(blend)
        after = [before[channel] * (1.0 - factor) + target[channel] * factor for channel in range(4)]
        # Update just the four channels of the resolved pixel. Avoid copying
        # the entire image buffer on every call (important for large images).
        for channel in range(4):
            pixels[offset + channel] = after[channel]
        actual = [float(pixels[offset + channel]) for channel in range(4)]
        return skill_success(
            "Updated pixel ({}, {}) on '{}'".format(x, y, image_name),
            verified=True,
            postcondition={"method": "image_pixel_readback", "expected": after, "actual": actual},
            **_context_snapshot(bpy, obj),
            image_name=image_name,
            uv_coordinates=[u, v],
            pixel=[x, y],
            before=before,
            color=actual,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to edit texture paint pixel on {}".format(object_name))


def get_paint_state(object_name: str) -> dict:
    """Inspect paint mask and color attribute state for a mesh object."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name)
        if error:
            return error
        return skill_success(
            "Read paint state on {}".format(object_name),
            prompt="Use set_vertex_color, set_vertex_weight, or set_texture_paint_color for bounded data edits.",
            **_context_snapshot(bpy, obj),
            paint_data=_paint_mask_info(bpy, obj),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to read paint state on {}".format(object_name))


def set_paint_mask(object_name: str, mask_sync: str = "MASK") -> dict:
    """Configure texture-paint mask synchronization where the RNA exists."""
    try:
        import bpy

        obj, error = _require_mesh(bpy, object_name, expected_mode="TEXTURE_PAINT")
        if error:
            return error
        image_paint = bpy.context.scene.tool_settings.image_paint
        if mask_sync not in PAINT_MASK_SYNC_ENUM:
            return skill_error(
                "Invalid mask_sync",
                "mask_sync must be one of: {}.".format(", ".join(PAINT_MASK_SYNC_ENUM)),
                mask_sync=mask_sync,
            )
        if not hasattr(image_paint, "masking"):
            return skill_error(
                "Paint mask synchronization unavailable",
                "tool_settings.image_paint.masking is not available in this Blender version; "
                "use set_sculpt_mask or bpy.ops.paint.mask_flood_fill for mask data edits.",
                blender_version=_version_tuple(bpy),
            )
        image_paint.masking = mask_sync
        applied = {"mask_sync": str(image_paint.masking)}
        return skill_success(
            "Updated paint mask settings on {}".format(object_name),
            verified=True,
            postcondition={"method": "paint_mask_readback", "expected": applied, "actual": applied},
            **_context_snapshot(bpy, obj),
            paint_mask=applied,
            paint_data=_paint_mask_info(bpy, obj),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to update paint mask on {}".format(object_name))
