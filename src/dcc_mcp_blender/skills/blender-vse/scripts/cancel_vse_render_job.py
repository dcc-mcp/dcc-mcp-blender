"""cancel_vse_render_job entry point."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._vse_render_ops import cancel_vse_render_job


@skill_entry
def main(**kwargs) -> dict:
    return cancel_vse_render_job(**kwargs)
