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


class TestReferenceCameraAlignment:
    @pytest.mark.parametrize("view", ["front", "side", "top", "three_quarter"])
    def test_fixed_views_place_a_bounded_camera(self, view):
        def _Camera():
            return SimpleNamespace(
                type="CAMERA",
                data=SimpleNamespace(type="PERSP", ortho_scale=0.0),
                location=(0.0, 0.0, 0.0),
                rotation_euler=(0.0, 0.0, 0.0),
            )

        bpy = _make_bpy(_mesh())
        camera = _Camera()
        camera.name = "DCC_MCP_ReviewCamera"

        import sys
        from unittest.mock import patch

        class _Vector:
            def __init__(self, values):
                self.values = tuple(float(value) for value in values)

            def __sub__(self, other):
                return _Vector([a - b for a, b in zip(self.values, other.values)])

            def __mul__(self, scalar):
                return _Vector([value * scalar for value in self.values])

            def to_track_quat(self, track, up):
                return SimpleNamespace(to_euler=lambda: (0.1, 0.2, 0.3))

            def __iter__(self):
                return iter(self.values)

        fake_mathutils = SimpleNamespace(Vector=_Vector)
        bpy.context.scene.objects = [camera]
        bpy.context.scene.render.resolution_x = 1920
        bpy.context.scene.render.resolution_y = 1080
        with patch.dict(sys.modules, {"bmesh": _bmesh_stub(), "mathutils": fake_mathutils}):
            result = load_and_call(
                "blender-validation/scripts/align_reference_view.py",
                bpy,
                view=view,
                center=[0.0, 0.0, 0.0],
            )

        assert result["success"] is True
        assert result["context"]["view"] == view
        assert camera.data.type == "ORTHO"
        assert camera.data.ortho_scale > 0

    def test_invalid_view_returns_error(self):
        bpy = _make_bpy(_mesh())

        result = load_and_call(
            "blender-validation/scripts/align_reference_view.py",
            bpy,
            view="diagonal",
        )

        assert result["success"] is False
