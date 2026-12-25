"""Blender linked-library, library-override, and hierarchy-instantiation operations.

Python 3.7 syntax-compatible (Blender 2.83+) and version-aware for Blender 3.6+.
Every response keeps ``source_library`` identity and ``local_override`` identity
strictly separate, and refuses destructive clear/reset/make-local/enforce-resync
calls unless explicit confirmation flags are set to ``True``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from dcc_mcp_blender._datablock_identity import (
    _library_matches,
    build_datablock_identity,
    call_with_supported_kwargs,
    detect_api_capabilities,
    find_datablocks_by_name,
    format_blender_version,
    get_datablock,
    is_library_missing,
    is_strict_true,
    normalize_scan_types,
    resolve_scene_and_view_layer,
)
from dcc_mcp_blender._scene_assembly_ops import _append_common


def _collect_library_usage(
    bpy_mod: Any, data_types: List[str]
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Summarize direct/indirect/override/missing usages per library name."""
    by_lib: Dict[str, Dict[str, Any]] = {}
    unresolved: List[Dict[str, Any]] = []

    for dtype in data_types:
        container = getattr(bpy_mod.data, dtype, None)
        if not container:
            continue
        for datablock in container:
            identity = build_datablock_identity(bpy_mod, datablock, dtype)
            src = identity["source_library"]
            loc = identity["local_override"]
            lib_name = src.get("library_name")
            if lib_name:
                bucket = by_lib.setdefault(
                    lib_name,
                    {
                        "direct_count": 0,
                        "indirect_count": 0,
                        "override_count": 0,
                        "missing_count": 0,
                        "sample_datablocks": [],
                    },
                )
                if loc["is_override"]:
                    bucket["override_count"] += 1
                elif loc["is_library_indirect"]:
                    bucket["indirect_count"] += 1
                else:
                    bucket["direct_count"] += 1
                if loc["is_missing"] or src["library_missing"]:
                    bucket["missing_count"] += 1
                if len(bucket["sample_datablocks"]) < 20:
                    bucket["sample_datablocks"].append(
                        {
                            "data_type": dtype,
                            "local_name": loc["local_name"],
                            "editability_status": loc["editability_status"],
                        }
                    )

            if loc["is_missing"] or (src["is_linked"] and src["library_missing"]):
                unresolved.append(
                    {
                        "source_library": src,
                        "local_override": loc,
                        "reason": "missing_datablock" if loc["is_missing"] else "missing_library_file",
                    }
                )
    return by_lib, unresolved


def inspect_linked_libraries(data_types: Optional[List[str]] = None) -> dict:
    """Inspect linked libraries, indirect usage, nested parents, and missing references."""
    scan_types, type_err = normalize_scan_types(data_types)
    if type_err:
        return skill_error("Invalid data_types", type_err)

    try:
        import bpy

        usage_by_lib, unresolved = _collect_library_usage(bpy, scan_types)
        libraries: List[Dict[str, Any]] = []
        missing_count = 0
        for lib in getattr(bpy.data, "libraries", []):
            resolved, missing = is_library_missing(bpy, lib)
            if missing:
                missing_count += 1
            parent = getattr(lib, "parent", None)
            lib_name = getattr(lib, "name", "")
            raw_filepath = getattr(lib, "filepath", "") or ""
            is_relative = bool(getattr(lib, "is_relative", raw_filepath.startswith("//")))
            usage = usage_by_lib.get(
                lib_name,
                {
                    "direct_count": 0,
                    "indirect_count": 0,
                    "override_count": 0,
                    "missing_count": 0,
                    "sample_datablocks": [],
                },
            )
            libraries.append(
                {
                    "name": lib_name,
                    "filepath": raw_filepath,
                    "resolved_filepath": resolved,
                    "is_relative": is_relative,
                    "packed": getattr(lib, "packed_file", None) is not None,
                    "file_exists": not missing,
                    "is_missing": missing,
                    "parent_library": getattr(parent, "name", None) if parent is not None else None,
                    "is_indirect_library": parent is not None,
                    "usage": usage,
                }
            )

        return skill_success(
            "Inspected {} linked library(ies) ({} missing)".format(len(libraries), missing_count),
            libraries=libraries,
            count=len(libraries),
            missing_library_count=missing_count,
            unresolved_references=unresolved,
            unresolved_count=len(unresolved),
            scanned_types=scan_types,
            blender_version=format_blender_version(bpy),
            api_capabilities=detect_api_capabilities(bpy),
            prompt="Use inspect_library_overrides to inspect override editability per data-block.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect linked libraries")


def inspect_library_overrides(
    data_types: Optional[List[str]] = None,
    data_type: Optional[str] = None,
    name: Optional[str] = None,
    include_linked_non_overrides: bool = True,
) -> dict:
    """Inspect library override state and editability with separate source/local identities."""
    try:
        import bpy

        if data_type or name:
            if not (data_type and name):
                return skill_error("Incomplete target", "Pass both data_type and name when targeting one data-block.")
            dtype, datablock, err = get_datablock(bpy, data_type, name)
            if err:
                return skill_error("Data-block not found", err)
            targets = [(dtype, datablock)]
            scan_types = [dtype]
        else:
            scan_types, type_err = normalize_scan_types(data_types)
            if type_err:
                return skill_error("Invalid data_types", type_err)
            targets = []
            for dtype in scan_types:
                container = getattr(bpy.data, dtype, None)
                if not container:
                    continue
                for datablock in container:
                    is_override = getattr(datablock, "override_library", None) is not None
                    is_linked = getattr(datablock, "library", None) is not None
                    is_missing_id = bool(getattr(datablock, "is_missing", False))
                    if is_override or (include_linked_non_overrides and (is_linked or is_missing_id)):
                        targets.append((dtype, datablock))

        items: List[Dict[str, Any]] = []
        unresolved: List[Dict[str, Any]] = []
        for dtype, datablock in targets:
            identity = build_datablock_identity(bpy, datablock, dtype)
            override = getattr(datablock, "override_library", None)
            properties: List[Dict[str, Any]] = []
            if override is not None:
                for prop in getattr(override, "properties", None) or []:
                    ops = [
                        {
                            "operation": getattr(op, "operation", None),
                            "flag": getattr(op, "flag", None),
                            "subitem_local_name": getattr(op, "subitem_local_name", None),
                            "subitem_reference_name": getattr(op, "subitem_reference_name", None),
                        }
                        for op in (getattr(prop, "operations", None) or [])
                    ]
                    properties.append(
                        {
                            "rna_path": getattr(prop, "rna_path", None),
                            "operations": ops,
                        }
                    )
            entry = {
                "source_library": identity["source_library"],
                "local_override": identity["local_override"],
                "override_properties": properties,
                "override_property_count": len(properties),
            }
            items.append(entry)
            if identity["local_override"]["editability_status"] == "missing_library":
                unresolved.append(
                    {
                        "source_library": identity["source_library"],
                        "local_override": identity["local_override"],
                    }
                )

        items.sort(key=lambda item: (item["local_override"]["data_type"], item["local_override"]["local_name"]))
        return skill_success(
            "Inspected {} linked/override data-block(s)".format(len(items)),
            items=items,
            count=len(items),
            unresolved_references=unresolved,
            unresolved_count=len(unresolved),
            scanned_types=scan_types,
            blender_version=format_blender_version(bpy),
            api_capabilities=detect_api_capabilities(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect library overrides")


def create_library_override(
    data_type: str,
    name: str,
    create_hierarchy: bool = True,
    fully_editable: bool = False,
    remap_local_usages: bool = True,
    scene_name: Optional[str] = None,
    library_name: Optional[str] = None,
) -> dict:
    """Create a local library override for a linked data-block."""
    try:
        import bpy

        dtype, datablock, err = get_datablock(
            bpy,
            data_type,
            name,
            library_name=library_name,
            linked_only=not bool(library_name),
        )
        if err:
            return skill_error("Data-block not found", err)

        source_identity = build_datablock_identity(bpy, datablock, dtype)
        if getattr(datablock, "library", None) is None:
            return skill_error(
                "Data-block is not linked",
                "Cannot create a library override on local data-block '{}' ({}).".format(name, dtype),
                source_library=source_identity["source_library"],
                local_override=source_identity["local_override"],
            )
        if source_identity["source_library"]["library_missing"]:
            return skill_error(
                "Source library is missing",
                "Cannot override '{}' because library '{}' is missing on disk.".format(
                    name, source_identity["source_library"]["library_name"]
                ),
                source_library=source_identity["source_library"],
                local_override=source_identity["local_override"],
            )

        scene, view_layer, scene_err = resolve_scene_and_view_layer(bpy, scene_name=scene_name)
        if create_hierarchy and scene_err:
            return skill_error("Scene resolution failed", scene_err)

        capabilities = detect_api_capabilities(bpy)
        used_api = ""
        if create_hierarchy and callable(getattr(datablock, "override_hierarchy_create", None)):
            used_api = "override_hierarchy_create"
            new_id = call_with_supported_kwargs(
                datablock.override_hierarchy_create,
                (scene, view_layer),
                {"do_fully_editable": bool(fully_editable)},
                owner=datablock,
                method_name="override_hierarchy_create",
            )
        elif callable(getattr(datablock, "override_create", None)):
            used_api = "override_create"
            new_id = call_with_supported_kwargs(
                datablock.override_create,
                (),
                {"remap_local_usages": bool(remap_local_usages)},
                owner=datablock,
                method_name="override_create",
            )
        else:
            return skill_error(
                "Library override API unavailable",
                "Data-block '{}' does not expose override_create on Blender {}.".format(
                    name, capabilities["blender_version"]
                ),
                source_library=source_identity["source_library"],
                local_override=source_identity["local_override"],
            )

        if new_id is None:
            return skill_error(
                "Library override creation returned None",
                "Blender could not create an override for {} '{}'.".format(dtype, name),
                source_library=source_identity["source_library"],
                local_override=source_identity["local_override"],
                used_api=used_api,
            )

        new_identity = build_datablock_identity(bpy, new_id, dtype)
        return skill_success(
            "Created library override '{}' from linked '{}'".format(new_identity["local_override"]["local_name"], name),
            source_library=new_identity["source_library"],
            local_override=new_identity["local_override"],
            used_api=used_api,
            blender_version=capabilities["blender_version"],
            api_capabilities=capabilities,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to create library override for {} '{}'".format(data_type, name))


def resync_library_override(
    data_type: str,
    name: str,
    enforce: bool = False,
    confirm_enforce: bool = False,
    scene_name: Optional[str] = None,
) -> dict:
    """Resync a library override with its upstream source library."""
    if enforce and not is_strict_true(confirm_enforce):
        return skill_error(
            "Confirmation required",
            "enforce=true discards local override conflicts during resync; pass confirm_enforce=true explicitly.",
        )

    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name)
        if err:
            return skill_error("Data-block not found", err)

        identity = build_datablock_identity(bpy, datablock, dtype)
        override = getattr(datablock, "override_library", None)
        if override is None:
            return skill_error(
                "Not a library override",
                "Data-block '{}' ({}) has no override_library.".format(name, dtype),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )
        if identity["source_library"]["library_missing"]:
            return skill_error(
                "Source library is missing",
                "Cannot resync '{}' because source library '{}' is missing.".format(
                    name, identity["source_library"]["library_name"]
                ),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        resync_fn = getattr(override, "resync", None)
        if not callable(resync_fn):
            return skill_error(
                "Override resync API unavailable",
                "override_library.resync is unavailable on Blender {}.".format(format_blender_version(bpy)),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        scene, view_layer, scene_err = resolve_scene_and_view_layer(bpy, scene_name=scene_name)
        if scene_err:
            return skill_error("Scene resolution failed", scene_err)

        resynced = call_with_supported_kwargs(
            resync_fn,
            (scene,),
            {
                "view_layer": view_layer,
                "enforce": bool(enforce),
                "do_hierarchy_enforce": bool(enforce),
            },
            owner=override,
            method_name="resync",
        )
        # Blender may free the original StructRNA wrapper and replace it in bpy.data during resync.
        refreshed = getattr(bpy.data, dtype).get(name)
        updated_identity = build_datablock_identity(bpy, refreshed, dtype) if refreshed is not None else identity
        return skill_success(
            "Resynced library override '{}'".format(name),
            resynced=bool(resynced) if resynced is not None else True,
            enforce=bool(enforce),
            source_library=updated_identity["source_library"],
            local_override=updated_identity["local_override"],
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to resync library override {} '{}'".format(data_type, name))


def reset_library_override(
    data_type: str,
    name: str,
    confirm_reset: bool = False,
    reset_hierarchy: bool = False,
) -> dict:
    """Destructively reset overridden properties back to source values (fail-closed)."""
    if not is_strict_true(confirm_reset):
        return skill_error(
            "Confirmation required",
            "reset_library_override discards local edits; pass confirm_reset=true explicitly.",
        )

    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name)
        if err:
            return skill_error("Data-block not found", err)

        identity = build_datablock_identity(bpy, datablock, dtype)
        override = getattr(datablock, "override_library", None)
        if override is None:
            return skill_error(
                "Not a library override",
                "Data-block '{}' ({}) has no override_library.".format(name, dtype),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        reset_fn = getattr(override, "reset", None)
        if not callable(reset_fn):
            return skill_error(
                "Override reset API unavailable",
                "override_library.reset is unavailable on Blender {}.".format(format_blender_version(bpy)),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        call_with_supported_kwargs(
            reset_fn,
            (),
            {"do_hierarchy": bool(reset_hierarchy)},
            owner=override,
            method_name="reset",
        )
        updated_identity = build_datablock_identity(bpy, datablock, dtype)
        return skill_success(
            "Reset library override '{}'".format(name),
            reset_hierarchy=bool(reset_hierarchy),
            source_library=updated_identity["source_library"],
            local_override=updated_identity["local_override"],
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to reset library override {} '{}'".format(data_type, name))


def clear_library_override(
    data_type: str,
    name: str,
    confirm_clear: bool = False,
    clear_hierarchy: bool = False,
) -> dict:
    """Destructively clear a library override back to its linked reference (fail-closed)."""
    if not is_strict_true(confirm_clear):
        return skill_error(
            "Confirmation required",
            "clear_library_override removes local override edits; pass confirm_clear=true explicitly.",
        )

    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name)
        if err:
            return skill_error("Data-block not found", err)

        before_identity = build_datablock_identity(bpy, datablock, dtype)
        override = getattr(datablock, "override_library", None)
        if override is None:
            return skill_error(
                "Not a library override",
                "Data-block '{}' ({}) has no override_library.".format(name, dtype),
                source_library=before_identity["source_library"],
                local_override=before_identity["local_override"],
            )

        destroy_fn = getattr(override, "destroy", None)
        if not callable(destroy_fn):
            return skill_error(
                "Override clear API unavailable",
                "override_library.destroy is unavailable on Blender {}.".format(format_blender_version(bpy)),
                source_library=before_identity["source_library"],
                local_override=before_identity["local_override"],
            )

        call_with_supported_kwargs(
            destroy_fn,
            (),
            {"do_hierarchy": bool(clear_hierarchy)},
            owner=override,
            method_name="destroy",
        )
        still_present = getattr(bpy.data, dtype).get(name)
        after_identity = (
            build_datablock_identity(bpy, still_present, dtype)
            if still_present is not None
            else {
                "source_library": before_identity["source_library"],
                "local_override": {
                    "local_name": name,
                    "data_type": dtype,
                    "is_local_data": False,
                    "is_override": False,
                    "is_system_override": False,
                    "is_editable": False,
                    "is_library_indirect": False,
                    "is_missing": False,
                    "resync_needed": None,
                    "hierarchy_root": None,
                    "editability_status": "cleared",
                },
            }
        )
        return skill_success(
            "Cleared library override '{}'".format(name),
            clear_hierarchy=bool(clear_hierarchy),
            source_library=after_identity["source_library"],
            local_override=after_identity["local_override"],
            previous_local_override=before_identity["local_override"],
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to clear library override {} '{}'".format(data_type, name))


def make_datablock_local(
    data_type: str,
    name: str,
    confirm_make_local: bool = False,
    clear_proxy: bool = False,
    clear_liboverride: bool = True,
    clear_asset_data: bool = False,
    library_name: Optional[str] = None,
) -> dict:
    """Destructively convert a linked or overridden data-block to local data (fail-closed)."""
    if not is_strict_true(confirm_make_local):
        return skill_error(
            "Confirmation required",
            "make_datablock_local breaks the upstream library link; pass confirm_make_local=true explicitly.",
        )

    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name, library_name=library_name)
        if err:
            return skill_error("Data-block not found", err)

        before_identity = build_datablock_identity(bpy, datablock, dtype)
        if before_identity["local_override"]["is_local_data"] and not before_identity["local_override"]["is_override"]:
            return skill_error(
                "Data-block is already local",
                "Data-block '{}' ({}) is already local and not a library override.".format(name, dtype),
                source_library=before_identity["source_library"],
                local_override=before_identity["local_override"],
            )

        make_local_fn = getattr(datablock, "make_local", None)
        if not callable(make_local_fn):
            return skill_error(
                "make_local API unavailable",
                "Data-block '{}' does not support make_local() on Blender {}.".format(
                    name, format_blender_version(bpy)
                ),
                source_library=before_identity["source_library"],
                local_override=before_identity["local_override"],
            )

        local_id = call_with_supported_kwargs(
            make_local_fn,
            (),
            {
                "clear_proxy": bool(clear_proxy),
                "clear_liboverride": bool(clear_liboverride),
                "clear_asset_data": bool(clear_asset_data),
            },
            owner=datablock,
            method_name="make_local",
        )
        result_id = local_id if local_id is not None else datablock
        after_identity = build_datablock_identity(bpy, result_id, dtype)
        after_local = after_identity["local_override"]
        if not after_local["is_local_data"] or (clear_liboverride and after_local["is_override"]):
            return skill_error(
                "Failed to make data-block local",
                "Blender kept {} '{}' linked or overridden after make_local() "
                "(is_local_data={}, is_override={}, is_library_indirect={}).".format(
                    dtype,
                    after_local["local_name"],
                    after_local["is_local_data"],
                    after_local["is_override"],
                    after_local["is_library_indirect"],
                ),
                source_library=before_identity["source_library"],
                local_override=after_local,
                blender_version=format_blender_version(bpy),
            )
        return skill_success(
            "Made {} '{}' local".format(dtype, after_local["local_name"]),
            source_library=before_identity["source_library"],
            local_override=after_local,
            blender_version=format_blender_version(bpy),
            api_capabilities=detect_api_capabilities(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to make {} '{}' local".format(data_type, name))


def _resolve_writable_target_collection(
    bpy_mod: Any,
    scene: Any,
    target_collection: Optional[str] = None,
) -> Tuple[Any, Optional[str], Optional[str]]:
    """Resolve and validate that *target_collection* (or scene root) is writable."""
    parent_col = scene.collection
    if target_collection:
        found = bpy_mod.data.collections.get(target_collection)
        if found is None:
            return None, "Target collection not found", "No collection named '{}'.".format(target_collection)
        parent_col = found

    col_name = getattr(parent_col, "name", target_collection or "")
    if getattr(parent_col, "library", None) is not None:
        return (
            None,
            "Target collection is not writable",
            "Target collection '{}' is linked from an external library and cannot be modified.".format(col_name),
        )
    if getattr(parent_col, "override_library", None) is not None:
        return (
            None,
            "Target collection is not writable",
            "Target collection '{}' is a library override and cannot accept linked objects or child "
            "collections directly.".format(col_name),
        )
    return parent_col, None, None


def instantiate_linked_collection(
    collection_name: str,
    target_collection: Optional[str] = None,
    instance_name: Optional[str] = None,
    location: Optional[List[float]] = None,
    scene_name: Optional[str] = None,
    create_override: bool = False,
    library_name: Optional[str] = None,
) -> dict:
    """Instantiate a collection as a collection-instance Empty with ownership readback."""
    if not collection_name or not isinstance(collection_name, str):
        return skill_error("Invalid collection_name", "collection_name must be a non-empty string.")
    if location is not None and (not isinstance(location, (list, tuple)) or len(location) != 3):
        return skill_error("Invalid location", "location must be a 3-element [x, y, z] list.")

    try:
        import bpy

        _, collection, col_err = get_datablock(
            bpy,
            "collections",
            collection_name,
            library_name=library_name,
            linked_only=bool(create_override and not library_name),
        )
        if col_err:
            return skill_error("Collection not found", col_err)

        scene, view_layer, scene_err = resolve_scene_and_view_layer(bpy, scene_name=scene_name)
        if scene_err:
            return skill_error("Scene resolution failed", scene_err)

        parent_col, col_title, target_err = _resolve_writable_target_collection(
            bpy, scene, target_collection=target_collection
        )
        if target_err:
            return skill_error(col_title or "Target collection error", target_err)

        obj_name = instance_name or collection_name
        inst_obj = bpy.data.objects.new(obj_name, None)
        inst_obj.instance_type = "COLLECTION"
        inst_obj.instance_collection = collection
        if location is not None:
            inst_obj.location = (float(location[0]), float(location[1]), float(location[2]))
        parent_col.objects.link(inst_obj)

        override_identity: Optional[Dict[str, Any]] = None
        if create_override and getattr(collection, "library", None) is not None:
            if callable(getattr(collection, "override_hierarchy_create", None)):
                ov = call_with_supported_kwargs(
                    collection.override_hierarchy_create,
                    (scene, view_layer),
                    {"do_fully_editable": False},
                    owner=collection,
                    method_name="override_hierarchy_create",
                )
            elif callable(getattr(collection, "override_create", None)):
                ov = call_with_supported_kwargs(
                    collection.override_create,
                    (),
                    {"remap_local_usages": True},
                    owner=collection,
                    method_name="override_create",
                )
            else:
                ov = None
            if ov is not None:
                inst_obj.instance_collection = ov
                override_identity = build_datablock_identity(bpy, ov, "collections")

        col_identity = build_datablock_identity(bpy, inst_obj.instance_collection, "collections")
        obj_identity = build_datablock_identity(bpy, inst_obj, "objects")
        return skill_success(
            "Instantiated collection '{}' as '{}'".format(collection_name, inst_obj.name),
            instance_object=obj_identity["local_override"],
            target_collection=parent_col.name,
            source_library=(
                override_identity["source_library"] if override_identity else col_identity["source_library"]
            ),
            local_override=(
                override_identity["local_override"] if override_identity else col_identity["local_override"]
            ),
            override_created=override_identity is not None,
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to instantiate collection '{}'".format(collection_name))


def _resolve_loaded_datablock(
    bpy_mod: Any,
    container: Any,
    item_name: str,
    *,
    mode_key: str,
    source_filepath: str,
    before_ids: set,
) -> Any:
    """Locate the exact ID loaded by ``_append_common`` without shadowing by same-name local blocks."""
    if container is None:
        return None
    matches = find_datablocks_by_name(container, item_name)
    if mode_key == "link":
        for candidate in matches:
            if _library_matches(bpy_mod, getattr(candidate, "library", None), source_filepath):
                return candidate
        return None

    for candidate in matches:
        if getattr(candidate, "library", None) is None and id(candidate) not in before_ids:
            return candidate
    for candidate in matches:
        if getattr(candidate, "library", None) is None:
            return candidate
    return None


def import_library_hierarchy(
    filepath: str,
    mode: str = "link",
    data_type: str = "collections",
    names: Optional[List[str]] = None,
    link_to_scene: bool = False,
    target_collection: Optional[str] = None,
    create_override: bool = False,
    scene_name: Optional[str] = None,
) -> dict:
    """Append or link data-blocks via scene assembly and return ownership readback."""
    mode_key = (mode or "").strip().lower()
    if mode_key not in ("append", "link"):
        return skill_error("Invalid mode", "mode must be 'append' or 'link'.")

    if create_override and mode_key != "link":
        return skill_error("Invalid option", "create_override=true is only valid when mode='link'.")

    try:
        import bpy

        scene = None
        view_layer = None
        parent_col = None
        # Validate target scene and collection BEFORE importing so failures leave no dirty data.
        if link_to_scene or create_override:
            scene, view_layer, scene_err = resolve_scene_and_view_layer(bpy, scene_name=scene_name)
            if scene_err:
                return skill_error("Scene resolution failed", scene_err)
            if link_to_scene or target_collection:
                parent_col, col_title, target_err = _resolve_writable_target_collection(
                    bpy, scene, target_collection=target_collection
                )
                if target_err:
                    return skill_error(col_title or "Target collection error", target_err)

        dtype_hint = data_type.lower()
        pre_container = getattr(bpy.data, dtype_hint, None)
        before_ids = {id(item) for item in pre_container} if pre_container is not None else set()

        base = _append_common(filepath=filepath, data_type=data_type, names=names, link=(mode_key == "link"))
        if not base.get("success"):
            return base

        context = base.get("context") or {}
        loaded_names = list(context.get("names") or [])
        dtype = context.get("data_type") or dtype_hint
        source_filepath = str(context.get("filepath") or filepath)
        container = getattr(bpy.data, dtype, None)

        items: List[Dict[str, Any]] = []
        for item_name in loaded_names:
            datablock = _resolve_loaded_datablock(
                bpy,
                container,
                item_name,
                mode_key=mode_key,
                source_filepath=source_filepath,
                before_ids=before_ids,
            )
            if datablock is None:
                continue
            final_id = datablock
            if create_override and getattr(datablock, "library", None) is not None:
                if callable(getattr(datablock, "override_hierarchy_create", None)):
                    ov = call_with_supported_kwargs(
                        datablock.override_hierarchy_create,
                        (scene, view_layer),
                        {"do_fully_editable": False},
                        owner=datablock,
                        method_name="override_hierarchy_create",
                    )
                elif callable(getattr(datablock, "override_create", None)):
                    ov = call_with_supported_kwargs(
                        datablock.override_create,
                        (),
                        {"remap_local_usages": True},
                        owner=datablock,
                        method_name="override_create",
                    )
                else:
                    ov = None
                if ov is not None:
                    final_id = ov

            linked_to_scene = False
            if link_to_scene and parent_col is not None:
                if dtype == "objects" and hasattr(parent_col, "objects"):
                    if final_id not in list(parent_col.objects):
                        parent_col.objects.link(final_id)
                    linked_to_scene = True
                elif dtype == "collections" and hasattr(parent_col, "children"):
                    if final_id not in list(parent_col.children):
                        parent_col.children.link(final_id)
                    linked_to_scene = True

            identity = build_datablock_identity(bpy, final_id, dtype)
            items.append(
                {
                    "source_library": identity["source_library"],
                    "local_override": identity["local_override"],
                    "linked_to_scene": linked_to_scene,
                }
            )

        return skill_success(
            "{} {} {} with ownership readback".format(
                "Linked" if mode_key == "link" else "Appended", len(items), dtype
            ),
            mode=mode_key,
            filepath=source_filepath,
            data_type=dtype,
            items=items,
            count=len(items),
            override_requested=bool(create_override),
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect imported library hierarchy")
