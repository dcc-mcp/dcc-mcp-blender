"""cancel_tracking_job entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_jobs import cancel_tracking_job


@skill_entry
def main(**kwargs) -> dict:
    return cancel_tracking_job(**kwargs)
