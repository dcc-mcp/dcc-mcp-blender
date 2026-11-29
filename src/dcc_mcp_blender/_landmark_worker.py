"""Evaluate a temporary scene snapshot in a background Blender process."""

import json
import math
import sys
from pathlib import Path


def sample(directory):
    import bpy

    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    scene = bpy.data.scenes[request["scene"]]
    layer = scene.view_layers[request["view_layer"]]
    rig = layer.objects[request["armature"]]
    rows = []
    with bpy.context.temp_override(scene=scene, view_layer=layer):
        for time, frame in zip(request["times"], request["frames"]):
            whole = math.floor(frame)
            scene.frame_set(whole, subframe=frame - whole)
            graph = bpy.context.evaluated_depsgraph_get()
            bones = rig.evaluated_get(graph).pose.bones
            if bpy.app.autoexec_fail:
                raise ValueError("Pose evaluation requires scripted dependencies disabled in the isolated sampler")
            rows.append({"time_seconds": time, "points": {name: list(bones[name].head) for name in request["bones"]}})
    return rows


if __name__ == "__main__":
    directory = Path(sys.argv[sys.argv.index("--") + 1])
    try:
        result = {"samples": sample(directory)}
    except Exception as exc:
        result = {"error": str(exc)}
    (directory / "result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
