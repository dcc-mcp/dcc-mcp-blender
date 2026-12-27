"""Read-only screening of sampled mesh motion."""

import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path

from dcc_mcp_core.skill import skill_error, skill_success

from ._physics_ops import _cache_context

ALLOWED_MODIFIERS = frozenset({"SUBSURF", "SOLIDIFY", "ARMATURE", "COLLISION", "CLOTH"})


def audit_cloth_motion(
    object_name,
    colliders,
    frame_start,
    frame_end,
    max_tests=250000,
    expected_saved_sha256=None,
    include_self_contact=False,
):
    """Inspect linear motion between integer samples without seeking the live scene."""
    import bpy

    start = time.perf_counter()
    if (
        not isinstance(colliders, list)
        or not 1 <= len(colliders) <= 32
        or not all(isinstance(x, str) and x for x in [object_name, *colliders])
        or len(set([object_name, *colliders])) != len(colliders) + 1
        or not all(type(x) is int for x in (frame_start, frame_end, max_tests))
        or type(include_self_contact) is not bool
        or not 1 <= max_tests <= 1000000
        or not 1 <= frame_end - frame_start <= 47
        or not -1048574 <= frame_start < frame_end <= 1048574
    ):
        return skill_error("Invalid motion request", "Use distinct mesh names, 2-48 frames and 1-1000000 tests.")
    if expected_saved_sha256 is not None and (
        not isinstance(expected_saved_sha256, str)
        or len(expected_saved_sha256) != 64
        or any(c not in "0123456789abcdef" for c in expected_saved_sha256)
    ):
        return skill_error("Invalid digest", "Supply a lowercase SHA-256 hex digest.")
    scene = bpy.context.scene
    layer = bpy.context.view_layer
    request = dict(
        scene=scene.name,
        layer=layer.name,
        object_name=object_name,
        colliders=colliders,
        frame_start=frame_start,
        frame_end=frame_end,
        max_tests=max_tests,
        include_self_contact=include_self_contact,
    )

    def receipt(status, **details):
        return skill_success(
            "Linear mesh motion screening",
            **request,
            status=status,
            complete=status != "incomplete",
            passed=status == "clear",
            mutation_applied=False,
            elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
            **details,
        )

    if bpy.data.libraries or scene.rigidbody_world:
        return receipt("incomplete", reason="unsupported_scene")
    bakes = []
    for name in [object_name, *colliders]:
        obj = layer.objects.get(name)
        if obj is None or obj.type != "MESH":
            return skill_error("Missing mesh", name)
        if not obj.visible_get(view_layer=layer):
            return receipt("incomplete", reason="hidden_object")
        for mod in obj.modifiers:
            fixed = mod.type == "TRIANGULATE" and mod.quad_method == "FIXED" and mod.ngon_method == "CLIP"
            if mod.type not in ALLOWED_MODIFIERS and not fixed:
                return receipt("incomplete", reason="unsupported_modifier")
            if mod.type == "CLOTH":
                bakes.append([name, mod.name])
                cache = _cache_context(mod.point_cache)
                if (
                    not cache["is_baked"]
                    or cache["use_disk_cache"]
                    or mod.point_cache.use_external
                    or mod.point_cache.is_outdated
                    or cache["frame_start"] > frame_start
                    or cache["frame_end"] < frame_end
                ):
                    return receipt("incomplete", reason="embedded_bake_required")
    try:
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            snapshot = root / "snapshot.blend"
            # Library-only writes discard embedded point caches. Bind Cloth
            # reports to a byte copy of the saved file, never a fresh solve.
            request["bakes"] = bakes
            if expected_saved_sha256 is not None and not bakes:
                return receipt("incomplete", reason="embedded_bake_required")
            if bakes:
                # Blender's is_dirty flag misses direct RNA/Python edits and
                # behaves inconsistently in background mode, so saved-file
                # audits always require an explicit caller-pinned digest.
                request["scope"] = "saved_file"
                request["live_dirty"] = bool(bpy.data.is_dirty)
                if not bpy.data.filepath or expected_saved_sha256 is None:
                    return receipt("incomplete", reason="saved_scene_required")
                digest = hashlib.sha256()
                with Path(bpy.data.filepath).open("rb") as source, snapshot.open("wb") as dest:
                    for chunk in iter(lambda: source.read(1 << 20), b""):
                        if dest.tell() + len(chunk) > 512 << 20:
                            return receipt("incomplete", reason="file_budget")
                        digest.update(chunk)
                        dest.write(chunk)
                if expected_saved_sha256 is not None and digest.hexdigest() != expected_saved_sha256:
                    return receipt("incomplete", reason="saved_digest_mismatch")
                request["saved_sha256"] = digest.hexdigest()
            else:
                bpy.data.libraries.write(str(snapshot), {scene}, path_remap="ABSOLUTE")
            (root / "request.json").write_text(json.dumps(request))
            subprocess.run(
                [
                    bpy.app.binary_path,
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    "-t",
                    "4",
                    str(snapshot),
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(Path(__file__).with_name("_motion_worker.py")),
                    "--",
                    scratch,
                ],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
            )
            return receipt(**json.loads((root / "response.json").read_text()))
    except subprocess.TimeoutExpired:
        return receipt("incomplete", reason="worker_timeout")
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError):
        return receipt("incomplete", reason="snapshot_failed")
