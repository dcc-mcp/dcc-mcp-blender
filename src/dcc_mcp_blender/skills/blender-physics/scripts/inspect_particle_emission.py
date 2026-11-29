"""Inspect evaluated emitter particles in the current dependency graph."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._physics_ops import inspect_particle_emission


@skill_entry
def main(**kwargs) -> dict:
    return inspect_particle_emission(**kwargs)
