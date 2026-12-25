"""add_tracking_track entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import add_tracking_track


@skill_entry
def main(**kwargs) -> dict:
    return add_tracking_track(**kwargs)
