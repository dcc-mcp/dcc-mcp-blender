"""detect_tracking_features entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import detect_tracking_features


@skill_entry
def main(**kwargs) -> dict:
    return detect_tracking_features(**kwargs)
