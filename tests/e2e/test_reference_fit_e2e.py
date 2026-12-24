"""Minimal headless Blender smoke case for reference-driven modeling quality."""

from __future__ import annotations

import struct
import zlib

import pytest

bpy = pytest.importorskip("bpy", reason="bpy not available - run inside Blender Python interpreter")

pytestmark = pytest.mark.e2e

from tests.e2e.conftest import load_skill  # noqa: E402


def _png_bytes(width: int = 2, height: int = 2) -> bytes:
    """Build a minimal complete PNG without requiring an OpenGL context."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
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


def _new_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


class TestReferenceFitE2E:
    def setup_method(self):
        _new_scene()

    def test_modeling_state_reference_alignment_and_fixed_view_camera(self, tmp_path):
        bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0))
        hero = bpy.context.active_object
        hero.name = "HeroMesh"
        material = bpy.data.materials.new("HeroMaterial")
        hero.data.materials.append(material)
        if not hero.data.uv_layers:
            hero.data.uv_layers.new(name="UVMap")
        bpy.ops.object.camera_add(location=(0.0, -10.0, 0.0))
        camera = bpy.context.active_object
        camera.name = "DCC_MCP_ReviewCamera"

        bounds = [
            [min(corner[axis] for corner in hero.bound_box) for axis in range(3)],
            [max(corner[axis] for corner in hero.bound_box) for axis in range(3)],
        ]
        reference = {
            "center": [0.0, 0.0, 0.0],
            "bounds": bounds,
        }
        state_result = load_skill("blender-validation", "export_model_state").export_model_state(
            object_names=["HeroMesh"]
        )
        assert state_result["success"] is True
        state = state_result["context"]["state"]
        assert state["schema_name"] == "dcc-mcp/model-state"
        assert state["schema_version"] == 1
        assert state["partial"] is False or "non_manifold" in state["unavailable"]

        captures = [
            {
                "view": view,
                "width": 1920,
                "height": 1080,
                "target": "active_viewport",
                "integrity": {"status": "ok"},
            }
            for view in ("front", "side", "top", "three_quarter")
        ]
        quality_result = load_skill("blender-validation", "evaluate_reference_fit").main(
            object_names=["HeroMesh"],
            reference=reference,
            tolerance=0.01,
            captures=captures,
        )
        assert quality_result["success"] is True
        assert quality_result["context"]["status"] in ("pass", "unknown")
        assert quality_result["context"]["evaluation"]["alignment"]["status"] == "pass"
        assert quality_result["context"]["evaluation"]["views"]["status"] == "pass"

        camera_result = load_skill("blender-validation", "align_reference_view").main(
            view="front",
            object_names=["HeroMesh"],
            camera_name="DCC_MCP_ReviewCamera",
        )
        assert camera_result["success"] is True
        assert camera_result["context"]["ortho_scale"] > 0
        bpy.context.scene.camera = bpy.data.objects["DCC_MCP_ReviewCamera"]

        # BLENDER_WORKBENCH / render_silhouette need an OpenGL context that
        # headless Windows runners lack. Verify PNG integrity on a synthetic
        # complete PNG so this modeling-quality smoke case stays GPU-free.
        output_path = tmp_path / "review.png"
        output_path.write_bytes(_png_bytes())
        integrity_result = load_skill("blender-validation", "inspect_image_integrity").main(image_path=str(output_path))
        assert integrity_result["success"] is True
        assert integrity_result["context"]["integrity"]["status"] == "ok"
