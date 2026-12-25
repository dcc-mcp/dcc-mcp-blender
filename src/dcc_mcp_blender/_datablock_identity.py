"""Shared identity, version, and data-block helpers for asset/override skills.

Kept Python 3.7 syntax-compatible (Blender 2.83+) and free of top-level ``bpy``
imports so offline tests can exercise all helpers with Blender doubles.
"""

from __future__ import annotations

import inspect
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

SUPPORTED_DATABLOCK_COLLECTIONS = (
    "objects",
    "collections",
    "materials",
    "meshes",
    "lights",
    "cameras",
    "worlds",
    "node_groups",
    "actions",
    "armatures",
)

DEFAULT_SCAN_TYPES = (
    "collections",
    "objects",
    "materials",
    "meshes",
    "node_groups",
    "actions",
    "armatures",
    "worlds",
    "lights",
    "cameras",
)


def parse_blender_version(bpy_mod: Any) -> Tuple[int, int, int]:
    """Return ``(major, minor, patch)`` from ``bpy.app.version``, defaulting to ``(0, 0, 0)``."""
    app = getattr(bpy_mod, "app", None)
    raw = getattr(app, "version", None)
    if not raw or not isinstance(raw, (tuple, list)):
        return (0, 0, 0)
    padded = [int(v) for v in list(raw)[:3]]
    while len(padded) < 3:
        padded.append(0)
    return (padded[0], padded[1], padded[2])


def format_blender_version(bpy_mod: Any) -> str:
    """Return ``'major.minor.patch'`` for diagnostics."""
    major, minor, patch = parse_blender_version(bpy_mod)
    return "{}.{}.{}".format(major, minor, patch)


def detect_api_capabilities(bpy_mod: Any) -> Dict[str, Any]:
    """Report version-sensitive Asset Browser and library override API availability."""
    version = parse_blender_version(bpy_mod)
    prefs = getattr(getattr(bpy_mod, "context", None), "preferences", None)
    filepaths = getattr(prefs, "filepaths", None)
    has_asset_libraries = hasattr(filepaths, "asset_libraries")

    asset_lib_props: List[str] = []
    lib_items = getattr(filepaths, "asset_libraries", None)
    if lib_items:
        try:
            first_lib = next(iter(lib_items))
            for attr in ("name", "path", "import_method", "use_relative_path"):
                if hasattr(first_lib, attr):
                    asset_lib_props.append(attr)
        except Exception:
            pass

    ops = getattr(bpy_mod, "ops", None)
    ed_ops = getattr(ops, "ed", None)
    has_custom_preview_op = ed_ops is not None and "lib_id_load_custom_preview" in dir(ed_ops)
    return {
        "blender_version": "{}.{}.{}".format(version[0], version[1], version[2]),
        "min_supported_met": version >= (3, 6, 0) if version != (0, 0, 0) else False,
        "asset_libraries_available": bool(has_asset_libraries),
        "asset_library_import_method": (
            "import_method" in asset_lib_props if asset_lib_props else version >= (3, 5, 0)
        ),
        "asset_library_use_relative_path": (
            "use_relative_path" in asset_lib_props if asset_lib_props else version >= (4, 0, 0)
        ),
        "asset_catalogs_available": version >= (3, 1, 0) if version != (0, 0, 0) else True,
        "asset_copyright_license_available": version >= (3, 6, 0) if version != (0, 0, 0) else True,
        "custom_preview_operator_available": has_custom_preview_op,
        "override_hierarchy_supported": version >= (3, 2, 0) if version != (0, 0, 0) else True,
        "system_override_flag_supported": version >= (3, 2, 0) if version != (0, 0, 0) else True,
        "override_resync_enforce_supported": version >= (3, 5, 0) if version != (0, 0, 0) else True,
        "make_local_clear_liboverride_supported": version >= (3, 2, 0) if version != (0, 0, 0) else True,
    }


def resolve_blend_path(bpy_mod: Any, raw_path: Optional[str]) -> Optional[str]:
    """Resolve a Blender-style path (including ``//`` relative paths) when possible."""
    if not raw_path:
        return None
    path_mod = getattr(bpy_mod, "path", None)
    abspath_fn = getattr(path_mod, "abspath", None)
    if callable(abspath_fn):
        try:
            resolved = str(abspath_fn(raw_path))
            if resolved:
                return os.path.normpath(resolved)
        except Exception:
            pass
    if raw_path.startswith("//"):
        blend_file = getattr(getattr(bpy_mod, "data", None), "filepath", "") or ""
        if blend_file:
            base_dir = Path(blend_file).parent
            return os.path.normpath(str(base_dir / raw_path[2:]))
        return None
    return os.path.normpath(str(Path(raw_path).expanduser()))


def library_file_exists(resolved_path: Optional[str]) -> bool:
    """Return True only when *resolved_path* exists as a file on disk."""
    if not resolved_path:
        return False
    try:
        return Path(resolved_path).is_file()
    except OSError:
        return False


def is_library_missing(bpy_mod: Any, lib: Any) -> Tuple[Optional[str], bool]:
    """Return ``(resolved_filepath, is_missing)`` for a ``bpy.types.Library`` object."""
    raw_filepath = getattr(lib, "filepath", None) or ""
    resolved = resolve_blend_path(bpy_mod, raw_filepath)
    explicit_missing = bool(getattr(lib, "is_missing", False))
    packed = getattr(lib, "packed_file", None) is not None
    if explicit_missing:
        return resolved, True
    if packed:
        return resolved, False
    if not raw_filepath:
        return resolved, True
    return resolved, not library_file_exists(resolved)


def _library_matches(bpy_mod: Any, lib: Any, library_name: str) -> bool:
    """Return True when *lib* matches a library name, raw filepath, or resolved path."""
    if lib is None or not library_name:
        return False
    target = str(library_name).strip()
    lib_name = getattr(lib, "name", "") or ""
    raw_path = getattr(lib, "filepath", "") or ""
    if target == lib_name or target == raw_path:
        return True
    resolved_lib = resolve_blend_path(bpy_mod, raw_path)
    resolved_target = resolve_blend_path(bpy_mod, target)
    if resolved_lib and resolved_target:
        return os.path.normcase(resolved_lib) == os.path.normcase(resolved_target)
    return False


def find_datablocks_by_name(
    container: Any,
    name: str,
) -> List[Any]:
    """Return every data-block in *container* whose ``.name`` equals *name*."""
    matches: List[Any] = []
    for item in container:
        if getattr(item, "name", None) == name:
            matches.append(item)
    return matches


def get_datablock(
    bpy_mod: Any,
    data_type: str,
    name: str,
    *,
    library_name: Optional[str] = None,
    linked_only: bool = False,
    local_only: bool = False,
) -> Tuple[Optional[str], Any, Optional[str]]:
    """Look up a data-block in ``bpy.data.<data_type>`` with library disambiguation.

    In Blender, a linked data-block and a local/override data-block can share
    the same ``.name``; ``container.get(name)`` silently prefers the local one.
    Pass ``library_name``, ``linked_only=True``, or ``local_only=True`` to
    resolve the intended identity unambiguously.

    Returns ``(normalized_type, datablock, error_message)``.
    """
    dtype = (data_type or "").strip().lower()
    if dtype not in SUPPORTED_DATABLOCK_COLLECTIONS:
        return (
            None,
            None,
            "Unsupported data_type '{}'. Supported types: {}.".format(
                data_type, ", ".join(SUPPORTED_DATABLOCK_COLLECTIONS)
            ),
        )
    if not name or not isinstance(name, str):
        return dtype, None, "name must be a non-empty string."
    container = getattr(getattr(bpy_mod, "data", None), dtype, None)
    if container is None:
        return dtype, None, "bpy.data.{} is not available on this Blender host.".format(dtype)

    if library_name:
        matches = [
            item
            for item in find_datablocks_by_name(container, name)
            if _library_matches(bpy_mod, getattr(item, "library", None), library_name)
        ]
        if not matches:
            return dtype, None, "No linked {} named '{}' from library '{}'.".format(dtype, name, library_name)
        if len(matches) > 1:
            return dtype, None, "Multiple {} named '{}' matched library '{}'.".format(dtype, name, library_name)
        return dtype, matches[0], None

    if linked_only:
        linked_matches = [
            item for item in find_datablocks_by_name(container, name) if getattr(item, "library", None) is not None
        ]
        if len(linked_matches) == 1:
            return dtype, linked_matches[0], None
        if len(linked_matches) > 1:
            lib_names = sorted({getattr(item.library, "name", "") for item in linked_matches})
            return (
                dtype,
                None,
                "Multiple linked {} named '{}' exist (libraries: {}); pass library_name.".format(
                    dtype, name, ", ".join(lib_names)
                ),
            )
        # Fall back to single local entry only when explicitly inspected? No:
        # return None with clear message so callers distinguish missing linked ID.
        local_matches = find_datablocks_by_name(container, name)
        if local_matches:
            return dtype, local_matches[0], None
        return dtype, None, "No {} data-block named '{}'.".format(dtype, name)

    if local_only:
        local_matches = [
            item for item in find_datablocks_by_name(container, name) if getattr(item, "library", None) is None
        ]
        if local_matches:
            return dtype, local_matches[0], None
        return dtype, None, "No local {} data-block named '{}'.".format(dtype, name)

    item = container.get(name)
    if item is None:
        return dtype, None, "No {} data-block named '{}'.".format(dtype, name)
    return dtype, item, None


def normalize_scan_types(data_types: Optional[List[str]]) -> Tuple[Optional[List[str]], Optional[str]]:
    """Validate and deduplicate requested data-block collection names."""
    if not data_types:
        return list(DEFAULT_SCAN_TYPES), None
    cleaned: List[str] = []
    invalid: List[str] = []
    for raw in data_types:
        key = str(raw).strip().lower()
        if key not in SUPPORTED_DATABLOCK_COLLECTIONS:
            invalid.append(str(raw))
        elif key not in cleaned:
            cleaned.append(key)
    if invalid:
        return (
            None,
            "Unsupported data_types: {}. Supported types: {}.".format(
                ", ".join(invalid), ", ".join(SUPPORTED_DATABLOCK_COLLECTIONS)
            ),
        )
    return cleaned, None


def build_source_library_identity(bpy_mod: Any, datablock: Any) -> Dict[str, Any]:
    """Return the upstream source-library identity separately from local overrides."""
    lib = getattr(datablock, "library", None)
    override = getattr(datablock, "override_library", None)
    ref = getattr(override, "reference", None) if override is not None else None
    ref_lib = getattr(ref, "library", None) if ref is not None else None

    effective_lib = lib if lib is not None else ref_lib
    resolved_lib: Optional[str] = None
    lib_missing = False
    if effective_lib is not None:
        resolved_lib, lib_missing = is_library_missing(bpy_mod, effective_lib)

    ref_resolved: Optional[str] = None
    if ref_lib is not None:
        ref_resolved, ref_missing = is_library_missing(bpy_mod, ref_lib)
        if lib is None:
            lib_missing = ref_missing

    is_linked = lib is not None or ref_lib is not None
    raw_lib_path = getattr(effective_lib, "filepath", None) if effective_lib is not None else None
    is_relative = bool(getattr(effective_lib, "is_relative", False)) if effective_lib is not None else None
    if effective_lib is not None and not hasattr(effective_lib, "is_relative") and raw_lib_path:
        is_relative = str(raw_lib_path).startswith("//")

    return {
        "is_linked": is_linked,
        "library_name": getattr(effective_lib, "name", None) if effective_lib is not None else None,
        "library_filepath": raw_lib_path,
        "resolved_filepath": resolved_lib,
        "is_relative": is_relative,
        "library_missing": bool(lib_missing),
        "reference_name": getattr(ref, "name", None) if ref is not None else None,
        "reference_library_name": getattr(ref_lib, "name", None) if ref_lib is not None else None,
        "reference_library_filepath": getattr(ref_lib, "filepath", None) if ref_lib is not None else None,
        "reference_resolved_filepath": ref_resolved,
    }


def build_local_override_identity(bpy_mod: Any, datablock: Any, data_type: str) -> Dict[str, Any]:
    """Return the current-file local/override identity separately from source library info."""
    lib = getattr(datablock, "library", None)
    override = getattr(datablock, "override_library", None)
    is_override = override is not None
    is_system_override = bool(getattr(override, "is_system_override", False)) if is_override else False
    is_indirect = bool(getattr(datablock, "is_library_indirect", False))
    is_missing_id = bool(getattr(datablock, "is_missing", False))

    lib_missing = False
    if lib is not None:
        _, lib_missing = is_library_missing(bpy_mod, lib)
    elif is_override:
        ref = getattr(override, "reference", None)
        ref_lib = getattr(ref, "library", None) if ref is not None else None
        if ref_lib is not None:
            _, lib_missing = is_library_missing(bpy_mod, ref_lib)

    raw_editable = getattr(datablock, "is_editable", None)
    if raw_editable is None:
        is_editable = lib is None and not is_system_override
    else:
        is_editable = bool(raw_editable)

    resync_needed: Optional[bool] = None
    if is_override:
        if hasattr(override, "is_resync_needed"):
            resync_needed = bool(getattr(override, "is_resync_needed"))
        elif hasattr(override, "need_resync_hierarchies"):
            resync_needed = bool(getattr(override, "need_resync_hierarchies"))

    hierarchy_root = getattr(override, "hierarchy_root", None) if is_override else None
    hierarchy_root_name = getattr(hierarchy_root, "name", None) if hierarchy_root is not None else None

    if is_missing_id or lib_missing:
        editability_status = "missing_library"
    elif is_override:
        editability_status = "override_system" if is_system_override else "override_editable"
    elif lib is not None:
        editability_status = "linked_read_only"
    else:
        editability_status = "local"

    return {
        "local_name": getattr(datablock, "name", ""),
        "data_type": data_type,
        "is_local_data": lib is None,
        "is_override": is_override,
        "is_system_override": is_system_override,
        "is_editable": is_editable,
        "is_library_indirect": is_indirect,
        "is_missing": is_missing_id,
        "resync_needed": resync_needed,
        "hierarchy_root": hierarchy_root_name,
        "editability_status": editability_status,
    }


def build_datablock_identity(bpy_mod: Any, datablock: Any, data_type: str) -> Dict[str, Any]:
    """Return both separated identity blocks for a Blender data-block."""
    return {
        "source_library": build_source_library_identity(bpy_mod, datablock),
        "local_override": build_local_override_identity(bpy_mod, datablock, data_type),
    }


def _rna_parameter_names(
    fn: Callable[..., Any],
    owner: Any = None,
    method_name: Optional[str] = None,
) -> Optional[List[str]]:
    """Return parameter identifiers from Blender RNA metadata when available."""
    resolved_owner = owner if owner is not None else getattr(fn, "__self__", None)
    resolved_name = method_name or getattr(fn, "__name__", None)
    if resolved_owner is None or not resolved_name:
        return None
    bl_rna = getattr(resolved_owner, "bl_rna", None)
    functions = getattr(bl_rna, "functions", None)
    if functions is None or not hasattr(functions, "get"):
        return None
    rna_fn = functions.get(resolved_name)
    if rna_fn is None:
        return None
    params = getattr(rna_fn, "parameters", None)
    if params is None:
        return None
    return [getattr(param, "identifier", "") for param in params if getattr(param, "identifier", "")]


def call_with_supported_kwargs(
    fn: Callable[..., Any],
    args: Tuple[Any, ...],
    candidate_kwargs: Dict[str, Any],
    owner: Any = None,
    method_name: Optional[str] = None,
) -> Any:
    """Invoke a version-sensitive Blender callable with only parameters it accepts."""
    if not candidate_kwargs:
        return fn(*args)

    rna_params = _rna_parameter_names(fn, owner=owner, method_name=method_name)
    if rna_params is not None:
        filtered = {key: value for key, value in candidate_kwargs.items() if key in rna_params}
        return fn(*args, **filtered)

    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return fn(*args)

    params = sig.parameters
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if accepts_var_kw:
        return fn(*args, **candidate_kwargs)
    filtered = {key: value for key, value in candidate_kwargs.items() if key in params}
    return fn(*args, **filtered)


def resolve_scene_and_view_layer(
    bpy_mod: Any,
    scene_name: Optional[str] = None,
) -> Tuple[Any, Any, Optional[str]]:
    """Return ``(scene, view_layer, error_message)`` without silently guessing missing scenes."""
    if scene_name:
        scene = bpy_mod.data.scenes.get(scene_name)
        if scene is None:
            return None, None, "No scene named '{}'.".format(scene_name)
        view_layers = getattr(scene, "view_layers", None)
        view_layer = view_layers[0] if view_layers else getattr(bpy_mod.context, "view_layer", None)
        return scene, view_layer, None
    scene = getattr(bpy_mod.context, "scene", None)
    view_layer = getattr(bpy_mod.context, "view_layer", None)
    if scene is None:
        return None, None, "No active scene available."
    return scene, view_layer, None


def is_strict_true(value: Any) -> bool:
    """Return True only for the literal boolean ``True`` (fail-closed guard)."""
    return value is True
