"""Double-based tests for reference-driven modeling state and quality checks."""

from __future__ import annotations

import struct
import zlib
from types import SimpleNamespace

import pytest

from dcc_mcp_blender import _modeling_quality as quality
from tests.conftest import load_and_call
from tests.test_skills_asset_pipeline import _FakeObject, _make_bpy


def _mesh(name="Hero", dimensions=(2.0, 1.0, 3.0), location=(0.0, 0.0, 0.0)):
    half = [value / 2.0 for value in dimensions]
    corners = [
        (
            location[0] + sx * half[0],
            location[1] + sy * half[1],
            location[2] + sz * half[2],
        )
        for sx in (-1, 1)
        for sy in (-1, 1)
        for sz in (-1, 1)
    ]
    obj = _FakeObject(name=name, materials=[SimpleNamespace(name="BodyMat")], uv_layers=1)
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.location = location
    obj.scale = (1.0, 1.0, 1.0)
    obj.bound_box = corners
    obj.data.is_editmode = False
    return obj


def _bmesh_stub():
    return SimpleNamespace(
        new=lambda: SimpleNamespace(
            from_mesh=lambda data: None,
            edges=[SimpleNamespace(is_manifold=True)],
            free=lambda: None,
        )
    )


def _reference(dimensions=(2.0, 1.0, 3.0), center=(0.0, 0.0, 0.0)):
    half = [value / 2.0 for value in dimensions]
    return {
        "center": list(center),
        "bounds": {
            "min": [center[axis] - half[axis] for axis in range(3)],
            "max": [center[axis] + half[axis] for axis in range(3)],
        },
    }


def _captures(resolution=(1920, 1080)):
    return [
        {
            "view": view,
            "width": resolution[0],
            "height": resolution[1],
            "target": "active_viewport",
            "integrity": {"status": "ok"},
        }
        for view in quality.REVIEW_VIEWS
    ]


def _valid_state():
    return {
        "schema_name": "dcc-mcp/model-state",
        "schema_version": 1,
        "partial": False,
        "unavailable": [],
        "parts": ["Hero"],
        "hierarchy": ["Hero"],
        "meshes": [
            {
                "name": "Hero",
                "uv_sets": 1,
                "material": "BodyMat",
                "is_non_manifold": False,
                "vertex_count": 8,
                "bounds": {"min": [-1.0, -0.5, -1.5], "max": [1.0, 0.5, 1.5]},
            }
        ],
        "objects": [{"name": "Hero", "transform": {}, "euler": [0.0, 0.0, 0.0]}],
    }


def _png_bytes(width=2, height=2):
    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x80\x80\x80" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


class TestReferenceFitReport:
    def test_complete_reference_and_view_evidence_passes(self):
        object_names = ["Hero"]
        bpy = _make_bpy(_mesh())
        import sys
        from unittest.mock import patch

        with patch.dict(sys.modules, {"bmesh": _bmesh_stub()}):
            result = load_and_call(
                "blender-validation/scripts/evaluate_reference_fit.py",
                bpy,
                object_names=object_names,
                spec={
                    "checks": ["parts", "hierarchy", "materials", "uv_coverage", "non_manifold", "euler"],
                    "required_parts": ["Hero"],
                    "required_hierarchy": ["Hero"],
                    "required_materials": ["BodyMat"],
                },
                reference=_reference(),
                captures=_captures(),
            )

        assert result["success"] is True
        assert result["context"]["status"] == "pass"
        assert result["context"]["passed"] is True
        assert result["context"]["evaluation"]["alignment"]["status"] == "pass"
        assert result["context"]["evaluation"]["views"]["status"] == "pass"

    def test_missing_view_evidence_reports_unknown_not_pass(self):
        bpy = _make_bpy(_mesh())
        import sys
        from unittest.mock import patch

        with patch.dict(sys.modules, {"bmesh": _bmesh_stub()}):
            result = load_and_call(
                "blender-validation/scripts/evaluate_reference_fit.py",
                bpy,
                reference=_reference(),
            )

        assert result["success"] is True
        assert result["context"]["status"] == "unknown"
        assert result["context"]["passed"] is False
        assert result["context"]["evaluation"]["views"]["status"] == "unknown"

    def test_shape_mismatch_fails_without_mutating_scene(self):
        obj = _mesh(dimensions=(2.0, 1.0, 3.0))
        bpy = _make_bpy(obj)
        import sys
        from unittest.mock import patch

        with patch.dict(sys.modules, {"bmesh": _bmesh_stub()}):
            result = load_and_call(
                "blender-validation/scripts/evaluate_reference_fit.py",
                bpy,
                reference=_reference(dimensions=(2.5, 1.0, 3.0)),
                tolerance=0.01,
                captures=_captures(),
            )

        assert result["success"] is True
        assert result["context"]["status"] == "fail"
        assert result["context"]["evaluation"]["alignment"]["bounds"]["views"]["front"]["status"] == "fail"
        assert obj.name == "Hero"
        assert tuple(obj.location) == (0.0, 0.0, 0.0)

    def test_landmark_alignment_uses_named_object_origins(self):
        bpy = _make_bpy(_mesh(name="Hero"))
        import sys
        from unittest.mock import patch

        with patch.dict(sys.modules, {"bmesh": _bmesh_stub()}):
            result = load_and_call(
                "blender-validation/scripts/evaluate_reference_fit.py",
                bpy,
                reference=_reference(),
                reference_points=[[0.0, 0.0, 0.0]],
                landmark_names=["Hero"],
                captures=_captures(),
            )

        assert result["success"] is True
        assert result["context"]["evaluation"]["alignment"]["points"]["status"] == "pass"
        assert result["context"]["status"] == "pass"

    def test_partial_model_state_cannot_pass(self):
        partial = _valid_state()
        partial["partial"] = True
        evaluation = quality.evaluate_model_quality(
            partial,
            {"checks": ["parts"]},
            alignment={"status": "pass"},
        )

        assert evaluation["status"] == "unknown"
        assert evaluation["passed"] is False
        assert all(check["status"] == "unknown" for check in evaluation["checks"])

    def test_spec_failure_and_missing_evidence_stay_observable(self):
        state = _valid_state()
        state["meshes"][0]["uv_sets"] = 0
        evaluation = quality.evaluate_model_quality(
            state,
            {"checks": ["uv_coverage"], "min_uv_coverage": 1.0},
            alignment={"status": "unknown"},
        )

        assert evaluation["status"] == "fail"
        assert any(failure["check"] == "uv_coverage" for failure in evaluation["failures"])
        assert evaluation["alignment"]["status"] == "unknown"

    def test_invalid_reference_input_returns_error(self):
        bpy = _make_bpy(_mesh())

        result = load_and_call(
            "blender-validation/scripts/evaluate_reference_fit.py",
            bpy,
            tolerance=-1.0,
        )

        assert result["success"] is False
        assert "Invalid reference-fit input" in result["message"]

    def test_missing_scope_object_returns_error(self):
        bpy = _make_bpy(_mesh())

        result = load_and_call(
            "blender-validation/scripts/evaluate_reference_fit.py",
            bpy,
            object_names=["Missing"],
        )

        assert result["success"] is False
        assert result["error"] == "modeling_scope_missing"


class TestFixedViewEvidence:
    def test_all_four_views_pass_with_complete_captures(self):
        result = load_and_call(
            "blender-validation/scripts/evaluate_fixed_view_evidence.py",
            captures=_captures(),
        )

        assert result["success"] is True
        assert result["context"]["status"] == "pass"
        assert result["context"]["passed"] is True

    def test_missing_capture_is_unknown(self):
        result = load_and_call(
            "blender-validation/scripts/evaluate_fixed_view_evidence.py",
            captures=_captures()[:2],
        )

        assert result["success"] is True
        assert result["context"]["status"] == "unknown"
        assert any(item["check"] == "missing" for item in result["context"]["evidence"]["failures"])

    def test_blank_or_wrong_resolution_fails(self):
        captures = _captures((800, 600))
        captures[0]["blank"] = True

        result = load_and_call(
            "blender-validation/scripts/evaluate_fixed_view_evidence.py",
            captures=captures,
            resolution=[1920, 1080],
        )

        assert result["context"]["status"] == "fail"
        codes = {(item["view"], item["check"]) for item in result["context"]["evidence"]["failures"]}
        assert ("front", "blank") in codes
        assert ("front", "resolution") in codes

    def test_image_integrity_checks_complete_png(self, tmp_path):
        valid = tmp_path / "view.png"
        valid.write_bytes(_png_bytes())
        truncated = tmp_path / "broken.png"
        truncated.write_bytes(_png_bytes()[:-8])

        ok = load_and_call(
            "blender-validation/scripts/inspect_image_integrity.py",
            image_path=str(valid),
        )
        bad = load_and_call(
            "blender-validation/scripts/inspect_image_integrity.py",
            image_path=str(truncated),
        )

        assert ok["success"] is True
        assert ok["context"]["integrity"]["status"] == "ok"
        assert bad["success"] is False

    def test_image_integrity_rejects_url_path(self):
        result = load_and_call(
            "blender-validation/scripts/inspect_image_integrity.py",
            image_path="https://example.com/view.png",
        )

        assert result["success"] is False

    def test_missing_target_and_integrity_report_unknown_not_pass(self):
        captures = _captures()
        del captures[0]["target"]
        del captures[1]["integrity"]

        result = load_and_call(
            "blender-validation/scripts/evaluate_fixed_view_evidence.py",
            captures=captures,
        )

        assert result["success"] is True
        assert result["context"]["status"] == "unknown"
        checks = {item["view"]: item["status"] for item in result["context"]["evidence"]["checks"]}
        assert checks["front"] == "unknown"
        assert checks["side"] == "unknown"
        codes = {(item["view"], item["check"]) for item in result["context"]["evidence"]["failures"]}
        assert ("front", "target") in codes
        assert ("side", "integrity") in codes

    def test_invalid_target_and_integrity_still_fail(self):
        captures = _captures()
        captures[0]["target"] = "wrong_viewport"
        captures[1]["integrity"] = {"status": "broken"}

        result = load_and_call(
            "blender-validation/scripts/evaluate_fixed_view_evidence.py",
            captures=captures,
        )

        assert result["context"]["status"] == "fail"
        codes = {(item["view"], item["check"]) for item in result["context"]["evidence"]["failures"]}
        assert ("front", "target") in codes
        assert ("side", "integrity") in codes

    def test_image_integrity_rejects_fifo_without_blocking(self, tmp_path):
        fifo = tmp_path / "pipe.png"
        import os

        if hasattr(os, "mkfifo"):
            os.mkfifo(fifo)
            result = load_and_call(
                "blender-validation/scripts/inspect_image_integrity.py",
                image_path=str(fifo),
            )
            assert result["success"] is False

    def test_nonblocking_read_still_verifies_complete_png(self, tmp_path):
        valid = tmp_path / "view.png"
        valid.write_bytes(_png_bytes())
        result = load_and_call(
            "blender-validation/scripts/inspect_image_integrity.py",
            image_path=str(valid),
        )
        assert result["success"] is True
        assert result["context"]["integrity"]["status"] == "ok"

    @pytest.mark.parametrize("image_path", ["//host/share/view.png", "\\\\host\\share\\view.png"])
    def test_image_integrity_rejects_unc_paths(self, image_path):
        result = load_and_call(
            "blender-validation/scripts/inspect_image_integrity.py",
            image_path=image_path,
        )
        assert result["success"] is False
        assert result["message"] == "Unsafe image path"


class TestStrictSpecValidation:
    def test_misspelled_spec_key_is_rejected(self):
        state = _valid_state()
        with pytest.raises(ValueError, match="unsupported keys"):
            quality.evaluate_model_quality(state, {"checks": ["parts"], "required_part": ["Hero"]})

    def test_offset_and_three_quarter_extent_are_translation_invariant(self):
        original = _reference()
        translated_bounds = {
            "min": [original["bounds"]["min"][axis] + 5.0 for axis in range(3)],
            "max": [original["bounds"]["max"][axis] + 5.0 for axis in range(3)],
        }
        reference = {"center": [5.0, 5.0, 5.0], "bounds": translated_bounds}
        alignment = quality.evaluate_reference_alignment(_valid_state(), reference=reference, tolerance=0.01)
        assert alignment["bounds"]["offset"] == [-5.0, -5.0, -5.0]
        assert all(item["status"] == "pass" for item in alignment["bounds"]["views"].values())
        assert alignment["bounds"]["views"]["three_quarter"]["absolute_error"] == 0.0

    def test_fail_is_not_overwritten_by_missing_evidence(self):
        alignment = quality.evaluate_reference_alignment(
            _valid_state(),
            reference={
                "center": [10.0, 0.0, 0.0],
                "bounds": {"min": [9.0, -0.5, -1.5], "max": [11.0, 0.5, 1.5]},
                "width": 2.0,
                "height": 1.0,
            },
            tolerance=0.01,
        )
        assert alignment["status"] == "fail"
        assert alignment["bounds"]["center_status"] == "fail"
        assert all(item["status"] == "pass" for item in alignment["bounds"]["views"].values())

    def test_explicit_spec_view_evidence_is_preserved(self):
        bpy = _make_bpy(_mesh())
        import sys
        from unittest.mock import patch

        explicit = {
            "captures": [
                {
                    "view": view,
                    "width": 1920,
                    "height": 1080,
                    "target": "active_viewport",
                    "integrity": {"status": "ok"},
                }
                for view in quality.REVIEW_VIEWS
            ],
            "resolution": [1920, 1080],
            "views": list(quality.REVIEW_VIEWS),
        }
        spec = {"checks": ["parts"], "required_parts": ["Hero"], "view_evidence": explicit}
        with patch.dict(sys.modules, {"bmesh": _bmesh_stub()}):
            result = load_and_call(
                "blender-validation/scripts/evaluate_reference_fit.py",
                bpy,
                object_names=["Hero"],
                spec=spec,
            )

        assert result["success"] is True
        assert result["context"]["spec"]["view_evidence"] == explicit
        assert result["context"]["evaluation"]["views"]["status"] == "pass"

    def test_null_view_evidence_is_rejected(self):
        with pytest.raises(ValueError, match="view_evidence"):
            quality.evaluate_model_quality(_valid_state(), {"checks": ["parts"], "view_evidence": None})

    def test_invalid_explicit_center_is_rejected(self):
        with pytest.raises(ValueError, match="reference.center"):
            quality.evaluate_reference_alignment(
                _valid_state(),
                reference={"center": [100, 0]},
            )

    def test_omitted_object_names_defaults_to_active_scene(self):
        hero = _mesh(name="Hero")
        other = _mesh(name="HiddenArchive", dimensions=(10.0, 10.0, 10.0))
        bpy = _make_bpy(hero, other, scene_objects=[hero])
        import sys
        from unittest.mock import patch

        with patch.dict(sys.modules, {"bmesh": _bmesh_stub()}):
            result = load_and_call(
                "blender-validation/scripts/evaluate_reference_fit.py",
                bpy,
                reference=_reference(),
            )

        assert result["success"] is True
        assert result["context"]["state"]["parts"] == ["Hero"]

    def test_spec_view_evidence_and_top_level_captures_conflict(self):
        bpy = _make_bpy(_mesh())
        result = load_and_call(
            "blender-validation/scripts/evaluate_reference_fit.py",
            bpy,
            spec={"checks": ["parts"], "view_evidence": {"captures": []}},
            captures=_captures(),
        )
        assert result["success"] is False
        assert result["message"] == "Conflicting view evidence"


class TestReferenceCameraAlignment:
    @pytest.mark.parametrize(
        ("view", "expected_sign"),
        [("front", -1), ("side", 1), ("top", 1), ("three_quarter", 1)],
    )
    def test_fixed_views_place_a_bounded_camera(self, view, expected_sign, monkeypatch):
        from dcc_mcp_blender import _review_camera_ops as ops
        from dcc_mcp_blender._review_camera_ops import _direction

        def _Camera():
            return SimpleNamespace(
                type="CAMERA",
                data=SimpleNamespace(type="PERSP", ortho_scale=0.0, clip_start=0.1, clip_end=1000.0),
                location=(0.0, 0.0, 0.0),
                rotation_euler=(0.0, 0.0, 0.0),
            )

        bpy = _make_bpy(_mesh())
        camera = _Camera()
        camera.name = "DCC_MCP_ReviewCamera"

        import sys
        from unittest.mock import patch

        tracked = []

        class _Vector:
            def __init__(self, values):
                self.values = tuple(float(value) for value in values)

            def __sub__(self, other):
                return _Vector([a - b for a, b in zip(self.values, other.values)])

            def __mul__(self, scalar):
                return _Vector([value * scalar for value in self.values])

            def to_track_quat(self, track, up):
                tracked.append((track, up, self.values))
                return SimpleNamespace(to_euler=lambda: (0.1, 0.2, 0.3))

            def __iter__(self):
                return iter(self.values)

        fake_mathutils = SimpleNamespace(Vector=_Vector)
        bpy.context.scene.objects = [camera]
        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1080
        monkeypatch.setitem(sys.modules, "bpy", bpy)
        with patch.dict(sys.modules, {"bmesh": _bmesh_stub(), "mathutils": fake_mathutils}):
            result = ops.align_reference_view(view=view, center=[0.0, 0.0, 0.0])

        assert result["success"] is True
        assert result["context"]["view"] == view
        assert camera.data.type == "ORTHO"
        assert camera.data.ortho_scale > 0
        direction = _direction(view)
        assert result["context"]["location"] == pytest.approx([component * 10.0 for component in direction])
        assert tracked and tracked[0][0] == "-Z"
        assert tracked[0][2] == pytest.approx([-component for component in direction])
        if view in ("front", "side", "top"):
            axis = {"front": 1, "side": 0, "top": 2}[view]
            assert result["context"]["location"][axis] * expected_sign > 0

    def test_invalid_view_returns_error(self):
        bpy = _make_bpy(_mesh())

        result = load_and_call(
            "blender-validation/scripts/align_reference_view.py",
            bpy,
            view="diagonal",
        )

        assert result["success"] is False

    @pytest.mark.parametrize("sensor_fit", ["AUTO", "HORIZONTAL", "VERTICAL"])
    def test_landscape_ortho_scale_never_crops(self, sensor_fit):
        from dcc_mcp_blender._review_camera_ops import _direction, _ortho_scale

        bounds = {"min": [-2.0, -1.0, -3.0], "max": [2.0, 1.0, 3.0]}
        direction = _direction("front")
        scale = _ortho_scale(bounds, direction, 1920 / 1080, sensor_fit=sensor_fit)
        required_vertical = bounds["max"][2] - bounds["min"][2]
        required_horizontal = bounds["max"][0] - bounds["min"][0]
        if sensor_fit == "VERTICAL":
            assert scale >= required_vertical
            assert scale * (1920 / 1080) >= required_horizontal
        else:
            assert scale >= required_vertical * (1920 / 1080)
            assert scale * (1080 / 1920) >= required_vertical
            assert scale >= required_horizontal

    def test_ortho_scale_uses_target_relative_projection(self):
        from dcc_mcp_blender._review_camera_ops import _direction, _ortho_scale

        bounds = {"min": [-1.0, -0.5, -1.5], "max": [1.0, 0.5, 1.5]}
        direction = _direction("front")
        centered = _ortho_scale(bounds, direction, 16 / 9, target=[0.0, 0.0, 0.0])
        shifted = _ortho_scale(bounds, direction, 16 / 9, target=[10.0, 0.0, 0.0])
        assert shifted > centered

    def test_ortho_scale_accounts_for_camera_shift(self):
        from dcc_mcp_blender._review_camera_ops import _direction, _ortho_scale

        bounds = {"min": [-1.0, -0.5, -1.5], "max": [1.0, 0.5, 1.5]}
        direction = _direction("front")
        plain = _ortho_scale(bounds, direction, 16 / 9)
        shifted = _ortho_scale(bounds, direction, 16 / 9, shift_x=0.25)
        assert shifted >= plain

    def test_unscoped_alignment_ignores_other_scene_objects(self):
        obj = _mesh(name="Hero")
        other = _mesh(name="HiddenArchive", dimensions=(100.0, 100.0, 100.0))
        bpy = _make_bpy(obj, other, scene_objects=[obj])

        def _Camera():
            return SimpleNamespace(
                type="CAMERA",
                data=SimpleNamespace(type="PERSP", ortho_scale=0.0, sensor_fit="AUTO", shift_x=0.0, shift_y=0.0),
                location=(0.0, 0.0, 0.0),
                rotation_euler=(0.0, 0.0, 0.0),
            )

        camera = _Camera()
        camera.name = "DCC_MCP_ReviewCamera"
        bpy.context.scene.objects = [obj, camera]

        class _Vector:
            def __init__(self, values):
                self.values = tuple(float(value) for value in values)

            def to_track_quat(self, track, up):
                return SimpleNamespace(to_euler=lambda: (0.0, 0.0, 0.0))

            def __iter__(self):
                return iter(self.values)

        import sys
        from unittest.mock import patch

        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1080
        with patch.dict(sys.modules, {"bmesh": _bmesh_stub(), "mathutils": SimpleNamespace(Vector=_Vector)}):
            result = load_and_call(
                "blender-validation/scripts/align_reference_view.py",
                bpy,
                view="front",
            )

        assert result["success"] is True
        assert result["context"]["ortho_scale"] < 20.0

    def test_clip_range_too_short_is_rejected(self):
        bpy = _make_bpy(_mesh())
        camera = SimpleNamespace(
            type="CAMERA",
            data=SimpleNamespace(
                type="PERSP",
                ortho_scale=0.0,
                sensor_fit="AUTO",
                shift_x=0.0,
                shift_y=0.0,
                clip_start=0.1,
                clip_end=5.0,
            ),
            location=(0.0, 0.0, 0.0),
            rotation_euler=(0.0, 0.0, 0.0),
        )
        camera.name = "DCC_MCP_ReviewCamera"
        bpy.context.scene.objects = [camera]
        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1080

        result = load_and_call(
            "blender-validation/scripts/align_reference_view.py",
            bpy,
            view="front",
            distance=10.0,
            center=[0.0, 0.0, 0.0],
        )

        assert result["success"] is False
        assert result["message"] == "Camera clipping range too short"

    def test_ortho_scale_projects_all_eight_corners(self):
        from dcc_mcp_blender._review_camera_ops import _direction, _ortho_scale

        bounds = {"min": [-1.0, -1.0, -1.0], "max": [1.0, 1.0, 1.0]}
        direction = _direction("three_quarter")
        scale = _ortho_scale(bounds, direction, 16 / 9, sensor_fit="VERTICAL")
        right, up = __import__("dcc_mcp_blender._review_camera_ops", fromlist=["_camera_basis"])._camera_basis(
            direction
        )
        expected = 0.0
        for x in (-1.0, 1.0):
            for y in (-1.0, 1.0):
                for z in (-1.0, 1.0):
                    expected = max(expected, 2.0 * abs(x * right[0] + y * right[1] + z * right[2]))
                    expected = max(expected, 2.0 * abs(x * up[0] + y * up[1] + z * up[2]))
        assert scale == pytest.approx(expected * 1.25)

    def test_parented_camera_uses_world_matrix_without_double_inverse(self, monkeypatch):
        from dcc_mcp_blender import _review_camera_ops as ops
        from dcc_mcp_blender._review_camera_ops import _direction

        assigned = {}
        parent = SimpleNamespace(
            matrix_world=SimpleNamespace(
                inverted=lambda: (_ for _ in ()).throw(AssertionError("inverted should not be called"))
            )
        )
        camera = SimpleNamespace(
            type="CAMERA",
            data=SimpleNamespace(
                type="PERSP",
                ortho_scale=0.0,
                sensor_fit="AUTO",
                shift_x=0.0,
                shift_y=0.0,
                clip_start=0.1,
                clip_end=1000.0,
            ),
            parent=parent,
            location=(0.0, 0.0, 0.0),
            rotation_euler=(0.0, 0.0, 0.0),
        )
        camera.name = "DCC_MCP_ReviewCamera"
        bpy = _make_bpy(_mesh())
        bpy.context.scene.objects = [camera]
        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1080

        import sys
        from unittest.mock import patch

        class _TrackingMatrix:
            def to_4x4(self):
                return self

            def __setattr__(self, key, value):
                if key == "translation":
                    assigned["translation"] = tuple(value)
                super().__setattr__(key, value)

        class _TrackingVector:
            def __init__(self, values):
                self.values = tuple(float(v) for v in values)

            def to_track_quat(self, track, up):
                return SimpleNamespace(
                    to_matrix=lambda: _TrackingMatrix(),
                    to_euler=lambda: (0.0, 0.0, 0.0),
                )

            def __iter__(self):
                return iter(self.values)

        monkeypatch.setitem(sys.modules, "bpy", bpy)
        with patch.dict(sys.modules, {"bmesh": _bmesh_stub(), "mathutils": SimpleNamespace(Vector=_TrackingVector)}):
            result = ops.align_reference_view(view="top", center=[0.0, 0.0, 0.0])

        assert result["success"] is True
        direction = _direction("top")
        assert assigned["translation"] == pytest.approx([component * 10.0 for component in direction])
