"""List file objects with current-scene membership and context selection."""

from __future__ import annotations

from typing import Any, Callable, Iterable, Optional, Set

from dcc_mcp_core.skill import skill_entry, skill_error, skill_exception, skill_success

from dcc_mcp_blender._guarded_selection import outliner_rows
from dcc_mcp_blender._modeling_common import object_identity


def _context_ids(read: Callable[[], Optional[Iterable[Any]]]) -> Optional[Set[int]]:
    """Read one context collection by identity, distinguishing unavailable from empty."""
    try:
        objects = read()
        return None if objects is None else {object_identity(obj) for obj in objects}
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        return None


def list_objects(object_type: Optional[str] = None, outliner: bool = False) -> dict:
    """List objects in the Blender file.

    Args:
        object_type: Optional Blender object type filter, e.g. ``"MESH"``,
            ``"LIGHT"``, ``"CAMERA"``, ``"ARMATURE"``.
        outliner: Read only the first 80 scene objects before filtering by type.

    Returns:
        File rows report scene membership and context selection when known.
        Outliner rows report the active layer selection and an opaque selection_ref.
    """
    if not isinstance(outliner, bool):
        return skill_error("Invalid outliner option", "outliner must be a boolean.")
    try:
        import bpy

        type_filter = object_type.upper() if object_type else None
        if outliner:
            rows = outliner_rows(bpy, type_filter)
            return skill_success(
                f"Found {len(rows)} scene objects",
                objects=rows,
                count=len(rows),
                prompt="Use set_selection with one name, mode replace and its expected_selection_ref.",
            )

        # A scene may include objects excluded from the active view layer.
        scene = _context_ids(lambda: bpy.context.scene.objects)
        selected = _context_ids(lambda: bpy.context.selected_objects)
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
            if scene is not None or selected is not None:
                identity = object_identity(obj)
                if scene is not None:
                    row["in_current_scene"] = identity in scene
                if selected is not None:
                    row["selected"] = identity in selected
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
        if outliner:
            return skill_error("Outliner unavailable", "Refresh the current Blender scene and view layer.")
        return skill_exception(exc, message="Failed to list objects")


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`list_objects`."""
    return list_objects(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
