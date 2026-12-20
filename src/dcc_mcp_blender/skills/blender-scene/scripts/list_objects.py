"""List file objects with current-scene membership and context selection."""

from __future__ import annotations

from typing import Any, Callable, Iterable, Optional, Set

from dcc_mcp_core.skill import skill_entry, skill_error, skill_exception, skill_success

from dcc_mcp_blender._modeling_common import object_identity


def _context_ids(read: Callable[[], Optional[Iterable[Any]]]) -> Optional[Set[int]]:
    """Read one context collection by identity, distinguishing unavailable from empty."""
    try:
        objects = read()
        return None if objects is None else {object_identity(obj) for obj in objects}
    except (AttributeError, ReferenceError, RuntimeError, TypeError):
        return None


def list_objects(object_type: Optional[str] = None) -> dict:
    """List objects in the Blender file.

    Args:
        object_type: Optional Blender object type filter, e.g. ``"MESH"``,
            ``"LIGHT"``, ``"CAMERA"``, ``"ARMATURE"``.

    Returns:
        The count and rows cover the file. Each row reports in_current_scene
        and selected independently when available. Omission means unknown.
    """
    try:
        import bpy

        # A scene may include objects excluded from the active view layer.
        scene = _context_ids(lambda: bpy.context.scene.objects)
        selected = _context_ids(lambda: bpy.context.selected_objects)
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
        return skill_exception(exc, message="Failed to list objects")


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`list_objects`."""
    return list_objects(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
