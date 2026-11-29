"""Sample evaluated armature-space bone origins on the active scene timeline."""

from dcc_mcp_core.skill import skill_entry

from dcc_mcp_blender._armature_pose_ops import sample_animation_landmarks


@skill_entry
def main(armature_name, bone_names, times_seconds, origin_frame, **kwargs):
    return sample_animation_landmarks(armature_name, bone_names, times_seconds, origin_frame)
