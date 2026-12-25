"""create_tracking_object entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import create_tracking_object


@skill_entry
def main(**kwargs) -> dict:
    return create_tracking_object(**kwargs)
