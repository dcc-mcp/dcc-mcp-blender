"""Key one component of a Blender pose bone's current transform."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._armature_pose_ops import set_pose_bone_keyframe


@skill_entry
def main(**kwargs) -> dict:
    """Run the typed pose keyframe operation."""
    return set_pose_bone_keyframe(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
