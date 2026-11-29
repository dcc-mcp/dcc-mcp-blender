"""Edge intent input bounds, revision checks, and partial-write recovery."""

from types import SimpleNamespace

import pytest

from dcc_mcp_blender import _edge_intent_ops
from tests.conftest import load_and_call
from tests.test_mesh_component_query import SCRIPT, mesh_host

READ = "blender-mesh-ops/scripts/inspect_mesh_edge_intent.py"
WRITE = "blender-mesh-ops/scripts/set_mesh_edge_intent.py"


class Attributes(dict):
    def new(self, *, name, type, domain):
        layer = SimpleNamespace(
            name=name,
            data_type=type,
            domain=domain,
            data=[SimpleNamespace(value=False if type == "BOOLEAN" else 0.0) for _ in range(3)],
        )
        self[name] = layer
        return layer

    def remove(self, layer):
        del self[layer.name]


@pytest.fixture
def edge_host():
    host, obj = mesh_host()
    for data in (obj, obj.data):
        data.library = data.override_library = None
        data.is_editable = True
    obj.data.users = 1
    obj.data.attributes = Attributes()
    obj.data.update = lambda: None
    revision = load_and_call(SCRIPT, host, object_name=obj.name, component="edge")["context"]["revision"]
    return host, obj, revision


@pytest.mark.parametrize(
    ("indices", "intent", "code"),
    [
        ([], {"sharp": True}, "invalid_edge_indices"),
        ([True], {"sharp": True}, "invalid_edge_indices"),
        ([0, 0], {"sharp": True}, "invalid_edge_indices"),
        (list(range(257)), {"sharp": True}, "invalid_edge_indices"),
        ([0, 3], {"sharp": True}, "edge_index_out_of_range"),
        ([0], {}, "invalid_edge_intent"),
        ([0], {"unknown": True}, "invalid_edge_intent"),
        ([0], {"sharp": 1}, "invalid_edge_intent"),
        ([0], {"crease": True}, "invalid_edge_intent"),
        ([0], {"crease": float("nan")}, "invalid_edge_intent"),
        ([0], {"bevel_weight": 1.01}, "invalid_edge_intent"),
    ],
)
def test_bounded_batch_is_validated_before_any_write(edge_host, indices, intent, code):
    host, obj, revision = edge_host
    result = load_and_call(
        WRITE, host, object_name=obj.name, edge_indices=indices, expected_revision=revision, intent=intent
    )
    assert not result["success"]
    assert result["context"]["error_code"] == code
    assert result["context"]["mutation_applied"] is False
    assert not obj.data.attributes


@pytest.mark.parametrize(
    ("condition", "code"),
    [
        ("missing_revision", "invalid_mesh_revision"),
        ("stale_revision", "stale_mesh_revision"),
        ("shared", "shared_mesh_data"),
        ("read_only", "readonly_mesh_data"),
        ("edit_mode", "mesh_revision_mode_required"),
        ("foreign_attribute", "invalid_edge_intent_attribute"),
    ],
)
def test_preflight_rejects_unsafe_mesh_or_revision(edge_host, condition, code):
    host, obj, revision = edge_host
    if condition == "missing_revision":
        revision = None
    elif condition == "stale_revision":
        obj.data.vertices[0].co = (0.5, 0.0, 0.0)
    elif condition == "shared":
        obj.data.users = 2
    elif condition == "read_only":
        obj.data.is_editable = False
    elif condition == "edit_mode":
        obj.mode = "EDIT"
    elif condition == "foreign_attribute":
        obj.data.attributes.new(name="crease_edge", type="FLOAT", domain="POINT")

    before = dict(obj.data.attributes)
    result = load_and_call(
        WRITE, host, object_name=obj.name, edge_indices=[0], expected_revision=revision, intent={"sharp": True}
    )
    assert not result["success"]
    assert result["context"]["error_code"] == code
    assert result["context"]["mutation_applied"] is False
    assert obj.data.attributes == before


def test_read_defaults_and_noop_do_not_create_attributes(edge_host):
    host, obj, revision = edge_host
    target = {"object_name": obj.name, "edge_indices": [2, 0], "expected_revision": revision}
    defaults = load_and_call(READ, host, **target)
    assert defaults["success"], defaults
    noop = load_and_call(WRITE, host, **target, intent={"sharp": False, "crease": 0})
    assert noop["success"], noop
    assert noop["context"]["mutation_applied"] is False
    assert noop["context"]["records"] == defaults["context"]["records"]
    assert [record["edge_index"] for record in defaults["context"]["records"]] == [2, 0]
    assert defaults["context"]["records"][0] == {
        "edge_index": 2,
        "vertex_indices": [2, 0],
        "sharp": False,
        "seam": False,
        "crease": 0.0,
        "bevel_weight": 0.0,
    }
    assert not obj.data.attributes


@pytest.mark.parametrize("restore_fails", [False, True])
def test_multi_layer_failure_restores_prior_values_and_new_layer(edge_host, monkeypatch, restore_fails):
    host, obj, revision = edge_host
    sharp = obj.data.attributes.new(name="sharp_edge", type="BOOLEAN", domain="EDGE")
    sharp.data[2].value = True
    write_layer = _edge_intent_ops._write_layer

    def fail_mid_write(mesh, indices, field, values):
        if field == "sharp" and restore_fails and values == (False, False):
            raise RuntimeError("injected restore failure")
        write_layer(mesh, indices, field, values)
        if field == "seam" and values is not None:
            raise RuntimeError("injected failure after creating the seam layer")

    monkeypatch.setattr(_edge_intent_ops, "_write_layer", fail_mid_write)
    result = load_and_call(
        WRITE,
        host,
        object_name=obj.name,
        edge_indices=[0, 1],
        expected_revision=revision,
        intent={"sharp": True, "seam": True},
    )
    assert not result["success"]
    assert result["context"]["error_code"] == "edge_intent_write_failed"
    assert result["context"]["rollback_attempted"] is True
    assert result["context"]["rollback_verified"] is (not restore_fails)
    assert result["context"]["mutation_applied"] is (None if restore_fails else False)
    assert list(obj.data.attributes) == ["sharp_edge"]
    assert [item.value for item in sharp.data] == [restore_fails, restore_fails, True]
