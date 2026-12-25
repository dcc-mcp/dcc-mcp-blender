"""configure_stabilization entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import configure_stabilization


@skill_entry
def main(**kwargs) -> dict:
    return configure_stabilization(**kwargs)
