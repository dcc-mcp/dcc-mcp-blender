"""get_stabilization_status entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import get_stabilization_status


@skill_entry
def main(**kwargs) -> dict:
    return get_stabilization_status(**kwargs)
