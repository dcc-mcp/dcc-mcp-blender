"""Read and patch Blender's original-mesh edge attributes."""

from __future__ import annotations

import math
import struct
from typing import Optional

from dcc_mcp_core.skill import skill_error, skill_success

from dcc_mcp_blender._mesh_query_ops import MAX_PAGE_SIZE, MAX_SCAN_ELEMENTS, mesh_revision
from dcc_mcp_blender._modeling_common import mesh_object

FIELDS = {
    "sharp": ("sharp_edge", "BOOLEAN", False),
    "seam": ("uv_seam", "BOOLEAN", False),
    "crease": ("crease_edge", "FLOAT", 0.0),
    "bevel_weight": ("bevel_weight_edge", "FLOAT", 0.0),
}


def _error(code, detail, *, mutation_applied=False, **context):
    return skill_error(
        "Edge intent operation failed", detail, error_code=code, mutation_applied=mutation_applied, **context
    )


def _target(object_name, edge_indices, expected_revision):
    if not isinstance(object_name, str) or not object_name.strip():
        return None, None, _error("invalid_object_name", "Provide a nonempty mesh object name.")
    if (
        not isinstance(edge_indices, list)
        or not 1 <= len(edge_indices) <= MAX_PAGE_SIZE
        or any(type(index) is not int or not 0 <= index < MAX_SCAN_ELEMENTS for index in edge_indices)
        or len(set(edge_indices)) != len(edge_indices)
    ):
        return (
            None,
            None,
            _error("invalid_edge_indices", "Provide 1 to 256 unique integer edge indices from 0 to 99999."),
        )

    try:
        import bpy

        obj, error = mesh_object(bpy, object_name)
        if error:
            return None, None, error
        revision, error = mesh_revision(obj, expected_revision)
        if error:
            return None, None, error
        if max(edge_indices) >= len(obj.data.edges):
            return None, None, _error("edge_index_out_of_range", "Every index must address an existing edge.")
        return obj, revision, None
    except ImportError:
        return None, None, _error("blender_unavailable", "Run this tool in Blender.")
    except Exception as exc:
        return (
            None,
            None,
            _error("edge_intent_read_failed", "Could not inspect the mesh.", error_type=type(exc).__name__),
        )


def _layer(mesh, field):
    name, data_type, _ = FIELDS[field]
    layer = mesh.attributes.get(name)
    if layer is not None and (
        layer.domain != "EDGE" or layer.data_type != data_type or len(layer.data) != len(mesh.edges)
    ):
        raise ValueError(f"{name} must be an EDGE attribute of type {data_type}.")
    return layer


def _read(mesh, indices):
    values = {}
    for field, (_, data_type, _) in FIELDS.items():
        layer = _layer(mesh, field)
        items = tuple(layer.data[index].value for index in indices) if layer is not None else None
        if data_type == "FLOAT" and items is not None and not all(math.isfinite(value) for value in items):
            raise ValueError(f"Edge intent {field} contains non-finite values.")
        values[field] = items
    return values


def _records(mesh, indices, values):
    return [
        {
            "edge_index": index,
            "vertex_indices": list(mesh.edges[index].vertices),
            **{
                field: values[field][position] if values[field] is not None else default
                for field, (_, _, default) in FIELDS.items()
            },
        }
        for position, index in enumerate(indices)
    ]


def _write_layer(mesh, indices, field, values):
    # Reacquire the RNA handle for each layer. Adding/removing one attribute can
    # invalidate handles to other layers on the same mesh.
    layer = _layer(mesh, field)
    if values is None:
        if layer is not None:
            mesh.attributes.remove(layer)
        return
    if layer is None:
        name, data_type, _ = FIELDS[field]
        layer = mesh.attributes.new(name=name, type=data_type, domain="EDGE")
        if layer.name != name:
            mesh.attributes.remove(layer)
            raise RuntimeError(f"Blender did not create the requested attribute {name}.")
    for index, value in zip(indices, values):
        item = layer.data[index]
        if item.value != value:
            item.value = value


def _restore(obj, indices, before, attempted, revision):
    mesh = obj.data
    for field in reversed(attempted):
        try:
            _write_layer(mesh, indices, field, before[field])
        except Exception:
            # Attempt the remaining independent layers, then check actual state.
            continue
    try:
        mesh.update()
        actual_revision, error = mesh_revision(obj)
        return not error and actual_revision == revision and _read(mesh, indices) == before
    except Exception:
        return False


def inspect_mesh_edge_intent(object_name: str, edge_indices: list, expected_revision: Optional[str] = None) -> dict:
    """Read four edge intent values without creating any mesh attributes."""
    obj, revision, error = _target(object_name, edge_indices, expected_revision)
    if error:
        return error
    try:
        mesh = obj.data
        records = _records(mesh, edge_indices, _read(mesh, edge_indices))
        return skill_success(
            "Inspected mesh edge intent",
            object_name=obj.name,
            mesh_name=mesh.name,
            mesh_source="original",
            revision=revision,
            records=records,
        )
    except ValueError as exc:
        return _error("invalid_edge_intent_attribute", str(exc))
    except Exception as exc:
        return _error("edge_intent_read_failed", "Could not read edge attributes.", error_type=type(exc).__name__)


def _validated_intent(intent):
    if not isinstance(intent, dict) or not intent or not intent.keys() <= FIELDS.keys():
        raise ValueError("Provide at least one of sharp, seam, crease, and bevel_weight.")
    result = {}
    for field, value in intent.items():
        if FIELDS[field][1] == "BOOLEAN":
            if type(value) is not bool:
                raise ValueError(f"{field} must be a boolean.")
        else:
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError(f"{field} must be a finite number between 0 and 1.")
            # Blender stores these values as float32. Verify against the exact
            # representable value rather than accepting a readback tolerance.
            value = struct.unpack("f", struct.pack("f", value))[0]
        result[field] = value
    return result


def set_mesh_edge_intent(object_name: str, edge_indices: list, expected_revision: str, intent: dict) -> dict:
    """Apply one partial patch to a bounded set of original-mesh edges."""
    if expected_revision is None:
        return _error("invalid_mesh_revision", "Use a current revision from the component or edge intent query.")
    try:
        patch = _validated_intent(intent)
    except ValueError as exc:
        return _error("invalid_edge_intent", str(exc))

    obj, revision, error = _target(object_name, edge_indices, expected_revision)
    if error:
        return error
    mesh = obj.data
    try:
        if mesh.users > 1:
            return _error("shared_mesh_data", "Make the mesh single-user explicitly before editing edge intent.")
        if any(
            data.library is not None or data.override_library is not None or not data.is_editable
            for data in (obj, mesh)
        ):
            return _error("readonly_mesh_data", "Use a local, editable object and mesh.")
        before = _read(mesh, edge_indices)
    except ValueError as exc:
        return _error("invalid_edge_intent_attribute", str(exc))
    except Exception as exc:
        return _error("edge_intent_read_failed", "Edge preflight failed.", error_type=type(exc).__name__)

    desired = before.copy()
    for field, value in patch.items():
        if before[field] is not None or value != FIELDS[field][2]:
            desired[field] = (value,) * len(edge_indices)
    attempted = []
    try:
        for field in patch:
            if desired[field] != before[field]:
                attempted.append(field)
                _write_layer(mesh, edge_indices, field, desired[field])
        if attempted:
            mesh.update()
        after = _read(mesh, edge_indices) if attempted else before
        actual_revision, error = mesh_revision(obj) if attempted else (revision, None)
        if after != desired or error or actual_revision != revision:
            raise RuntimeError("Edge intent or geometry readback differed from the write plan.")
        return skill_success(
            "Set mesh edge intent",
            object_name=obj.name,
            mesh_name=mesh.name,
            mesh_source="original",
            revision=revision,
            records=_records(mesh, edge_indices, after),
            mutation_applied=bool(attempted),
            verified=True,
        )
    except Exception as exc:
        verified = bool(attempted) and _restore(obj, edge_indices, before, attempted, revision)
        return _error(
            "edge_intent_write_failed",
            "Edge intent could not be verified. Inspect the mesh before retrying.",
            error_type=type(exc).__name__,
            rollback_attempted=bool(attempted),
            rollback_verified=verified,
            mutation_applied=None if attempted and not verified else False,
        )
