"""Bounded swept triangle screening. Runs only in the isolated Blender process."""

import json
import sys
from pathlib import Path

import numpy as np

GRID = 1 << 33
ALLOWED_MODIFIERS = frozenset({"SUBSURF", "SOLIDIFY", "ARMATURE", "COLLISION", "CLOTH"})


def _separated(a, b, axis, depth):
    # Any direction works as a separation witness. Quantize even approximate
    # normals before projection. With |x| <= 2^43, each component of
    # a difference is at most 2^44. Three products of size <= 2^60
    # plus the subdivision margin fit signed int64.
    scale = np.maximum(abs(axis).max(1), 1)
    n = np.rint(axis * ((1 << 16) / scale)[:, None]).astype(np.int64)
    # Relative translations are linear too. Each vertex is within one grid
    # unit initially and loses at most one more per rounded bisection.
    pad = 2 * (depth + 1) * abs(n).sum(1)
    x = np.einsum("ijkl,il->ijk", a - b[:, :, :1], n)
    y = np.einsum("ijkl,il->ijk", b - b[:, :, :1], n)
    return (x.min((1, 2)) > y.max((1, 2)) + pad) | (y.min((1, 2)) > x.max((1, 2)) + pad)


def _visit(a, b, ids, stats, limit, depth=0, cell=0):
    if stats["pair_tests"] + len(ids) > limit:
        raise ValueError("pair_budget")
    stats["pair_tests"] += len(ids)
    u, v = (np.diff(t[:, 0, [0, 1, 2, 0]].astype(float), axis=1) for t in (a, b))
    keep = ~_separated(a, b, np.cross(v[:, 0], v[:, 1]), depth)
    if not keep.any():
        return {}
    a, b, ids, u, v = a[keep], b[keep], ids[keep], u[keep], v[keep]
    # Remaining axes for survivors only.
    for i, j in [(-1, -1), *((i, j) for i in range(3) for j in range(3))]:
        axis = np.cross(u[:, 0], u[:, 1]) if i < 0 else np.cross(u[:, i], v[:, j])
        keep = ~_separated(a, b, axis, depth)
        if not keep.any():
            return {}
        a, b, ids, u, v = a[keep], b[keep], ids[keep], u[keep], v[keep]
    if depth == 12:
        return dict.fromkeys(ids.tolist(), cell)
    mid_a, mid_b = ((t[:, 0] + t[:, 1]) // 2 for t in (a, b))
    left = _visit(np.stack((a[:, 0], mid_a), 1), np.stack((b[:, 0], mid_b), 1), ids, stats, limit, depth + 1, cell * 2)
    # One unresolved interval per pair suffices.
    rest = np.array([i not in left for i in ids])
    if rest.any():
        left.update(
            _visit(
                np.stack((mid_a[rest], a[rest, 1]), 1),
                np.stack((mid_b[rest], b[rest, 1]), 1),
                ids[rest],
                stats,
                limit,
                depth + 1,
                cell * 2 + 1,
            )
        )
    return left


def _bounds(first, last):
    return np.minimum(first.min(1), last.min(1)).T.copy(), np.maximum(first.max(1), last.max(1)).T.copy()


def screen(first, last, frame, names, stats, limit):
    lo, hi = _bounds(first[0], last[0])
    for name, b0, b1 in zip(names, first[1:], last[1:]):
        low, high = _bounds(b0, b1)
        low -= 2
        high += 2
        possible = np.flatnonzero(((low <= hi.max(1)[:, None]) & (high >= lo.min(1)[:, None])).all(0))
        stats["box_tests"] += len(b0) + len(possible) * lo.shape[1]
        if stats["box_tests"] > 500_000_000:
            raise ValueError("box_budget")
        for j in possible:
            ids = np.flatnonzero(
                (lo[0] <= high[0, j])
                & (hi[0] >= low[0, j])
                & (lo[1] <= high[1, j])
                & (hi[1] >= low[1, j])
                & (lo[2] <= high[2, j])
                & (hi[2] >= low[2, j])
            )
            if not len(ids):
                continue
            if len(ids) > 8192:
                raise ValueError("batch_budget")
            a = np.stack((first[0][ids], last[0][ids]), 1)
            b = np.broadcast_to(np.stack((b0[j], b1[j])), a.shape)
            hits = _visit(a, b, ids, stats, limit)
            stats["potential_pairs"] += len(hits)
            for i, cell in hits.items():
                if len(stats["examples"]) >= 16:
                    break
                stats["examples"].append(
                    dict(
                        collider=name,
                        triangle=i,
                        other_triangle=int(j),
                        frame=frame,
                        window=[cell / 4096, (cell + 1) / 4096],
                    )
                )


def sample(objects, graph, topology, layer=None):
    result = []
    remaining = 200000
    for obj in objects:
        if layer is not None and not obj.visible_get(view_layer=layer):
            raise ValueError("hidden_object")
        evaluated = obj.evaluated_get(graph)
        if not evaluated.is_evaluated:
            raise ValueError("snapshot_not_evaluated")
        mesh = evaluated.data
        remaining -= len(mesh.loop_triangles)
        if remaining < 0 or not mesh.loop_triangles or len(mesh.vertices) > 200000:
            raise ValueError("geometry_budget_or_empty")
        faces = np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", faces)
        if not np.array_equal(topology.setdefault(obj.name, faces), faces):
            raise ValueError("triangulation_changed")
        points = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", points)
        matrix = np.asarray(evaluated.matrix_world)
        world = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        if not np.isfinite(world).all() or abs(world).max() > 1024:
            raise ValueError("coordinate_range")
        result.append(np.rint(world * GRID).astype(np.int64)[faces.reshape(-1, 3)])
    return result


def audit(request):
    import bpy

    stats = dict(pair_tests=0, box_tests=0, intervals_checked=0, potential_pairs=0, examples=[])
    try:
        scene = bpy.data.scenes[request["scene"]]
        layer = scene.view_layers[request["layer"]]
        objects = [layer.objects[name] for name in [request["object_name"], *request["colliders"]]]
        bakes = []
        if bpy.data.libraries or scene.rigidbody_world:
            raise ValueError("unsupported_snapshot")
        for obj in objects:
            if obj.type != "MESH":
                raise ValueError("unsupported_object")
            if not obj.visible_get(view_layer=layer):
                raise ValueError("hidden_object")
            for modifier in obj.modifiers:
                fixed = (
                    modifier.type == "TRIANGULATE"
                    and modifier.quad_method == "FIXED"
                    and modifier.ngon_method == "CLIP"
                )
                if modifier.type not in ALLOWED_MODIFIERS and not fixed:
                    raise ValueError("unsupported_modifier")
                if modifier.type == "CLOTH":
                    cache = modifier.point_cache
                    if (
                        not modifier.show_viewport
                        or not cache.is_baked
                        or cache.is_outdated
                        or cache.use_disk_cache
                        or cache.use_external
                        or cache.frame_start > request["frame_start"]
                        or cache.frame_end < request["frame_end"]
                    ):
                        raise ValueError("snapshot_cache_unavailable")
                    bakes.append([obj.name, modifier.name])
        if bakes != request["bakes"]:
            raise ValueError("snapshot_cache_mismatch")
        topology = {}
        previous = None
        with bpy.context.temp_override(scene=scene, view_layer=layer):
            for frame in range(request["frame_start"], request["frame_end"] + 1):
                scene.frame_set(frame)
                current = sample(objects, bpy.context.evaluated_depsgraph_get(), topology, layer)
                if bpy.app.autoexec_fail:
                    raise ValueError("blocked_driver")
                if previous is not None:
                    screen(previous, current, frame - 1, request["colliders"], stats, request["max_tests"])
                    stats["intervals_checked"] += 1
                previous = current
    except ValueError as exc:
        return dict(stats, status="incomplete", reason=str(exc))
    return dict(stats, status="potential" if stats["potential_pairs"] else "clear")


if __name__ == "__main__":
    root = Path(sys.argv[-1])
    (root / "response.json").write_text(json.dumps(audit(json.loads((root / "request.json").read_text()))))
