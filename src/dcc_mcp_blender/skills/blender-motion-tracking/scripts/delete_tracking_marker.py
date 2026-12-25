"""delete_tracking_marker entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import delete_tracking_marker


@skill_entry
def main(**kwargs) -> dict:
    return delete_tracking_marker(**kwargs)
