"""configure_tracking_settings entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._motion_tracking_ops import configure_tracking_settings


@skill_entry
def main(**kwargs) -> dict:
    return configure_tracking_settings(**kwargs)
