"""Apply bpy.ops.object.voxel_remesh to a mesh in OBJECT mode."""

from __future__ import annotations

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._sculpt_paint_ops import voxel_remesh


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`voxel_remesh`."""
    return voxel_remesh(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
