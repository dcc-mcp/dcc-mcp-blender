"""inspect_movie_clip entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import inspect_movie_clip


@skill_entry
def main(**kwargs) -> dict:
    return inspect_movie_clip(**kwargs)
