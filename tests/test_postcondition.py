"""Unit tests for the shared postcondition readback helper and callers."""

from __future__ import annotations

from types import SimpleNamespace

from dcc_mcp_core.runtime.postcondition import (
    POSTCONDITION_SCHEMA_VERSION,
    POSTCONDITION_UNVERIFIED,
    UNVERIFIED_FAIL,
)
from dcc_mcp_core.skills_helper import skill_error, skill_success

from dcc_mcp_blender import _typed_data_ops as ops
from dcc_mcp_blender._postcondition import apply_readback


def test_apply_readback_attaches_core_contract_on_match():
    envelope = skill_success("Saved value.", name="Cube")
    result = apply_readback(
        envelope,
        "native_property_readback",
        read=lambda: "expected_value",
        expected="expected_value",
        description="property matches target",
    )

    assert result["success"] is True
    assert result["error"] is None
    post = result["postcondition"]
    assert post["schema_version"] == POSTCONDITION_SCHEMA_VERSION
    assert post["verified"] is True
    assert post["method"] == "native_property_readback"
    assert post["policy"] == UNVERIFIED_FAIL
    assert post["expected"] == "expected_value"
    assert post["actual"] == "expected_value"
    assert len(post["checks"]) == 1
    assert post["checks"][0]["verified"] is True


def test_apply_readback_fails_closed_on_mismatch():
    envelope = skill_success("Updated value.", name="Cube")
    result = apply_readback(
        envelope,
        "native_filepath_readback",
        read=lambda: "//actual.vdb",
        expected="//expected.vdb",
    )

    assert result["success"] is False
    assert result["error"] == POSTCONDITION_UNVERIFIED
    post = result["postcondition"]
    assert post["schema_version"] == POSTCONDITION_SCHEMA_VERSION
    assert post["verified"] is False
    assert post["method"] == "native_filepath_readback"
    assert post["policy"] == UNVERIFIED_FAIL
    assert post["expected"] == "//expected.vdb"
    assert post["actual"] == "//actual.vdb"
    assert post["checks"][0]["verified"] is False


def test_apply_readback_fails_closed_when_reader_raises():
    def _boom():
        raise RuntimeError("readback error")

    envelope = skill_success("Updated value.", name="Cube")
    result = apply_readback(
        envelope,
        "native_readback",
        read=_boom,
        expected=True,
    )

    assert result["success"] is False
    assert result["error"] == POSTCONDITION_UNVERIFIED
    post = result["postcondition"]
    assert post["schema_version"] == POSTCONDITION_SCHEMA_VERSION
    assert post["verified"] is False
    assert post["method"] == "native_readback"
    assert post["checks"][0]["verified"] is False
    assert "readback error" in post["checks"][0]["error"]


def test_apply_readback_leaves_error_envelope_untouched():
    envelope = skill_error("Failed early.", "invalid_arguments")
    result = apply_readback(
        envelope,
        "native_readback",
        read=lambda: True,
        expected=True,
    )

    assert result["success"] is False
    assert result["error"] == "invalid_arguments"
    assert "postcondition" not in result


class _Collection(list):
    def get(self, name):
        return next((item for item in self if item.name == name), None)

    def __contains__(self, item):
        if isinstance(item, str):
            return self.get(item) is not None
        return super().__contains__(item)


def _identity_matrix():
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _make_text_host():
    data = SimpleNamespace(
        name="Title",
        body="Hello",
        size=1.0,
        align_x="LEFT",
        align_y="TOP_BASELINE",
        extrude=0.0,
        bevel_depth=0.0,
        bevel_resolution=0,
        space_character=1.0,
        space_word=1.0,
        space_line=1.0,
        offset=0.0,
        shear=0.0,
        font=None,
        splines=[],
        library=None,
        users=1,
        materials=[],
    )
    obj = SimpleNamespace(
        name="Title",
        type="FONT",
        data=data,
        library=None,
        users=1,
        users_collection=[],
        hide_viewport=False,
        hide_render=False,
        location=[0.0, 0.0, 0.0],
        rotation_euler=[0.0, 0.0, 0.0],
        scale=[1.0, 1.0, 1.0],
        matrix_world=_identity_matrix(),
        dimensions=[1.0, 1.0, 0.0],
    )
    objects = _Collection([obj])
    return SimpleNamespace(
        data=SimpleNamespace(
            objects=objects,
            curves=_Collection([data]),
            metaballs=_Collection(),
            volumes=_Collection(),
            fonts=_Collection(),
        ),
        context=SimpleNamespace(
            scene=SimpleNamespace(objects=objects, frame_current=1),
            selected_objects=[],
            mode="OBJECT",
            view_layer=SimpleNamespace(objects=SimpleNamespace(active=None), update=lambda: None),
        ),
    )


def test_inspect_typed_data_does_not_emit_write_postcondition():
    bpy = _make_text_host()
    result = ops.inspect_typed_data(bpy, {"name": "Title"})

    assert result["success"] is True
    assert "postcondition" not in result


def test_set_text_properties_emits_core_postcondition_contract():
    bpy = _make_text_host()
    result = ops.set_text_properties(bpy, {"name": "Title", "body": "Updated"})

    assert result["success"] is True
    post = result["postcondition"]
    assert post["schema_version"] == POSTCONDITION_SCHEMA_VERSION
    assert post["verified"] is True
    assert post["method"] == "native_readback"
    assert post["policy"] == UNVERIFIED_FAIL
    assert post["checks"][0]["verified"] is True
