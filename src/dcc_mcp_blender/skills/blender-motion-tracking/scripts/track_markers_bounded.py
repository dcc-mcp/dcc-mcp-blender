"""track_markers_bounded entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import track_markers_bounded


@skill_entry
def main(**kwargs) -> dict:
    return track_markers_bounded(**kwargs)
