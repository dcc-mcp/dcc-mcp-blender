"""set_solver_keyframes entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import set_solver_keyframes


@skill_entry
def main(**kwargs) -> dict:
    return set_solver_keyframes(**kwargs)
