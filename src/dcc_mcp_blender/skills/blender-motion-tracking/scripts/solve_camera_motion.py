"""solve_camera_motion entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import solve_camera_motion


@skill_entry
def main(**kwargs) -> dict:
    return solve_camera_motion(**kwargs)
