"""mute_tracking_markers entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import mute_tracking_markers


@skill_entry
def main(**kwargs) -> dict:
    return mute_tracking_markers(**kwargs)
