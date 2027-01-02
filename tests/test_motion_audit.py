"""Synthetic, grid-exact motion witnesses and contract tests for motion screening."""

import hashlib
import json
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from dcc_mcp_blender import _motion_audit, _motion_worker
from dcc_mcp_blender._motion_worker import GRID, screen


def triangle(z=0):
    return np.array([[[-4, -4, z - 1], [4, -4, z + 1], [0, 4, z]]], dtype=np.int64) * (1 << 24)


def check(first, last, limit=100):
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    screen(first, last, 5, ["plane"], stats, limit)
    return stats


def _make_fake_cache(
    is_baked=True,
    use_disk_cache=False,
    use_external=False,
    is_outdated=False,
    frame_start=1,
    frame_end=10,
):
    return SimpleNamespace(
        is_baked=is_baked,
        use_disk_cache=use_disk_cache,
        use_external=use_external,
        is_outdated=is_outdated,
        frame_start=frame_start,
        frame_end=frame_end,
    )


def _make_fake_obj(name, obj_type="MESH", visible=True, modifiers=()):
    return SimpleNamespace(
        name=name,
        type=obj_type,
        modifiers=list(modifiers),
        visible_get=lambda view_layer=None: visible,
    )


def _install_fake_bpy(
    monkeypatch,
    objects,
    *,
    filepath="",
    is_dirty=False,
    libraries=(),
    rigidbody_world=None,
    write_library=None,
):
    class _FakeScene:
        def __init__(self):
            self.name = "Scene"
            self.rigidbody_world = rigidbody_world
            self.view_layers = {"ViewLayer": layer}

    layer = SimpleNamespace(name="ViewLayer", objects={obj.name: obj for obj in objects})
    scene = _FakeScene()
    writer = write_library or (lambda path, *_args, **_kw: Path(path).write_bytes(b"blend"))
    bpy = SimpleNamespace(
        app=SimpleNamespace(binary_path="blender", autoexec_fail=False),
        context=SimpleNamespace(
            scene=scene,
            view_layer=layer,
            temp_override=lambda **_kw: nullcontext(),
            evaluated_depsgraph_get=lambda: None,
        ),
        data=SimpleNamespace(
            libraries=type("Libs", (list,), {"write": staticmethod(writer)})(libraries),
            filepath=filepath,
            is_dirty=is_dirty,
            scenes={"Scene": scene},
        ),
    )
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    return bpy


def _mock_worker(monkeypatch, payload=None, side_effect=None):
    calls = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        if side_effect is not None:
            raise side_effect
        scratch = Path(cmd[-1])
        if payload is not None:
            (scratch / "response.json").write_text(json.dumps(payload))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(_motion_audit.subprocess, "run", fake_run)
    return calls


def test_moving_collider_crosses_between_clear_endpoints():
    first = [triangle(), triangle(-2)]
    last = [triangle(), triangle(6)]
    for sample in (first, last):
        assert not check(sample, sample)["potential_pairs"]
    result = check(first, last)
    assert result["potential_pairs"] == 1
    lo, hi = result["examples"][0]["window"]
    assert lo <= 0.25 <= hi and hi - lo == 1 / 4096


def test_close_parallel_slide_and_static():
    first = [triangle() + [0, 0, 1 << 18], triangle()]
    last = [first[0] + [0, 1 << 20, 0], triangle()]
    for sample in (first, last):
        result = check(first, sample, 1)
        assert result["pair_tests"] == 1
        assert not result["potential_pairs"]


def test_unresolved_and_budgets():
    coincident = [triangle(), triangle()]
    assert check(coincident, coincident)["potential_pairs"] == 1
    with pytest.raises(ValueError, match="pair_budget"):
        check(coincident, coincident, 1)
    many = [np.repeat(triangle(), 23000, axis=0)] * 2
    with pytest.raises(ValueError, match="box_budget"):
        check(many, many)
    wide = [many[0], triangle()]
    with pytest.raises(ValueError, match="batch_budget"):
        check(wide, wide)


def test_seeded_midpoint_contacts_are_never_clear():
    rng = np.random.default_rng(522)
    for _ in range(20):
        center, delta, other = rng.integers(-(1 << 35), 1 << 35, (3, 1, 3, 3))
        result = check([center - delta, center - other], [center + delta, center + other], 10000)
        assert result["potential_pairs"] == 1


def test_small_panel_against_sloped_barrier():
    # At x=-1/2 the height x/4 is reached at (13-1)/(13+10).
    barrier = triangle() * (GRID // (1 << 26)) // 128
    panel = np.array([[[-1, -1, 0], [1, -1, 0], [0, 1, 0]]], dtype=np.int64) * (GRID // 256)
    hit = check([panel - [0, 0, 13 * (GRID // 1024)], barrier], [panel + [0, 0, 10 * (GRID // 1024)], barrier])
    lo, hi = hit["examples"][0]["window"]
    assert lo <= 12 / 23 <= hi


@pytest.mark.parametrize(
    "args",
    [
        ("Panel", "Barrier", 1, 2, 250000, None),
        ("Panel", [], 1, 2, 250000, None),
        ("Panel", ["Panel"], 1, 2, 250000, None),
        ("Panel", [""], 1, 2, 250000, None),
        ("Panel", ["Barrier"], 1, 49, 250000, None),
        ("Panel", ["Barrier"], 2, 2, 250000, None),
        ("Panel", ["Barrier"], 1, 2, 0, None),
        ("Panel", ["Barrier"], 1, 2, 1000001, None),
        ("Panel", ["Barrier"], 1, 2, True, None),
        ("Panel", ["Barrier"], 1, 2, 250000, "ABC"),
        ("Panel", ["Barrier"], 1, 2, 250000, "A" * 64),
    ],
)
def test_audit_cloth_motion_rejects_invalid_inputs(monkeypatch, args):
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel"), _make_fake_obj("Barrier")])
    res = _motion_audit.audit_cloth_motion(*args)
    assert res["success"] is False


def test_only_fixed_triangulation_can_reach_bake_check(monkeypatch):
    mod = SimpleNamespace(name="Tri", type="TRIANGULATE", quad_method="FIXED", ngon_method="CLIP")
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", modifiers=[mod]), _make_fake_obj("Barrier")])
    run = _motion_audit.audit_cloth_motion
    result = run("Panel", ["Barrier"], 1, 2, expected_saved_sha256="0" * 64)
    assert result["context"]["reason"] == "embedded_bake_required"
    mod.quad_method = "BEAUTY"
    assert run("Panel", ["Barrier"], 1, 2)["context"]["reason"] == "unsupported_modifier"


def test_audit_cloth_motion_preflight_guards(monkeypatch):
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel")])
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["success"] is False

    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", obj_type="CAMERA"), _make_fake_obj("Barrier")])
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["success"] is False

    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", visible=False), _make_fake_obj("Barrier")])
    hidden = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]
    assert hidden["status"] == "incomplete" and not hidden["passed"] and hidden["reason"] == "hidden_object"

    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel"), _make_fake_obj("Barrier")], libraries=["lib.blend"])
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]["reason"] == "unsupported_scene"

    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel"), _make_fake_obj("Barrier")], rigidbody_world=object())
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]["reason"] == "unsupported_scene"

    displace = SimpleNamespace(name="Disp", type="DISPLACE")
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", modifiers=[displace]), _make_fake_obj("Barrier")])
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]["reason"] == "unsupported_modifier"

    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel"), _make_fake_obj("Barrier")])
    non_cloth = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2, expected_saved_sha256="0" * 64)["context"]
    assert non_cloth["status"] == "incomplete" and non_cloth["reason"] == "embedded_bake_required"

    bad_cloth = SimpleNamespace(name="Cloth", type="CLOTH", point_cache=_make_fake_cache(is_baked=False))
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", modifiers=[bad_cloth]), _make_fake_obj("Barrier")])
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]["reason"] == "embedded_bake_required"


def test_audit_cloth_motion_saved_file_requires_explicit_digest(monkeypatch, tmp_path):
    blend = tmp_path / "cloth.blend"
    blend.write_bytes(b"fake-blend-data")
    digest = hashlib.sha256(blend.read_bytes()).hexdigest()
    cloth = SimpleNamespace(name="Cloth", type="CLOTH", point_cache=_make_fake_cache())

    _install_fake_bpy(
        monkeypatch,
        [_make_fake_obj("Panel", modifiers=[cloth]), _make_fake_obj("Barrier")],
        filepath="",
        is_dirty=False,
    )
    assert _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]["reason"] == "saved_scene_required"

    _install_fake_bpy(
        monkeypatch,
        [_make_fake_obj("Panel", modifiers=[cloth]), _make_fake_obj("Barrier")],
        filepath=str(blend),
        is_dirty=False,
    )
    calls = _mock_worker(monkeypatch, payload={"status": "clear", "pair_tests": 1})
    default = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]
    assert default["status"] == "incomplete" and not default["passed"]
    assert default["reason"] == "saved_scene_required"
    assert not calls

    mismatch = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2, expected_saved_sha256="0" * 64)["context"]
    assert mismatch["status"] == "incomplete" and mismatch["reason"] == "saved_digest_mismatch"
    assert not calls

    ok = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2, expected_saved_sha256=digest)["context"]
    assert ok["status"] == "clear" and ok["complete"] and ok["passed"]
    assert ok["scope"] == "saved_file" and ok["saved_sha256"] == digest and ok["live_dirty"] is False
    assert ok["mutation_applied"] is False and len(calls) == 1


def test_audit_cloth_motion_worker_failures_fail_closed(monkeypatch):
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel"), _make_fake_obj("Barrier")])

    _mock_worker(monkeypatch, side_effect=subprocess.TimeoutExpired(cmd="blender", timeout=20))
    timeout = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]
    assert timeout["status"] == "incomplete" and not timeout["passed"] and timeout["reason"] == "worker_timeout"

    _mock_worker(monkeypatch, side_effect=subprocess.CalledProcessError(returncode=1, cmd="blender"))
    crashed = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]
    assert crashed["status"] == "incomplete" and not crashed["passed"] and crashed["reason"] == "snapshot_failed"

    _mock_worker(monkeypatch, payload=None)
    missing = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2)["context"]
    assert missing["status"] == "incomplete" and not missing["passed"] and missing["reason"] == "snapshot_failed"


def test_worker_sample_rejects_hidden_or_unevaluated_objects():
    hidden_obj = SimpleNamespace(
        name="Panel",
        visible_get=lambda view_layer=None: False,
        evaluated_get=lambda _graph: SimpleNamespace(is_evaluated=True),
    )
    with pytest.raises(ValueError, match="hidden_object"):
        _motion_worker.sample([hidden_obj], None, {}, layer=object())

    uneval_obj = SimpleNamespace(
        name="Panel",
        visible_get=lambda view_layer=None: True,
        evaluated_get=lambda _graph: SimpleNamespace(is_evaluated=False),
    )
    with pytest.raises(ValueError, match="snapshot_not_evaluated"):
        _motion_worker.sample([uneval_obj], None, {}, layer=object())


def test_worker_audit_rechecks_object_type_visibility_and_modifier_allowlist(monkeypatch):
    base_request = {
        "scene": "Scene",
        "layer": "ViewLayer",
        "object_name": "Panel",
        "colliders": ["Barrier"],
        "frame_start": 1,
        "frame_end": 2,
        "max_tests": 100,
        "bakes": [],
    }
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", obj_type="CAMERA"), _make_fake_obj("Barrier")])
    assert _motion_worker.audit(base_request)["reason"] == "unsupported_object"

    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", visible=False), _make_fake_obj("Barrier")])
    assert _motion_worker.audit(base_request)["reason"] == "hidden_object"

    displace = SimpleNamespace(name="Disp", type="DISPLACE")
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", modifiers=[displace]), _make_fake_obj("Barrier")])
    assert _motion_worker.audit(base_request)["reason"] == "unsupported_modifier"


def test_self_contact_rejects_non_bool_flag(monkeypatch):
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel"), _make_fake_obj("Barrier")])
    res = _motion_audit.audit_cloth_motion("Panel", ["Barrier"], 1, 2, include_self_contact="yes")
    assert res["success"] is False


def test_self_contact_fixed_overlapping_strip_pair_uses_initial_mask():
    # Two disconnected triangles overlapping at frame_start and staying fixed.
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32)
    comps = _motion_worker.compute_components(faces)
    assert comps.tolist() == [0, 1]
    tris = np.concatenate([triangle(0), triangle(0)], axis=0)
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    sc = _motion_worker.init_self_contact()
    mask = _motion_worker.screen_initial_mask(tris, faces, comps, 1, stats, 1000, sc)
    assert mask == {(0, 1)}
    assert sc["initial_mask"]["count"] == 1
    assert sc["initial_mask"]["examples"][0] == {
        "component_a": 0,
        "component_b": 1,
        "face_a": 0,
        "face_b": 1,
        "frame": 1,
        "interval": 1,
    }
    _motion_worker.screen_self_contact(tris, tris, faces, comps, 1, stats, 1000, sc, mask)
    assert sc["strict_sampled_intersections"]["count"] == 0
    assert sc["conservative_swept_candidates"]["count"] == 0


def test_self_contact_new_crossing_between_clear_endpoints():
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32)
    comps = _motion_worker.compute_components(faces)
    first = np.concatenate([triangle(0), triangle(-2)], axis=0)
    last = np.concatenate([triangle(0), triangle(6)], axis=0)
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    sc = _motion_worker.init_self_contact()
    mask = _motion_worker.screen_initial_mask(first, faces, comps, 5, stats, 1000, sc)
    assert not mask
    _motion_worker.screen_self_contact(first, last, faces, comps, 5, stats, 1000, sc, mask)
    assert sc["initial_mask"]["count"] == 0
    assert sc["strict_sampled_intersections"]["count"] == 0
    assert sc["conservative_swept_candidates"]["count"] == 1
    ex = sc["conservative_swept_candidates"]["examples"][0]
    assert ex["component_a"] == 0 and ex["component_b"] == 1
    assert ex["face_a"] == 0 and ex["face_b"] == 1
    assert ex["interval"] == 5 and ex["frame"] == 5
    lo, hi = ex["window"]
    assert lo <= 0.25 <= hi and hi - lo == 1 / 4096


def test_self_contact_excludes_shared_vertex_triangles():
    # Two triangles sharing vertex 0 must be excluded from self-contact screening.
    faces = np.array([[0, 1, 2], [0, 3, 4]], dtype=np.int32)
    comps = _motion_worker.compute_components(faces)
    assert comps.tolist() == [0, 0]
    tris = np.concatenate([triangle(0), triangle(0)], axis=0)
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    sc = _motion_worker.init_self_contact()
    mask = _motion_worker.screen_initial_mask(tris, faces, comps, 1, stats, 1000, sc)
    assert not mask
    _motion_worker.screen_self_contact(tris, tris, faces, comps, 1, stats, 1000, sc, mask)
    assert sc["initial_mask"]["count"] == 0
    assert sc["strict_sampled_intersections"]["count"] == 0
    assert sc["conservative_swept_candidates"]["count"] == 0
    assert stats["pair_tests"] == 0


def test_self_contact_budget_exhaustion_is_incomplete():
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32)
    comps = _motion_worker.compute_components(faces)
    first = np.concatenate([triangle(0), triangle(-2)], axis=0)
    last = np.concatenate([triangle(0), triangle(6)], axis=0)
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    sc = _motion_worker.init_self_contact()
    with pytest.raises(ValueError, match="pair_budget"):
        _motion_worker.screen_self_contact(first, last, faces, comps, 5, stats, 1, sc, set())


def test_self_contact_coplanar_disjoint_not_masked_and_later_overlap_reported():
    # Coplanar triangles with overlapping bounding boxes separated by x + y = 2.5.
    tri_a = np.array([[[0, 0, 0], [2, 0, 0], [0, 2, 0]]], dtype=np.int64) * _motion_worker.GRID
    tri_b_disjoint = np.rint(
        np.array([[[1.5, 1.5, 0], [3.0, 1.5, 0], [1.5, 3.0, 0]]], dtype=float) * _motion_worker.GRID
    ).astype(np.int64)
    tri_b_overlap = np.rint(
        np.array([[[0.5, 0.5, 0], [2.0, 0.5, 0], [0.5, 2.0, 0]]], dtype=float) * _motion_worker.GRID
    ).astype(np.int64)
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32)
    comps = _motion_worker.compute_components(faces)
    first = np.concatenate([tri_a, tri_b_disjoint], axis=0)
    last = np.concatenate([tri_a, tri_b_overlap], axis=0)
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    sc = _motion_worker.init_self_contact()
    mask = _motion_worker.screen_initial_mask(first, faces, comps, 1, stats, 1000, sc)
    assert not mask
    assert sc["initial_mask"]["count"] == 0
    _motion_worker.screen_self_contact(first, last, faces, comps, 1, stats, 1000, sc, mask)
    assert sc["strict_sampled_intersections"]["count"] == 1
    assert sc["strict_sampled_intersections"]["examples"][0]["frame"] == 2


def test_worker_audit_early_error_preserves_self_contact(monkeypatch):
    request = {
        "scene": "Scene",
        "layer": "ViewLayer",
        "object_name": "Panel",
        "colliders": ["Barrier"],
        "frame_start": 1,
        "frame_end": 2,
        "max_tests": 100,
        "bakes": [],
        "include_self_contact": True,
    }
    _install_fake_bpy(monkeypatch, [_make_fake_obj("Panel", visible=False), _make_fake_obj("Barrier")])
    res = _motion_worker.audit(request)
    assert res["status"] == "incomplete"
    assert res["reason"] == "hidden_object"
    assert res["self_contact"] == _motion_worker.init_self_contact()


def _contact_episode(samples, start=9, limit=1000):
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int32)
    components = _motion_worker.compute_components(faces)
    stats = dict(pair_tests=0, box_tests=0, potential_pairs=0, examples=[])
    result = _motion_worker.init_self_contact()
    masked = _motion_worker.screen_initial_mask(samples[0], faces, components, start, stats, limit, result)
    for frame, (first, last) in enumerate(zip(samples, samples[1:]), start):
        _motion_worker.screen_self_contact(first, last, faces, components, frame, stats, limit, result, masked)
    return result


def test_initial_contact_rearms_after_a_proven_gap():
    first = np.concatenate([triangle(), triangle()])
    separated = np.concatenate([triangle(), triangle(2)])
    whole = _contact_episode([first, separated, first])
    suffix = _contact_episode([separated, first], start=10)
    assert whole["initial_mask"]["count"] == 1
    assert whole["strict_sampled_intersections"] == suffix["strict_sampled_intersections"]
    (hit,) = whole["strict_sampled_intersections"]["examples"]
    assert (hit["frame"], hit["interval"], hit["face_a"], hit["face_b"]) == (11, 10, 0, 1)
    assert whole["conservative_swept_candidates"]["count"] == 0


def test_initial_contact_does_not_rearm_for_rounding_uncertainty():
    first = np.concatenate([triangle(), triangle()])
    uncertain = first.copy()
    uncertain[1, :, 2] += 1
    result = _contact_episode([first, uncertain, first])
    assert result["strict_sampled_intersections"]["count"] == 0
    assert result["uncertain_initial_separations"]["count"] >= 1


def test_initial_contact_separation_respects_pair_budget():
    first = np.concatenate([triangle(), triangle()])
    separated = np.concatenate([triangle(), triangle(2)])
    with pytest.raises(ValueError, match="pair_budget"):
        _contact_episode([first, separated], limit=1)
