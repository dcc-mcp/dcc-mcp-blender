"""Unit tests for scoped render lifecycle callbacks and receipt reconciliation."""

from __future__ import annotations

import json
from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import dcc_mcp_core
import pytest

from dcc_mcp_blender import _render_lifecycle as rl
from dcc_mcp_blender import _render_worker_receipt as receipt_mod
from dcc_mcp_blender import _resources
from dcc_mcp_blender.server import BlenderMcpServer

SHA_A = "9ad7de7c72479a0e4351884f7e72e2aaae1ab7afe868423ce1a9ebab98f22d01"
SHA_B = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"


def _authoritative_binder(instance_id: str = "blender-inst-1") -> rl.RenderLifecycleBinder:
    return rl.RenderLifecycleBinder(rl.LifecycleCapability.authoritative(instance_id))


def test_operation_identity_validation_and_resource_key():
    op = rl.OperationIdentity("inst-1", "job-42", SHA_A.upper(), scene_epoch=2)
    assert op.is_valid() is True
    assert op.request_sha256 == SHA_A
    assert op.resource_key() == "inst-1/job-42"
    assert op.with_scene_epoch(3).scene_epoch == 3

    assert rl.OperationIdentity("", "job-42", SHA_A).is_valid() is False
    assert rl.OperationIdentity("inst-1", " ", SHA_A).is_valid() is False
    assert rl.OperationIdentity("inst-1", "job-42", "short").is_valid() is False
    assert rl.OperationIdentity("inst-1", "job-42", "z" * 64).is_valid() is False
    assert rl.OperationIdentity("inst-1", "job-42", SHA_A, scene_epoch=-1).is_valid() is False

    # Immutable so set/dict membership cannot drift.
    with pytest.raises((FrozenInstanceError, AttributeError)):
        op.request_sha256 = SHA_B  # type: ignore[misc]
    assert op in {op}


def test_dual_authorized_subscribers_and_rejection():
    binder = _authoritative_binder("blender-inst-1")
    op = rl.OperationIdentity("blender-inst-1", "job-42", SHA_A, scene_epoch=1)
    other_op = rl.OperationIdentity("blender-inst-1", "job-99", SHA_B, scene_epoch=1)

    with pytest.raises(PermissionError):
        binder.authorize_subscription("blender-inst-1", op, authorized=False)
    with pytest.raises(PermissionError):
        binder.authorize_subscription("blender-inst-other", op, authorized=True)
    with pytest.raises(ValueError):
        binder.authorize_subscription(
            "blender-inst-1",
            rl.OperationIdentity("blender-inst-1", "j", "short"),
            authorized=True,
        )

    sub1 = binder.authorize_subscription("blender-inst-1", op, authorized=True)
    sub2 = binder.authorize_subscription("blender-inst-1", op, authorized=True)
    unrelated = binder.authorize_subscription("blender-inst-1", other_op, authorized=True)
    assert binder.active_subscription_count() == 3

    binder.publish_lifecycle(op, "task.completed", {"detail": "render_complete"})

    e1 = sub1.try_recv()
    e2 = sub2.try_recv()
    assert e1 is not None and e2 is not None
    assert e1["event_type"] == "task.completed"
    assert e1["operation_id"] == e2["operation_id"] == "job-42"
    assert e1["request_sha256"] == SHA_A
    assert e1["scene_epoch"] == 1
    assert unrelated.try_recv() is None


def test_slow_buffer_1_consumer_recovers_from_worker_status_receipt(tmp_path):
    # Write a real request.json + worker-status.json receipt for the operation.
    req_path = tmp_path / "request.json"
    req_path.write_text(json.dumps({"job_id": "job-buf1"}), encoding="utf-8")
    req_sha = receipt_mod.file_hash(req_path)
    receipt_mod.write_worker_status(
        tmp_path,
        {
            "job_id": "job-buf1",
            "kind": "render_probe",
            "status": "completed",
            "request_sha256": req_sha,
            "artifact_path": str(tmp_path / "frame.png"),
        },
    )

    bus = dcc_mcp_core.EventBus()
    bus_events = []
    bus.subscribe("task.completed", lambda **kw: bus_events.append(kw))

    binder = rl.RenderLifecycleBinder(
        rl.LifecycleCapability.authoritative("blender-inst-1"),
        event_bus=bus,
    )
    op = rl.OperationIdentity("blender-inst-1", "job-buf1", req_sha, scene_epoch=1)

    fast = binder.authorize_subscription("blender-inst-1", op, authorized=True, buffer_size=8)
    slow = binder.authorize_subscription("blender-inst-1", op, authorized=True, buffer_size=1)
    slow.pause()

    binder.publish_lifecycle(op, "task.started", {"detail": "render_init"})
    binder.publish_lifecycle(op, "task.progress", {"detail": "render_pre"})
    binder.publish_lifecycle(op, "task.completed", {"detail": "render_complete"})
    # Emit a follow-up event while slow is paused so buffer_size=1 genuinely evicts task.completed.
    binder.publish_lifecycle(op, "task.progress", {"detail": "post_complete_eviction"})

    # Fast subscriber sees the full ordered sequence, and EventBus received task.completed.
    assert [fast.try_recv()["event_type"] for _ in range(4)] == [
        "task.started",
        "task.progress",
        "task.completed",
        "task.progress",
    ]
    assert len(bus_events) == 1
    assert bus_events[0]["operation_id"] == "job-buf1"

    # While paused with buffer_size=1, slow genuinely lost task.completed.
    assert slow.try_recv() is None
    assert slow.dropped_count == 3
    slow.resume()
    remaining = slow.try_recv()
    assert remaining is not None
    assert remaining["event_type"] == "task.progress"
    assert remaining["detail"] == "post_complete_eviction"
    assert slow.try_recv() is None

    # Recover directly on the exact paused slow consumer from worker-status.json.
    outcome = slow.reconcile_with(
        lambda identity: rl.AuthoritativeReceipt.from_worker_directory(
            identity.instance_id,
            identity.scene_epoch,
            tmp_path,
            identity.operation_id,
            "render_probe",
            process_observed=False,
            output_verified=True,
        )
    )
    assert outcome["outcome"] == "terminal"
    assert outcome["state"] == "completed"
    assert outcome["receipt"].output_verified is True

    # Replay on the same consumer is idempotent.
    replay = slow.reconcile_with(
        lambda identity: rl.AuthoritativeReceipt.from_worker_directory(
            identity.instance_id,
            identity.scene_epoch,
            tmp_path,
            identity.operation_id,
            "render_probe",
            process_observed=False,
            output_verified=True,
        )
    )
    assert replay == {"outcome": "duplicate_ignored"}

    # Second authorized subscriber independently recovers the same terminal receipt.
    fast_outcome = fast.reconcile_with(
        lambda identity: rl.AuthoritativeReceipt.from_worker_directory(
            identity.instance_id,
            identity.scene_epoch,
            tmp_path,
            identity.operation_id,
            "render_probe",
            process_observed=False,
            output_verified=True,
        )
    )
    assert fast_outcome["outcome"] == "terminal"
    assert fast_outcome["state"] == "completed"
    assert fast_outcome["receipt"].output_verified is True

    metrics = binder.metrics()
    assert metrics["event_bus_attached"] is True
    assert metrics["events_published"] == 4
    assert metrics["events_dropped"] == 3
    assert metrics["reconciliations"] == 3
    assert metrics["duplicates_ignored"] == 1


def test_progress_only_invalid_missing_stale_and_terminal_failures():
    memory_binder = rl.RenderLifecycleBinder(rl.LifecycleCapability.progress_only_capability("blender-inst-1"))
    op = rl.OperationIdentity("blender-inst-1", "mem-job", SHA_A, scene_epoch=1)
    receipt = rl.AuthoritativeReceipt(
        identity=op,
        status="completed",
        process_observed=False,
        output_verified=False,
    )
    assert memory_binder.reconcile(op, receipt) == {
        "outcome": "indeterminate",
        "reason": "progress_only_source",
    }

    binder = _authoritative_binder("blender-inst-1")
    assert binder.reconcile(op, None) == {
        "outcome": "indeterminate",
        "reason": "missing_authoritative_receipt",
    }
    assert binder.reconcile(
        op,
        rl.AuthoritativeReceipt(identity=op, status="running", process_observed=False),
    ) == {"outcome": "indeterminate", "reason": "running_without_observed_process"}
    assert binder.reconcile(
        op,
        rl.AuthoritativeReceipt(identity=op, status="running", process_observed=True),
    ) == {"outcome": "in_progress", "state": "running"}

    assert binder.reconcile(
        op,
        rl.AuthoritativeReceipt(identity=op, status="completed", process_observed=False, output_verified=False),
    ) == {"outcome": "indeterminate", "reason": "output_unverified"}

    tampered = rl.AuthoritativeReceipt(
        identity=rl.OperationIdentity("blender-inst-1", "mem-job", SHA_B, scene_epoch=1),
        status="completed",
        process_observed=False,
        output_verified=True,
    )
    assert binder.reconcile(op, tampered) == {
        "outcome": "indeterminate",
        "reason": "request_sha256_mismatch",
    }

    # Same-path reopen advances scene_epoch and rejects stale events (including queued ones) and receipts.
    sub = binder.authorize_subscription("blender-inst-1", op, authorized=True)
    assert binder.publish_lifecycle(op, "task.progress", {"detail": "buffered_before_reopen"}) is not None
    binder.advance_scene_epoch("blender-inst-1", "mem-job", 2)
    assert binder.publish_lifecycle(op, "task.progress", {"detail": "stale"}) is None
    assert sub.try_recv() is None
    assert binder.metrics()["stale_events_rejected"] == 1
    assert binder.reconcile(op, receipt) == {
        "outcome": "indeterminate",
        "reason": "stale_scene_epoch",
    }

    # Explicit failed and cancelled states remain distinct.
    fail_op = rl.OperationIdentity("blender-inst-1", "job-fail", SHA_A, scene_epoch=2)
    fail_out = binder.reconcile(
        fail_op,
        rl.AuthoritativeReceipt(identity=fail_op, status="failed", process_observed=False, error="exit 1"),
    )
    assert fail_out["outcome"] == "terminal" and fail_out["state"] == "failed"

    cancel_op = rl.OperationIdentity("blender-inst-1", "job-cancel", SHA_B, scene_epoch=2)
    cancel_out = binder.reconcile(
        cancel_op,
        rl.AuthoritativeReceipt(identity=cancel_op, status="cancelled", process_observed=False),
    )
    assert cancel_out["outcome"] == "terminal" and cancel_out["state"] == "cancelled"


def test_persistent_render_handlers_and_owned_cleanup(monkeypatch):
    wrapped = []

    def _persistent(fn):
        def _proxy(*args, **kwargs):
            return fn(*args, **kwargs)

        wrapped.append((fn, _proxy))
        return _proxy

    unrelated = object()
    handlers_ns = SimpleNamespace(
        render_init=[],
        render_pre=[],
        render_write=[],
        render_complete=[unrelated],
        render_cancel=[],
        persistent=_persistent,
    )
    fake_bpy = SimpleNamespace(app=SimpleNamespace(handlers=handlers_ns))
    monkeypatch.setattr(_resources, "_bpy", lambda: fake_bpy)

    binder = _authoritative_binder("blender-inst-1")
    op = rl.OperationIdentity("blender-inst-1", "job-render", SHA_A, scene_epoch=1)
    sub = binder.authorize_subscription("blender-inst-1", op, authorized=True)

    handles = binder.bind_render_events(op)
    assert len(handles) == 5
    assert len(wrapped) == 5
    # Idempotent repeated bind does not duplicate handlers.
    assert binder.bind_render_events(op) == handles
    assert len(handlers_ns.render_complete) == 2

    # Trigger native render callbacks in order.
    handlers_ns.render_init[0](None)
    handlers_ns.render_pre[0](None)
    handlers_ns.render_write[0](None)
    handlers_ns.render_complete[1](None)

    events = [sub.try_recv() for _ in range(4)]
    assert [(e["event_type"], e["detail"]) for e in events] == [
        ("task.started", "render_init"),
        ("task.progress", "render_pre"),
        ("task.progress", "render_write"),
        ("task.completed", "render_complete"),
    ]

    # After render_complete, _active_identity is cleared so stray callbacks do not reuse it.
    handlers_ns.render_pre[0](None)
    assert sub.try_recv() is None

    # Revoking the last subscription removes ONLY adapter-owned handlers; unrelated handler stays.
    sub.revoke()
    assert handlers_ns.render_init == []
    assert handlers_ns.render_pre == []
    assert handlers_ns.render_write == []
    assert handlers_ns.render_complete == [unrelated]
    assert handlers_ns.render_cancel == []
    assert binder.active_subscription_count() == 0
    assert binder.installed_callback_handles() == []
    assert sub.reconcile_with(lambda _: None) == {
        "outcome": "indeterminate",
        "reason": "subscription_revoked",
    }

    # Stop remains safe and idempotent.
    binder.stop()


def test_server_and_resource_binder_integration():
    bus = dcc_mcp_core.EventBus()
    res_binder = _resources.BlenderResourceBinder()
    fake_server = SimpleNamespace(
        instance_id=None,
        _server=SimpleNamespace(event_bus=lambda: bus),
        _resources=res_binder,
        _render_lifecycle=None,
    )

    # Before start() assigns a real registered UUID, attach must not fall back to literal "blender".
    BlenderMcpServer._attach_render_lifecycle(fake_server)  # type: ignore[arg-type]
    assert fake_server._render_lifecycle is None
    assert rl.install_render_lifecycle(fake_server, resource_binder=res_binder) is None

    # Once start() sets the real instance_id, attach binds strictly to that UUID.
    fake_server.instance_id = "blender-srv-real-uuid"
    BlenderMcpServer._attach_render_lifecycle(fake_server)  # type: ignore[arg-type]
    binder = fake_server._render_lifecycle
    assert binder is not None
    assert binder.capability.instance_id == "blender-srv-real-uuid"
    assert binder.metrics()["event_bus_attached"] is True

    op = rl.OperationIdentity("blender-srv-real-uuid", "op-load", SHA_A, scene_epoch=0)
    sub = binder.authorize_subscription("blender-srv-real-uuid", op, authorized=True)
    published = []
    bus.subscribe("task.started", lambda **kw: published.append(kw))

    assert binder.publish_lifecycle(op, "task.started", {"detail": "render_init"}) is not None
    assert len(published) == 1
    assert sub.try_recv()["event_type"] == "task.started"

    # Real load_post event on BlenderResourceBinder advances scene_epoch and blocks stale publishes.
    res_binder._on_scene_event("load_post")
    assert res_binder.scene_epoch == 1
    assert binder.publish_lifecycle(op, "task.progress", {"detail": "stale_after_load"}) is None
    assert binder.metrics()["stale_events_rejected"] == 1
    assert sub.try_recv() is None

    binder.stop()
    assert binder.active_subscription_count() == 0


def test_render_scene_schema_and_edge_cases(tmp_path, monkeypatch):
    import importlib.util
    import sys
    from pathlib import Path

    import yaml

    repo_root = Path(__file__).resolve().parents[1]
    tools_yaml = repo_root / "src/dcc_mcp_blender/skills/blender-render/tools.yaml"
    data = yaml.safe_load(tools_yaml.read_text(encoding="utf-8"))
    render_tool = next(t for t in data["tools"] if t["name"] == "render_scene")
    props = render_tool["input_schema"]["properties"]
    assert render_tool["input_schema"]["additionalProperties"] is False
    assert "operation_id" in props and "receipt_dir" in props
    assert "lifecycle_binder" not in props

    script_path = repo_root / "src/dcc_mcp_blender/skills/blender-render/scripts/render_scene.py"
    spec = importlib.util.spec_from_file_location("render_scene_under_test", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # 1. _resolve_scene_epoch falls back to binder.metrics()["current_scene_epoch"] when resource_binder is None.
    binder = _authoritative_binder("blender-inst-1")
    binder.advance_all_scene_epochs(4)
    assert mod._resolve_scene_epoch(binder) == 4

    # 2. Cancelled render with pre-existing non-empty file must write status="cancelled", output_verified=False.
    stale_png = tmp_path / "existing.png"
    stale_png.write_bytes(b"\x89PNG\r\n\x1a\nstale")
    fake_scene = SimpleNamespace(
        render=SimpleNamespace(filepath="//existing", use_file_extension=True, file_extension=".png")
    )
    fake_bpy = SimpleNamespace(
        app=SimpleNamespace(handlers=SimpleNamespace()),
        context=SimpleNamespace(scene=fake_scene),
        path=SimpleNamespace(abspath=lambda p: str(tmp_path / p[2:]) if p.startswith("//") else p),
        ops=SimpleNamespace(render=SimpleNamespace(render=lambda write_still=True: {"CANCELLED"})),
    )
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    monkeypatch.setattr(mod, "_resolve_lifecycle_binder", lambda b: b)

    # Use a relative receipt_dir to verify normalization.
    rel_receipt_dir = tmp_path / "rel_cancel"
    monkeypatch.chdir(tmp_path)
    cancel_res = mod.render_scene(
        output_path="//existing",
        write_still=True,
        operation_id="op-cancel",
        receipt_dir="rel_cancel",
        lifecycle_binder=binder,
    )
    assert cancel_res["success"] is False
    assert cancel_res["context"]["output_verified"] is False
    assert Path(cancel_res["context"]["receipt_dir"]).is_absolute()
    cancel_raw = receipt_mod.read_worker_status(rel_receipt_dir.resolve(), "op-cancel", "render_probe")
    assert cancel_raw["status"] == "cancelled"
    assert cancel_raw["output_verified"] is False

    # 2b. Extension alias & replacement handling avoids .jpeg.jpg / .png.jpg.
    jpg_scene = SimpleNamespace(render=SimpleNamespace(filepath="", use_file_extension=True, file_extension=".jpg"))
    assert mod._resolve_artifact_path(fake_bpy, jpg_scene, str(tmp_path / "shot.jpeg")) == str(tmp_path / "shot.jpeg")
    assert mod._resolve_artifact_path(fake_bpy, jpg_scene, str(tmp_path / "shot.png")) == str(tmp_path / "shot.jpg")
    tif_scene = SimpleNamespace(render=SimpleNamespace(filepath="", use_file_extension=True, file_extension=".tif"))
    assert mod._resolve_artifact_path(fake_bpy, tif_scene, str(tmp_path / "shot.tiff")) == str(tmp_path / "shot.tiff")

    # 2c. Unchanged pre-existing file after FINISHED render must report output_verified=False.
    fake_bpy.ops.render.render = lambda write_still=True: {"FINISHED"}
    stale_check_dir = tmp_path / "stale_check"
    stale_res = mod.render_scene(
        output_path="//existing",
        write_still=True,
        operation_id="op-stale-file",
        receipt_dir=str(stale_check_dir),
        lifecycle_binder=binder,
    )
    assert stale_res["success"] is True
    assert stale_res["context"]["output_verified"] is False
    assert "not written or changed" in stale_res["prompt"]
    stale_raw = receipt_mod.read_worker_status(stale_check_dir.resolve(), "op-stale-file", "render_probe")
    assert stale_raw["status"] == "completed"
    assert stale_raw["output_verified"] is False

    # 3. Completed render whose terminal receipt write fails leaves running receipt (never stale completed/failed).
    fake_bpy.ops.render.render = lambda write_still=True: {"FINISHED"}
    bus_failed = []
    bus = dcc_mcp_core.EventBus()
    bus.subscribe("task.failed", lambda **kw: bus_failed.append(kw))
    fail_bus_binder = rl.RenderLifecycleBinder(rl.LifecycleCapability.authoritative("blender-inst-1"), event_bus=bus)
    real_write = receipt_mod.write_worker_status

    def _fail_terminal_write(directory, payload):
        if payload.get("status") == "running":
            return real_write(directory, payload)
        raise OSError("disk full")

    write_err_dir = tmp_path / "write_err"
    monkeypatch.setattr(receipt_mod, "write_worker_status", _fail_terminal_write)
    write_fail_res = mod.render_scene(
        output_path="//existing",
        write_still=True,
        operation_id="op-write-err",
        receipt_dir=str(write_err_dir),
        lifecycle_binder=fail_bus_binder,
    )
    assert write_fail_res["success"] is False
    assert "receipt_write_error" in write_fail_res["context"]
    assert write_fail_res["context"]["output_path"] == str(stale_png)
    assert bus_failed == []
    left_raw = receipt_mod.read_worker_status(write_err_dir.resolve(), "op-write-err", "render_probe")
    assert left_raw["status"] == "running"

    # 4. Failed render with no binder and no explicit operation_id still matches request.json job_id.
    monkeypatch.undo()
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    monkeypatch.setattr(mod, "_resolve_lifecycle_binder", lambda b: None)
    fake_bpy.ops.render.render = lambda write_still=True: (_ for _ in ()).throw(RuntimeError("boom"))
    fail_dir = tmp_path / "no_binder_fail"
    fail_res = mod.render_scene(output_path=str(stale_png), write_still=False, receipt_dir=str(fail_dir))
    assert fail_res["success"] is False
    req_data = json.loads((fail_dir / "request.json").read_text(encoding="utf-8"))
    assert req_data["job_id"]
    fail_raw = receipt_mod.read_worker_status(fail_dir.resolve(), req_data["job_id"], "render_probe")
    assert fail_raw["status"] == "failed"
    assert fail_raw["job_id"] == req_data["job_id"]


def test_deferred_attach_resources_reconnects_render_lifecycle():
    res_binder = _resources.BlenderResourceBinder()
    binder = _authoritative_binder("blender-srv-deferred")
    fake_server = SimpleNamespace(
        instance_id="blender-srv-deferred",
        _server=SimpleNamespace(event_bus=lambda: dcc_mcp_core.EventBus()),
        _resources=None,
        _render_lifecycle=binder,
        _snapshot_provider_impl=SimpleNamespace(collect=lambda: {}),
    )
    # Simulate register_builtins=False startup followed by register_builtin_actions() -> _attach_resources().
    original_install = _resources.install_resources
    try:
        _resources.install_resources = lambda _srv, **_kw: res_binder
        BlenderMcpServer._attach_resources(fake_server)  # type: ignore[arg-type]
    finally:
        _resources.install_resources = original_install

    assert fake_server._resources is res_binder
    op = rl.OperationIdentity("blender-srv-deferred", "op-def", SHA_A, scene_epoch=0)
    res_binder._on_scene_event("load_post")
    assert binder.publish_lifecycle(op, "task.progress", {"detail": "stale"}) is None
    assert binder.metrics()["stale_events_rejected"] == 1
    binder.stop()
