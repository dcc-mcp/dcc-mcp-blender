"""list_movie_clips entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import list_movie_clips


@skill_entry
def main(**kwargs) -> dict:
    return list_movie_clips(**kwargs)
