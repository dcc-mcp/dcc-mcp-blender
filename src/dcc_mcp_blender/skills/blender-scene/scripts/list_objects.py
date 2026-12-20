"""List Blender file objects and their current context selection."""

from __future__ import annotations

from typing import Any, Optional, Set

from dcc_mcp_core.skill import skill_entry, skill_error, skill_exception, skill_success

from dcc_mcp_blender._modeling_common import object_identity


def _selection_ids(bpy: Any) -> Optional[Set[int]]:
    """Snapshot the same context as scene://current, without joining on names."""
    try:
        selected = bpy.context.selected_objects
        return None if selected is None else {object_identity(obj) for obj in selected}
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        # A missing context must not turn unknown selection into an empty one.
        return None


def list_objects(object_type: Optional[str] = None) -> dict:
    """List objects in the Blender file.

    Args:
        object_type: Optional Blender object type filter, e.g. ``"MESH"``,
            ``"LIGHT"``, ``"CAMERA"``, ``"ARMATURE"``.

    Returns:
        Each object in context.objects includes a boolean selected field when
        the active context exposes its selection. Omission means unknown.
    """
    try:
        import bpy

        selected = _selection_ids(bpy)
        type_filter = object_type.upper() if object_type else None
        result = []
        for obj in bpy.data.objects:
            if type_filter and obj.type != type_filter:
                continue
            row = {
                "name": obj.name,
                "type": obj.type,
                "location": list(obj.location),
                "visible": not obj.hide_viewport,
            }
            if selected is not None:
                row["selected"] = object_identity(obj) in selected
            result.append(row)
        return skill_success(
            f"Found {len(result)} objects",
            objects=result,
            count=len(result),
            prompt="Use get_scene_info for a hierarchical view, or manipulate objects with the blender-objects skill.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to list objects")


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`list_objects`."""
    return list_objects(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
