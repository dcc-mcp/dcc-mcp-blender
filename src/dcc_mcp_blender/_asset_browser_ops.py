"""Blender Asset Browser operations: libraries, catalogs, marking, metadata, and previews.

Python 3.7 syntax-compatible (Blender 2.83+) and version-aware for Blender 3.6+.
Every response touching a data-block keeps ``source_library`` identity and
``local_override`` identity strictly separate.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from dcc_mcp_blender._datablock_identity import (
    build_datablock_identity,
    detect_api_capabilities,
    format_blender_version,
    get_datablock,
    is_strict_true,
    normalize_scan_types,
    resolve_blend_path,
)

CATALOG_FILENAME = "blender_assets.cats.txt"
VALID_IMPORT_METHODS = ("FOLLOW_PREFS", "LINK", "APPEND", "APPEND_REUSE")
_CATALOG_HEADER = (
    "# This is an Asset Catalog Definition file for Blender.\n"
    "#\n"
    "# Empty lines and lines starting with `#` will be ignored.\n"
    "# The first non-ignored line should be the version indicator.\n"
    '# Other lines are of the format "UUID:catalog/path/for/assets:simple catalog name"\n'
    "\n"
    "VERSION 1\n"
    "\n"
)


def _get_asset_libraries_collection(bpy_mod: Any) -> Tuple[Any, Optional[str]]:
    prefs = getattr(getattr(bpy_mod, "context", None), "preferences", None)
    filepaths = getattr(prefs, "filepaths", None)
    libraries = getattr(filepaths, "asset_libraries", None)
    if libraries is None:
        return None, "preferences.filepaths.asset_libraries is unavailable in this Blender host."
    return libraries, None


def _resolve_library_dir(
    bpy_mod: Any,
    library_name: Optional[str] = None,
    library_path: Optional[str] = None,
) -> Tuple[Optional[Path], Optional[str], Optional[str]]:
    """Resolve an Asset Browser library directory.

    Returns ``(resolved_dir, source_kind, error_message)``.
    """
    if library_name and library_path:
        return None, None, "Pass either library_name or library_path, not both."
    if library_path:
        resolved = resolve_blend_path(bpy_mod, library_path)
        if not resolved:
            return None, None, "Could not resolve library_path '{}'.".format(library_path)
        return Path(resolved), "explicit_path", None
    if library_name:
        libraries, err = _get_asset_libraries_collection(bpy_mod)
        if err:
            return None, None, err
        for lib in libraries:
            if getattr(lib, "name", "") == library_name:
                raw_path = getattr(lib, "path", "") or ""
                resolved = resolve_blend_path(bpy_mod, raw_path)
                if not resolved:
                    return None, None, "Asset library '{}' has an empty or unresolvable path.".format(library_name)
                return Path(resolved), "configured_library", None
        return None, None, "No configured asset library named '{}'.".format(library_name)

    blend_filepath = getattr(getattr(bpy_mod, "data", None), "filepath", "") or ""
    if not blend_filepath:
        return None, None, "Current .blend file is unsaved; pass library_name or library_path."
    return Path(blend_filepath).parent, "current_blend", None


def _parse_catalog_file(catalog_file: Path) -> Dict[str, Any]:
    """Parse Blender's ``blender_assets.cats.txt`` format without mutating disk."""
    if not catalog_file.is_file():
        return {
            "catalog_file": str(catalog_file),
            "exists": False,
            "version": None,
            "catalogs": [],
            "warnings": [],
        }

    catalogs: List[Dict[str, str]] = []
    warnings: List[str] = []
    version: Optional[str] = None
    for line_no, raw_line in enumerate(catalog_file.read_text(encoding="utf-8").splitlines(), 1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("VERSION "):
            version = stripped.split(None, 1)[1].strip()
            continue
        parts = stripped.split(":", 2)
        if len(parts) < 2 or not parts[0].strip() or not parts[1].strip():
            warnings.append("Malformed catalog entry at line {}: {!r}".format(line_no, raw_line))
            continue
        cat_uuid = parts[0].strip()
        cat_path = parts[1].strip()
        simple_name = parts[2].strip() if len(parts) == 3 and parts[2].strip() else cat_path.rsplit("/", 1)[-1]
        catalogs.append(
            {
                "uuid": cat_uuid,
                "path": cat_path,
                "simple_name": simple_name,
            }
        )

    return {
        "catalog_file": str(catalog_file),
        "exists": True,
        "version": version,
        "catalogs": catalogs,
        "warnings": warnings,
    }


def _normalize_catalog_path(catalog_path: str) -> Tuple[Optional[str], Optional[str]]:
    if not isinstance(catalog_path, str):
        return None, "catalog_path must be a string."
    if any(ch in catalog_path for ch in (":", "\n", "\r")):
        return None, "catalog_path must not contain ':' or newline characters."
    parts = [part.strip() for part in catalog_path.replace("\\", "/").split("/") if part.strip()]
    if not parts:
        return None, "catalog_path must contain at least one path segment."
    return "/".join(parts), None


def _read_asset_data_dict(datablock: Any) -> Dict[str, Any]:
    asset_data = getattr(datablock, "asset_data", None)
    is_asset = asset_data is not None
    preview = getattr(datablock, "preview", None)
    preview_size: Optional[List[int]] = None
    if preview is not None:
        raw_size = getattr(preview, "image_size", None)
        if raw_size is not None:
            try:
                preview_size = [int(raw_size[0]), int(raw_size[1])]
            except Exception:
                preview_size = None

    if not is_asset:
        return {
            "is_asset": False,
            "description": None,
            "author": None,
            "copyright": None,
            "license": None,
            "catalog_id": None,
            "catalog_simple_name": None,
            "tags": [],
            "has_preview": preview is not None,
            "preview_size": preview_size,
        }

    tags_container = getattr(asset_data, "tags", None) or []
    tags = [getattr(tag, "name", str(tag)) for tag in tags_container]
    return {
        "is_asset": True,
        "description": getattr(asset_data, "description", None),
        "author": getattr(asset_data, "author", None),
        "copyright": getattr(asset_data, "copyright", None),
        "license": getattr(asset_data, "license", None),
        "catalog_id": getattr(asset_data, "catalog_id", None),
        "catalog_simple_name": getattr(asset_data, "catalog_simple_name", None),
        "tags": tags,
        "has_preview": preview is not None,
        "preview_size": preview_size,
    }


def _is_rna_property_readonly(obj: Any, attr: str) -> bool:
    """Return True when Blender RNA metadata marks *attr* as read-only."""
    bl_rna = getattr(obj, "bl_rna", None)
    props = getattr(bl_rna, "properties", None)
    if props is None or not hasattr(props, "get"):
        return False
    prop = props.get(attr)
    return bool(getattr(prop, "is_readonly", False)) if prop is not None else False


def _has_custom_preview_operator(bpy_mod: Any) -> Tuple[Any, bool]:
    """Return ``(operator_callable_or_none, available)`` using ``dir(bpy.ops.ed)``."""
    ed_ops = getattr(getattr(bpy_mod, "ops", None), "ed", None)
    if ed_ops is None or "lib_id_load_custom_preview" not in dir(ed_ops):
        return None, False
    op = getattr(ed_ops, "lib_id_load_custom_preview", None)
    return op, callable(op)


def _validate_asset_metadata_updates(
    bpy_mod: Any,
    datablock: Any,
    *,
    description: Optional[str] = None,
    author: Optional[str] = None,
    copyright_text: Optional[str] = None,
    license_text: Optional[str] = None,
    catalog_id: Optional[str] = None,
    add_tags: Optional[List[str]] = None,
    remove_tags: Optional[List[str]] = None,
    preview_filepath: Optional[str] = None,
) -> Optional[str]:
    """Validate metadata arguments before mutating the data-block (including pre-mark)."""
    asset_data = getattr(datablock, "asset_data", None)
    scalar_updates: List[Tuple[str, str, Any]] = [
        ("description", "description", description),
        ("author", "author", author),
        ("copyright", "copyright", copyright_text),
        ("license", "license", license_text),
        ("catalog_id", "catalog_id", catalog_id),
    ]
    if asset_data is not None:
        for label, attr, value in scalar_updates:
            if value is None:
                continue
            if not hasattr(asset_data, attr):
                return "Asset metadata field '{}' is unavailable in Blender {}.".format(
                    label, format_blender_version(bpy_mod)
                )
            if _is_rna_property_readonly(asset_data, attr):
                return "Asset metadata field '{}' is read-only in Blender {}.".format(
                    label, format_blender_version(bpy_mod)
                )
        tags_container = getattr(asset_data, "tags", None)
        if add_tags and (tags_container is None or not hasattr(tags_container, "new")):
            return "Asset tags API is unavailable on this Blender host."
        if remove_tags and (tags_container is None or not hasattr(tags_container, "remove")):
            return "Asset tags removal API is unavailable on this Blender host."

    if preview_filepath:
        resolved_preview = resolve_blend_path(bpy_mod, preview_filepath)
        if not resolved_preview or not Path(resolved_preview).is_file():
            return "Preview file not found: '{}'.".format(preview_filepath)
    return None


def _apply_asset_metadata(
    bpy_mod: Any,
    datablock: Any,
    *,
    description: Optional[str] = None,
    author: Optional[str] = None,
    copyright_text: Optional[str] = None,
    license_text: Optional[str] = None,
    catalog_id: Optional[str] = None,
    add_tags: Optional[List[str]] = None,
    remove_tags: Optional[List[str]] = None,
    generate_preview: bool = False,
    preview_filepath: Optional[str] = None,
) -> Tuple[List[str], List[str], Optional[str]]:
    """Apply supported metadata updates to an already-marked asset.

    Returns ``(updated_fields, warnings, error_message)``.
    """
    asset_data = getattr(datablock, "asset_data", None)
    if asset_data is None:
        return [], [], "Data-block '{}' is not marked as an asset.".format(getattr(datablock, "name", ""))

    validation_err = _validate_asset_metadata_updates(
        bpy_mod,
        datablock,
        description=description,
        author=author,
        copyright_text=copyright_text,
        license_text=license_text,
        catalog_id=catalog_id,
        add_tags=add_tags,
        remove_tags=remove_tags,
        preview_filepath=preview_filepath,
    )
    if validation_err:
        return [], [], validation_err

    updated: List[str] = []
    warnings: List[str] = []

    scalar_updates: List[Tuple[str, str, Any]] = [
        ("description", "description", description),
        ("author", "author", author),
        ("copyright", "copyright", copyright_text),
        ("license", "license", license_text),
        ("catalog_id", "catalog_id", catalog_id),
    ]
    for label, attr, value in scalar_updates:
        if value is None:
            continue
        setattr(asset_data, attr, value)
        updated.append(label)

    tags_container = getattr(asset_data, "tags", None)
    if add_tags:
        for tag in add_tags:
            tag_name = str(tag).strip()
            if not tag_name:
                continue
            existing = [t for t in tags_container if getattr(t, "name", "") == tag_name]
            if not existing:
                try:
                    tags_container.new(tag_name, skip_if_exists=True)
                except TypeError:
                    tags_container.new(tag_name)
        updated.append("tags")

    if remove_tags:
        remove_set = {str(tag).strip() for tag in remove_tags if str(tag).strip()}
        for tag_obj in list(tags_container):
            if getattr(tag_obj, "name", "") in remove_set:
                tags_container.remove(tag_obj)
        if "tags" not in updated:
            updated.append("tags")

    if preview_filepath:
        resolved_preview = resolve_blend_path(bpy_mod, preview_filepath)
        load_preview, available = _has_custom_preview_operator(bpy_mod)
        if not available or load_preview is None:
            warnings.append("Custom preview operator lib_id_load_custom_preview is unavailable on this host.")
        else:
            temp_override = getattr(getattr(bpy_mod, "context", None), "temp_override", None)
            if callable(temp_override):
                with temp_override(id=datablock):
                    load_preview(filepath=resolved_preview)
            else:
                load_preview({"id": datablock}, filepath=resolved_preview)
            updated.append("preview_filepath")

    if generate_preview:
        gen_fn = getattr(datablock, "asset_generate_preview", None)
        if not callable(gen_fn):
            warnings.append("asset_generate_preview is unavailable on this host.")
        else:
            gen_fn()
            updated.append("preview_generated")

    return updated, warnings, None


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".cats_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, str(path))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def list_asset_libraries() -> dict:
    """List configured Blender Asset Browser libraries with catalog status."""
    try:
        import bpy

        libraries, err = _get_asset_libraries_collection(bpy)
        capabilities = detect_api_capabilities(bpy)
        if err:
            return skill_error(
                "Asset libraries unavailable",
                err,
                api_capabilities=capabilities,
            )

        entries: List[Dict[str, Any]] = []
        for lib in libraries:
            raw_path = getattr(lib, "path", "") or ""
            resolved = resolve_blend_path(bpy, raw_path)
            path_obj = Path(resolved) if resolved else None
            path_exists = bool(path_obj and path_obj.is_dir())
            catalog_file = path_obj / CATALOG_FILENAME if path_obj else None
            catalog_info = (
                _parse_catalog_file(catalog_file)
                if catalog_file is not None
                else {"exists": False, "catalogs": [], "warnings": []}
            )
            entries.append(
                {
                    "name": getattr(lib, "name", ""),
                    "path": raw_path,
                    "resolved_path": resolved,
                    "path_exists": path_exists,
                    "import_method": getattr(lib, "import_method", None),
                    "use_relative_path": getattr(lib, "use_relative_path", None),
                    "catalog_file": str(catalog_file) if catalog_file else None,
                    "catalog_file_exists": bool(catalog_info["exists"]),
                    "catalog_count": len(catalog_info["catalogs"]),
                    "catalog_warnings": catalog_info["warnings"],
                }
            )

        return skill_success(
            "Found {} configured asset library(ies)".format(len(entries)),
            libraries=entries,
            count=len(entries),
            blender_version=capabilities["blender_version"],
            api_capabilities=capabilities,
            prompt="Use list_asset_catalogs to inspect catalogs inside a library.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to list asset libraries")


def configure_asset_library(
    name: str,
    path: str,
    import_method: Optional[str] = None,
    use_relative_path: Optional[bool] = None,
    allow_missing_path: bool = False,
    save_preferences: bool = False,
) -> dict:
    """Create or update a configured Blender Asset Browser library."""
    if not name or not isinstance(name, str) or not name.strip():
        return skill_error("Invalid name", "name must be a non-empty string.")
    if not path or not isinstance(path, str) or not path.strip():
        return skill_error("Invalid path", "path must be a non-empty string.")
    if import_method is not None and import_method not in VALID_IMPORT_METHODS:
        return skill_error(
            "Invalid import_method",
            "Expected one of {}.".format(", ".join(VALID_IMPORT_METHODS)),
        )

    try:
        import bpy

        libraries, err = _get_asset_libraries_collection(bpy)
        capabilities = detect_api_capabilities(bpy)
        if err:
            return skill_error("Asset libraries unavailable", err, api_capabilities=capabilities)

        resolved = resolve_blend_path(bpy, path)
        if not resolved:
            return skill_error("Invalid path", "Could not resolve asset library path '{}'.".format(path))
        if not Path(resolved).is_dir() and not allow_missing_path:
            return skill_error(
                "Asset library path does not exist",
                "Directory '{}' not found. Pass allow_missing_path=true to register it anyway.".format(resolved),
                resolved_path=resolved,
            )

        existing = None
        for lib in libraries:
            if getattr(lib, "name", "") == name:
                existing = lib
                break

        created = existing is None
        if created:
            try:
                entry = libraries.new(name=name, directory=resolved)
            except TypeError:
                entry = libraries.new(name, resolved)
        else:
            entry = existing
            entry.path = resolved

        warnings: List[str] = []
        if import_method is not None:
            if hasattr(entry, "import_method"):
                entry.import_method = import_method
            else:
                warnings.append("import_method is unsupported on Blender {}.".format(capabilities["blender_version"]))

        if use_relative_path is not None:
            if hasattr(entry, "use_relative_path"):
                entry.use_relative_path = bool(use_relative_path)
            else:
                warnings.append(
                    "use_relative_path is unsupported on Blender {}.".format(capabilities["blender_version"])
                )

        preferences_saved = False
        if save_preferences:
            save_fn = getattr(getattr(getattr(bpy, "ops", None), "wm", None), "save_userpref", None)
            if callable(save_fn):
                save_fn()
                preferences_saved = True
            else:
                warnings.append("wm.save_userpref is unavailable; preferences were not persisted.")

        return skill_success(
            "{} asset library '{}'".format("Created" if created else "Updated", getattr(entry, "name", name)),
            created=created,
            library={
                "name": getattr(entry, "name", name),
                "path": getattr(entry, "path", resolved),
                "resolved_path": resolved,
                "path_exists": Path(resolved).is_dir(),
                "import_method": getattr(entry, "import_method", None),
                "use_relative_path": getattr(entry, "use_relative_path", None),
            },
            preferences_saved=preferences_saved,
            warnings=warnings,
            blender_version=capabilities["blender_version"],
            prompt="Use list_asset_catalogs or upsert_asset_catalog to manage catalogs in this library.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to configure asset library '{}'".format(name))


def list_asset_catalogs(
    library_name: Optional[str] = None,
    library_path: Optional[str] = None,
) -> dict:
    """Inspect Asset Browser catalogs in ``blender_assets.cats.txt``."""
    try:
        import bpy

        lib_dir, source_kind, err = _resolve_library_dir(bpy, library_name=library_name, library_path=library_path)
        if err:
            return skill_error("Cannot resolve asset library directory", err)
        catalog_file = lib_dir / CATALOG_FILENAME
        parsed = _parse_catalog_file(catalog_file)
        return skill_success(
            "Found {} catalog(s) in {}".format(len(parsed["catalogs"]), source_kind),
            library_dir=str(lib_dir),
            source_kind=source_kind,
            catalog_file=parsed["catalog_file"],
            exists=parsed["exists"],
            catalog_version=parsed["version"],
            catalogs=parsed["catalogs"],
            count=len(parsed["catalogs"]),
            warnings=parsed["warnings"],
            blender_version=format_blender_version(bpy),
            prompt="Use upsert_asset_catalog to create or update a catalog UUID.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to list asset catalogs")


def upsert_asset_catalog(
    catalog_path: str,
    catalog_uuid: Optional[str] = None,
    simple_name: Optional[str] = None,
    library_name: Optional[str] = None,
    library_path: Optional[str] = None,
) -> dict:
    """Create or update an Asset Browser catalog entry in ``blender_assets.cats.txt``."""
    norm_path, path_err = _normalize_catalog_path(catalog_path)
    if path_err:
        return skill_error("Invalid catalog_path", path_err)

    explicit_uuid = str(catalog_uuid).strip() if catalog_uuid else None
    if explicit_uuid:
        try:
            uuid.UUID(explicit_uuid)
        except ValueError:
            return skill_error("Invalid catalog_uuid", "'{}' is not a valid UUID.".format(explicit_uuid))

    if simple_name is not None and any(ch in simple_name for ch in ("\n", "\r")):
        return skill_error("Invalid simple_name", "simple_name must not contain newline characters.")
    final_simple = (
        str(simple_name).strip() if simple_name and str(simple_name).strip() else norm_path.rsplit("/", 1)[-1]
    )

    try:
        import bpy

        lib_dir, source_kind, err = _resolve_library_dir(bpy, library_name=library_name, library_path=library_path)
        if err:
            return skill_error("Cannot resolve asset library directory", err)

        catalog_file = lib_dir / CATALOG_FILENAME
        existing_uuid: Optional[str] = None
        if catalog_file.is_file():
            parsed_existing = _parse_catalog_file(catalog_file)
            for entry in parsed_existing["catalogs"]:
                if entry["path"] == norm_path:
                    existing_uuid = entry["uuid"]
                    break

        resolved_uuid = explicit_uuid or existing_uuid or str(uuid.uuid4())
        new_line = "{}:{}:{}".format(resolved_uuid, norm_path, final_simple)
        created = True
        if catalog_file.is_file():
            existing_lines = catalog_file.read_text(encoding="utf-8").splitlines()
            output_lines: List[str] = []
            replaced = False
            for raw_line in existing_lines:
                stripped = raw_line.strip()
                if stripped and not stripped.startswith("#") and not stripped.startswith("VERSION "):
                    parts = stripped.split(":", 2)
                    if len(parts) >= 2 and (parts[0].strip() == resolved_uuid or parts[1].strip() == norm_path):
                        if not replaced:
                            output_lines.append(new_line)
                            replaced = True
                            created = False
                        continue
                output_lines.append(raw_line)
            if not replaced:
                output_lines.append(new_line)
            content = "\n".join(output_lines) + "\n"
        else:
            content = _CATALOG_HEADER + new_line + "\n"

        _atomic_write_text(catalog_file, content)
        return skill_success(
            "{} asset catalog '{}'".format("Created" if created else "Updated", norm_path),
            created=created,
            source_kind=source_kind,
            library_dir=str(lib_dir),
            catalog_file=str(catalog_file),
            catalog={
                "uuid": resolved_uuid,
                "path": norm_path,
                "simple_name": final_simple,
            },
            blender_version=format_blender_version(bpy),
            prompt="Use mark_datablock_asset or update_datablock_asset_metadata with catalog_id.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to upsert asset catalog '{}'".format(norm_path))


def mark_datablock_asset(
    data_type: str,
    name: str,
    description: Optional[str] = None,
    author: Optional[str] = None,
    copyright_text: Optional[str] = None,
    license_text: Optional[str] = None,
    catalog_id: Optional[str] = None,
    tags: Optional[List[str]] = None,
    generate_preview: bool = False,
    preview_filepath: Optional[str] = None,
) -> dict:
    """Mark an explicit local data-block as a Blender asset and set optional metadata."""
    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name, local_only=True)
        if err:
            # Fall back to general lookup so linked-only targets return the clearer ownership error.
            dtype, datablock, err = get_datablock(bpy, data_type, name)
            if err:
                return skill_error("Data-block not found", err)

        identity = build_datablock_identity(bpy, datablock, dtype)
        if getattr(datablock, "library", None) is not None:
            return skill_error(
                "Cannot mark linked data-block as an asset",
                "Data-block '{}' is owned by external library '{}'. Make a local copy or override first.".format(
                    name, identity["source_library"]["library_name"]
                ),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )
        if getattr(datablock, "override_library", None) is not None:
            return skill_error(
                "Cannot mark library override data-block as an asset",
                "Data-block '{}' is a library override; Blender ignores asset_mark() on overrides. "
                "Mark the source library data-block or make a local copy first.".format(name),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        mark_fn = getattr(datablock, "asset_mark", None)
        if not callable(mark_fn):
            return skill_error(
                "Asset marking unavailable",
                "Data-block '{}' ({}) does not support asset_mark() on Blender {}.".format(
                    name, dtype, format_blender_version(bpy)
                ),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        pre_err = _validate_asset_metadata_updates(
            bpy,
            datablock,
            description=description,
            author=author,
            copyright_text=copyright_text,
            license_text=license_text,
            catalog_id=catalog_id,
            add_tags=tags,
            preview_filepath=preview_filepath,
        )
        if pre_err:
            return skill_error(
                "Invalid asset metadata request",
                pre_err,
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        was_marked = getattr(datablock, "asset_data", None) is not None
        mark_fn()
        updated_fields, warnings, meta_err = _apply_asset_metadata(
            bpy,
            datablock,
            description=description,
            author=author,
            copyright_text=copyright_text,
            license_text=license_text,
            catalog_id=catalog_id,
            add_tags=tags,
            generate_preview=generate_preview,
            preview_filepath=preview_filepath,
        )
        if meta_err:
            if not was_marked and callable(getattr(datablock, "asset_clear", None)):
                datablock.asset_clear()
            return skill_error(
                "Asset metadata update failed",
                meta_err,
                source_library=identity["source_library"],
                local_override=identity["local_override"],
                asset=_read_asset_data_dict(datablock),
                updated_fields=updated_fields,
                warnings=warnings,
            )

        return skill_success(
            "Marked {} '{}' as an asset".format(dtype, name),
            source_library=identity["source_library"],
            local_override=identity["local_override"],
            asset=_read_asset_data_dict(datablock),
            updated_fields=updated_fields,
            warnings=warnings,
            blender_version=format_blender_version(bpy),
            prompt="Use inspect_datablock_asset to verify asset metadata and preview state.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to mark {} '{}' as asset".format(data_type, name))


def update_datablock_asset_metadata(
    data_type: str,
    name: str,
    description: Optional[str] = None,
    author: Optional[str] = None,
    copyright_text: Optional[str] = None,
    license_text: Optional[str] = None,
    catalog_id: Optional[str] = None,
    add_tags: Optional[List[str]] = None,
    remove_tags: Optional[List[str]] = None,
    generate_preview: bool = False,
    preview_filepath: Optional[str] = None,
) -> dict:
    """Edit metadata, catalog assignment, tags, or preview on an asset-marked data-block."""
    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name, local_only=True)
        if err:
            dtype, datablock, err = get_datablock(bpy, data_type, name)
            if err:
                return skill_error("Data-block not found", err)

        identity = build_datablock_identity(bpy, datablock, dtype)
        if getattr(datablock, "library", None) is not None:
            return skill_error(
                "Cannot edit metadata on linked data-block",
                "Data-block '{}' is owned by external library '{}'.".format(
                    name, identity["source_library"]["library_name"]
                ),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        updated_fields, warnings, meta_err = _apply_asset_metadata(
            bpy,
            datablock,
            description=description,
            author=author,
            copyright_text=copyright_text,
            license_text=license_text,
            catalog_id=catalog_id,
            add_tags=add_tags,
            remove_tags=remove_tags,
            generate_preview=generate_preview,
            preview_filepath=preview_filepath,
        )
        if meta_err:
            return skill_error(
                "Asset metadata update failed",
                meta_err,
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        return skill_success(
            "Updated asset metadata for {} '{}'".format(dtype, name),
            source_library=identity["source_library"],
            local_override=identity["local_override"],
            asset=_read_asset_data_dict(datablock),
            updated_fields=updated_fields,
            warnings=warnings,
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to update asset metadata for {} '{}'".format(data_type, name))


def clear_datablock_asset(
    data_type: str,
    name: str,
    confirm_clear: bool = False,
    fake_user: bool = False,
) -> dict:
    """Destructively clear the asset mark from an explicit data-block (fail-closed)."""
    if not is_strict_true(confirm_clear):
        return skill_error(
            "Confirmation required",
            "clear_datablock_asset is destructive; pass confirm_clear=true explicitly.",
        )

    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name)
        if err:
            return skill_error("Data-block not found", err)

        identity = build_datablock_identity(bpy, datablock, dtype)
        if getattr(datablock, "library", None) is not None:
            return skill_error(
                "Cannot clear asset mark on linked data-block",
                "Data-block '{}' is owned by external library '{}'.".format(
                    name, identity["source_library"]["library_name"]
                ),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        clear_fn = getattr(datablock, "asset_clear", None)
        if not callable(clear_fn):
            return skill_error(
                "Asset clear unavailable",
                "Data-block '{}' does not support asset_clear() on Blender {}.".format(
                    name, format_blender_version(bpy)
                ),
                source_library=identity["source_library"],
                local_override=identity["local_override"],
            )

        was_asset = getattr(datablock, "asset_data", None) is not None
        clear_fn()
        # Blender's ID.asset_clear() resets use_fake_user to False, so restore it afterward.
        if fake_user and hasattr(datablock, "use_fake_user"):
            datablock.use_fake_user = True

        return skill_success(
            "Cleared asset mark from {} '{}'".format(dtype, name),
            was_asset=was_asset,
            fake_user_preserved=bool(fake_user and getattr(datablock, "use_fake_user", False)),
            source_library=identity["source_library"],
            local_override=identity["local_override"],
            asset=_read_asset_data_dict(datablock),
            blender_version=format_blender_version(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to clear asset mark on {} '{}'".format(data_type, name))


def inspect_datablock_asset(data_type: str, name: str) -> dict:
    """Inspect a data-block's asset metadata, preview state, and separate ownership identity."""
    try:
        import bpy

        dtype, datablock, err = get_datablock(bpy, data_type, name)
        if err:
            return skill_error("Data-block not found", err)

        identity = build_datablock_identity(bpy, datablock, dtype)
        return skill_success(
            "Inspected asset state for {} '{}'".format(dtype, name),
            source_library=identity["source_library"],
            local_override=identity["local_override"],
            asset=_read_asset_data_dict(datablock),
            blender_version=format_blender_version(bpy),
            api_capabilities=detect_api_capabilities(bpy),
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect asset {} '{}'".format(data_type, name))


def list_marked_assets(
    data_types: Optional[List[str]] = None,
    catalog_id: Optional[str] = None,
    tag: Optional[str] = None,
) -> dict:
    """List asset-marked data-blocks with separate source-library and local-override identity."""
    scan_types, type_err = normalize_scan_types(data_types)
    if type_err:
        return skill_error("Invalid data_types", type_err)

    try:
        import bpy

        assets: List[Dict[str, Any]] = []
        tag_filter = str(tag).strip() if tag else None
        for dtype in scan_types:
            container = getattr(bpy.data, dtype, None)
            if not container:
                continue
            for datablock in container:
                if getattr(datablock, "asset_data", None) is None:
                    continue
                asset_info = _read_asset_data_dict(datablock)
                if catalog_id and asset_info.get("catalog_id") != catalog_id:
                    continue
                if tag_filter and tag_filter not in asset_info.get("tags", []):
                    continue
                identity = build_datablock_identity(bpy, datablock, dtype)
                assets.append(
                    {
                        "source_library": identity["source_library"],
                        "local_override": identity["local_override"],
                        "asset": asset_info,
                    }
                )

        assets.sort(key=lambda item: (item["local_override"]["data_type"], item["local_override"]["local_name"]))
        return skill_success(
            "Found {} marked asset(s)".format(len(assets)),
            assets=assets,
            count=len(assets),
            scanned_types=scan_types,
            blender_version=format_blender_version(bpy),
            prompt="Use inspect_datablock_asset or update_datablock_asset_metadata to inspect or edit one asset.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to list marked assets")
