"""list_tracking_tracks entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import list_tracking_tracks


@skill_entry
def main(**kwargs) -> dict:
    return list_tracking_tracks(**kwargs)
