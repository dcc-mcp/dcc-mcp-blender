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


def _sub(u, v):
    return (u[0] - v[0], u[1] - v[1], u[2] - v[2])


def _cross(u, v):
    return (
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    )


def _dot(u, v):
    return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]


def _orient2d(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment_2d(p, q, r):
    return min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])


def _seg_intersect_2d(p1, q1, p2, q2):
    o1 = _orient2d(p1, q1, p2)
    o2 = _orient2d(p1, q1, q2)
    o3 = _orient2d(p2, q2, p1)
    o4 = _orient2d(p2, q2, q1)
    if (o1 > 0 and o2 < 0 or o1 < 0 and o2 > 0) and (o3 > 0 and o4 < 0 or o3 < 0 and o4 > 0):
        return True
    if o1 == 0 and _on_segment_2d(p1, p2, q1):
        return True
    if o2 == 0 and _on_segment_2d(p1, q2, q1):
        return True
    if o3 == 0 and _on_segment_2d(p2, p1, q2):
        return True
    if o4 == 0 and _on_segment_2d(p2, q1, q2):
        return True
    return False


def _point_in_tri_2d(p, a, b, c):
    o1 = _orient2d(a, b, p)
    o2 = _orient2d(b, c, p)
    o3 = _orient2d(c, a, p)
    has_neg = o1 < 0 or o2 < 0 or o3 < 0
    has_pos = o1 > 0 or o2 > 0 or o3 > 0
    return not (has_neg and has_pos)


def _tri_tri_intersect_2d(a, b):
    for i in range(3):
        a1, a2 = a[i], a[(i + 1) % 3]
        for j in range(3):
            if _seg_intersect_2d(a1, a2, b[j], b[(j + 1) % 3]):
                return True
    return _point_in_tri_2d(a[0], b[0], b[1], b[2]) or _point_in_tri_2d(b[0], a[0], a[1], a[2])


def _plane_line_interval(tri, dists, axis_idx):
    pts = []
    for i in range(3):
        j = (i + 1) % 3
        du, dv = dists[i], dists[j]
        if du == 0:
            pts.append((tri[i][axis_idx], 1))
        if dv == 0:
            pts.append((tri[j][axis_idx], 1))
        elif (du > 0) != (dv > 0):
            num = tri[i][axis_idx] * dv - tri[j][axis_idx] * du
            den = dv - du
            if den < 0:
                num, den = -num, -den
            pts.append((num, den))
    lo = hi = pts[0]
    for p in pts[1:]:
        if p[0] * lo[1] < lo[0] * p[1]:
            lo = p
        if p[0] * hi[1] > hi[0] * p[1]:
            hi = p
    return lo, hi


def _exact_tri_tri_overlap(tri_a, tri_b):
    """Exact integer predicate for closed 3D triangle-triangle intersection."""
    p = [tuple(int(c) for c in v) for v in tri_a]
    q = [tuple(int(c) for c in v) for v in tri_b]
    n1 = _cross(_sub(p[1], p[0]), _sub(p[2], p[0]))
    dq = [_dot(_sub(v, p[0]), n1) for v in q]
    if n1 != (0, 0, 0) and (all(d > 0 for d in dq) or all(d < 0 for d in dq)):
        return False
    n2 = _cross(_sub(q[1], q[0]), _sub(q[2], q[0]))
    dp = [_dot(_sub(v, q[0]), n2) for v in p]
    if n2 != (0, 0, 0) and (all(d > 0 for d in dp) or all(d < 0 for d in dp)):
        return False
    # Coplanar or degenerate: project perpendicular to the dominant normal component.
    if all(d == 0 for d in dq) or all(d == 0 for d in dp) or n1 == (0, 0, 0) or n2 == (0, 0, 0):
        ref = n1 if n1 != (0, 0, 0) else n2
        if ref == (0, 0, 0):
            return any(_tri_tri_intersect_2d([v[:2] for v in p], [v[:2] for v in q]) for _ in (0,))
        drop = max(range(3), key=lambda k: abs(ref[k]))
        axes = [k for k in range(3) if k != drop]
        return _tri_tri_intersect_2d(
            [(v[axes[0]], v[axes[1]]) for v in p],
            [(v[axes[0]], v[axes[1]]) for v in q],
        )
    d = _cross(n1, n2)
    axis_idx = max(range(3), key=lambda k: abs(d[k]))
    lo_a, hi_a = _plane_line_interval(p, dp, axis_idx)
    lo_b, hi_b = _plane_line_interval(q, dq, axis_idx)
    return hi_a[0] * lo_b[1] >= lo_b[0] * hi_a[1] and hi_b[0] * lo_a[1] >= lo_a[0] * hi_b[1]


def _possible_overlap(a, b, stats, limit):
    if stats["pair_tests"] + len(a) > limit:
        raise ValueError("pair_budget")
    stats["pair_tests"] += len(a)
    keep = np.ones(len(a), dtype=bool)
    u, v = (np.diff(t[:, 0, [0, 1, 2, 0]].astype(float), axis=1) for t in (a, b))
    for i, j in [(-1, -1), (-2, -2), *((i, j) for i in range(3) for j in range(3))]:
        if not keep.any():
            break
        if i == -1:
            axis = np.cross(v[keep, 0], v[keep, 1])
        elif i == -2:
            axis = np.cross(u[keep, 0], u[keep, 1])
        else:
            axis = np.cross(u[keep, i], v[keep, j])
        keep_idx = np.flatnonzero(keep)
        keep[keep_idx] = ~_separated(a[keep_idx], b[keep_idx], axis, 0)
    return keep


def _static_overlap(a, b, stats, limit):
    keep = _possible_overlap(a, b, stats, limit)
    # Confirm broad-phase survivors with exact coplanar-aware integer arithmetic.
    for idx in np.flatnonzero(keep):
        if not _exact_tri_tri_overlap(a[idx, 0], b[idx, 0]):
            keep[idx] = False
    return keep


def compute_components(faces):
    """Assign compact connected-component IDs to triangles from vertex indices."""
    if not len(faces):
        return np.empty(0, dtype=np.int32)
    max_v = int(faces.max()) + 1
    parent = np.arange(max_v, dtype=np.int32)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for tri in faces:
        r0, r1, r2 = find(int(tri[0])), find(int(tri[1])), find(int(tri[2]))
        if r1 != r0:
            parent[r1] = r0
        if r2 != r0:
            parent[r2] = r0

    roots = {}
    comp = np.empty(len(faces), dtype=np.int32)
    for idx, tri in enumerate(faces):
        r = find(int(tri[0]))
        cid = roots.get(r)
        if cid is None:
            cid = len(roots)
            roots[r] = cid
        comp[idx] = cid
    return comp


def _nonadjacent_candidates(i, lo, hi, faces):
    candidates = np.flatnonzero(
        (lo[0, i + 1 :] <= hi[0, i])
        & (hi[0, i + 1 :] >= lo[0, i])
        & (lo[1, i + 1 :] <= hi[1, i])
        & (hi[1, i + 1 :] >= lo[1, i])
        & (lo[2, i + 1 :] <= hi[2, i])
        & (hi[2, i + 1 :] >= lo[2, i])
    ) + (i + 1)
    if not len(candidates):
        return candidates
    v0, v1, v2 = faces[i]
    other = faces[candidates]
    shared = (other == v0).any(1) | (other == v1).any(1) | (other == v2).any(1)
    return candidates[~shared]


def _append_self_example(bucket, example, max_examples=16):
    bucket["count"] += 1
    if len(bucket["examples"]) < max_examples:
        bucket["examples"].append(example)


def init_self_contact():
    return {
        "initial_mask": {"count": 0, "examples": []},
        "uncertain_initial_separations": {"count": 0, "examples": []},
        "strict_sampled_intersections": {"count": 0, "examples": []},
        "conservative_swept_candidates": {"count": 0, "examples": []},
    }


def screen_initial_mask(tris, faces, component_ids, frame, stats, limit, self_contact):
    """Identify nonadjacent triangle pairs already overlapping at the initial frame."""
    lo, hi = _bounds(tris, tris)
    lo -= 2
    hi += 2
    mask = set()
    n = len(tris)
    for i in range(n - 1):
        ids = _nonadjacent_candidates(i, lo, hi, faces)
        stats["box_tests"] += n - 1 - i
        if stats["box_tests"] > 500_000_000:
            raise ValueError("box_budget")
        if not len(ids):
            continue
        if len(ids) > 8192:
            raise ValueError("batch_budget")
        a = np.broadcast_to(np.stack((tris[i], tris[i])), (len(ids), 2, 3, 3))
        b = np.stack((tris[ids], tris[ids]), 1)
        hits = _static_overlap(a, b, stats, limit)
        for j in ids[hits].tolist():
            mask.add((i, j))
            _append_self_example(
                self_contact["initial_mask"],
                dict(
                    component_a=int(component_ids[i]),
                    component_b=int(component_ids[j]),
                    face_a=i,
                    face_b=j,
                    frame=frame,
                    interval=frame,
                ),
            )
    return mask


def _advance_initial_contacts(tris, components, frame, stats, limit, report, active):
    """Retire only initial contacts with a padded separation witness at this sample."""
    if stats["pair_tests"] + len(active) > limit:
        raise ValueError("pair_budget")
    pairs = sorted(active)
    for start in range(0, len(pairs), 8192):
        batch = pairs[start : start + 8192]
        left, right = np.asarray(batch, dtype=np.int32).T
        a, b = (tris[ids, None, :, :] for ids in (left, right))
        possible = _possible_overlap(a, b, stats, limit)
        # Parallel faces can also separate within their shared plane.
        for tri in (a, b):
            if not possible.any():
                break
            edges = np.diff(tri[:, 0, [0, 1, 2, 0]].astype(float), axis=1)
            normal = np.cross(edges[:, 0], edges[:, 1])
            for edge in range(3):
                possible &= ~_separated(a, b, np.cross(normal, edges[:, edge]), 0)
        for (i, j), unresolved in zip(batch, possible):
            if not unresolved:
                active.remove((i, j))
            elif not _exact_tri_tri_overlap(tris[i], tris[j]):
                # Exact grid disjointness alone cannot defeat the rounding margin.
                _append_self_example(
                    report["uncertain_initial_separations"],
                    dict(
                        component_a=int(components[i]),
                        component_b=int(components[j]),
                        face_a=i,
                        face_b=j,
                        frame=frame,
                        interval=frame - 1,
                    ),
                )


def screen_self_contact(first_tris, last_tris, faces, component_ids, frame, stats, limit, self_contact, initial_mask):
    """Screen nonadjacent triangle pairs for new strict sampled and conservative swept contacts."""
    lo, hi = _bounds(first_tris, last_tris)
    lo -= 2
    hi += 2
    n = len(first_tris)
    for i in range(n - 1):
        ids = _nonadjacent_candidates(i, lo, hi, faces)
        stats["box_tests"] += n - 1 - i
        if stats["box_tests"] > 500_000_000:
            raise ValueError("box_budget")
        if not len(ids):
            continue
        if initial_mask:
            ids = np.array([j for j in ids.tolist() if (i, j) not in initial_mask], dtype=np.int32)
            if not len(ids):
                continue
        if len(ids) > 8192:
            raise ValueError("batch_budget")
        # Check strict sampled intersection at the end frame of this interval.
        sa = np.broadcast_to(np.stack((last_tris[i], last_tris[i])), (len(ids), 2, 3, 3))
        sb = np.stack((last_tris[ids], last_tris[ids]), 1)
        strict_mask = _static_overlap(sa, sb, stats, limit)
        for j in ids[strict_mask].tolist():
            _append_self_example(
                self_contact["strict_sampled_intersections"],
                dict(
                    component_a=int(component_ids[i]),
                    component_b=int(component_ids[j]),
                    face_a=i,
                    face_b=j,
                    frame=frame + 1,
                    interval=frame,
                ),
            )
        rem = ids[~strict_mask]
        if not len(rem):
            continue
        a = np.broadcast_to(np.stack((first_tris[i], last_tris[i])), (len(rem), 2, 3, 3))
        b = np.stack((first_tris[rem], last_tris[rem]), 1)
        hits = _visit(a, b, rem, stats, limit)
        for j, cell in hits.items():
            _append_self_example(
                self_contact["conservative_swept_candidates"],
                dict(
                    component_a=int(component_ids[i]),
                    component_b=int(component_ids[j]),
                    face_a=i,
                    face_b=int(j),
                    frame=frame,
                    interval=frame,
                    window=[cell / 4096, (cell + 1) / 4096],
                ),
            )

    # The outgoing interval still belongs to the initial episode. Re-arm
    # subsequent intervals only after classifying its final sample.
    if initial_mask:
        _advance_initial_contacts(last_tris, component_ids, frame + 1, stats, limit, self_contact, initial_mask)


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
    include_self = bool(request.get("include_self_contact", False))
    self_contact = init_self_contact() if include_self else None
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
        initial_mask = set()
        component_ids = None
        faces = None
        with bpy.context.temp_override(scene=scene, view_layer=layer):
            for frame in range(request["frame_start"], request["frame_end"] + 1):
                scene.frame_set(frame)
                current = sample(objects, bpy.context.evaluated_depsgraph_get(), topology, layer)
                if bpy.app.autoexec_fail:
                    raise ValueError("blocked_driver")
                if include_self and previous is None:
                    faces = topology[request["object_name"]].reshape(-1, 3)
                    component_ids = compute_components(faces)
                    initial_mask = screen_initial_mask(
                        current[0],
                        faces,
                        component_ids,
                        frame,
                        stats,
                        request["max_tests"],
                        self_contact,
                    )
                if previous is not None:
                    screen(previous, current, frame - 1, request["colliders"], stats, request["max_tests"])
                    if include_self:
                        screen_self_contact(
                            previous[0],
                            current[0],
                            faces,
                            component_ids,
                            frame - 1,
                            stats,
                            request["max_tests"],
                            self_contact,
                            initial_mask,
                        )
                    stats["intervals_checked"] += 1
                previous = current
    except ValueError as exc:
        result = dict(stats, status="incomplete", reason=str(exc))
        if request.get("include_self_contact", False):
            result["self_contact"] = self_contact or init_self_contact()
        return result
    has_potential = bool(stats["potential_pairs"])
    if self_contact is not None:
        has_potential = has_potential or bool(
            self_contact["strict_sampled_intersections"]["count"]
            or self_contact["conservative_swept_candidates"]["count"]
            or self_contact["uncertain_initial_separations"]["count"]
        )
    result = dict(stats, status="potential" if has_potential else "clear")
    if self_contact is not None:
        result["self_contact"] = self_contact
    return result


if __name__ == "__main__":
    root = Path(sys.argv[-1])
    (root / "response.json").write_text(json.dumps(audit(json.loads((root / "request.json").read_text()))))
