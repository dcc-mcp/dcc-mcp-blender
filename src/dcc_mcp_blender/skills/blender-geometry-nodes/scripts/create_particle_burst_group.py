"""Create an editable, deterministic particle burst group."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._particle_burst import create_particle_burst_group


@skill_entry
def main(name, **kwargs):
    return create_particle_burst_group(name)
