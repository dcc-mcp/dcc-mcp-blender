"""clear_tracking_solution entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import clear_tracking_solution


@skill_entry
def main(**kwargs) -> dict:
    return clear_tracking_solution(**kwargs)
