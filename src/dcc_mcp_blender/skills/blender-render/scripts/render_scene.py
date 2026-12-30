"""Render the current Blender scene."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Optional

from dcc_mcp_core.skill import skill_entry, skill_error, skill_exception, skill_success


def _resolve_lifecycle_binder(explicit_binder: Any) -> Any:
    if explicit_binder is not None:
        return explicit_binder
    try:
        from dcc_mcp_blender.server import get_server

        server = get_server()
        return getattr(server, "_render_lifecycle", None) if server is not None else None
    except Exception:
        return None


def _resolve_scene_epoch(binder: Any) -> int:
    resource_binder = getattr(binder, "_resource_binder", None)
    epoch = getattr(resource_binder, "scene_epoch", 0)
    if isinstance(epoch, int) and epoch >= 0:
        return epoch
    return int(binder.metrics().get("current_scene_epoch", 0))


def render_scene(
    output_path: Optional[str] = None,
    write_still: bool = True,
    operation_id: Optional[str] = None,
    receipt_dir: Optional[str] = None,
    lifecycle_binder: Any = None,
) -> dict:
    """Render the current scene.

    Args:
        output_path: File path for the rendered image. If None, uses the
            scene's current output path setting.
        write_still: If True, write the rendered image to disk.
        operation_id: Optional caller-supplied operation identifier for scoped
            render lifecycle correlation.
        receipt_dir: Optional directory where ``request.json`` and
            ``worker-status.json`` receipts are written for the real render.
        lifecycle_binder: Optional :class:`RenderLifecycleBinder` override.
            Defaults to the active server's ``_render_lifecycle`` binder.

    Returns:
        ActionResultModel dict with the output path.
    """
    binder = _resolve_lifecycle_binder(lifecycle_binder)
    receipt_path = Path(receipt_dir) if receipt_dir else None
    op = None
    receipt_mod = None
    try:
        import bpy

        scene = bpy.context.scene

        if output_path:
            scene.render.filepath = output_path

        resolved_op_id = operation_id or uuid.uuid4().hex
        if binder is not None or receipt_path is not None:
            from dcc_mcp_blender import _render_lifecycle, _render_worker_receipt

            receipt_mod = _render_worker_receipt
            if receipt_path is not None:
                receipt_path.mkdir(parents=True, exist_ok=True)
                req_file = receipt_path / "request.json"
                req_file.write_text(
                    json.dumps(
                        {
                            "job_id": resolved_op_id,
                            "output_path": str(scene.render.filepath),
                            "write_still": bool(write_still),
                        }
                    ),
                    encoding="utf-8",
                )
                request_sha = receipt_mod.file_hash(req_file)
            else:
                import hashlib

                payload = json.dumps(
                    {
                        "job_id": resolved_op_id,
                        "output_path": str(scene.render.filepath),
                        "write_still": bool(write_still),
                    },
                    sort_keys=True,
                ).encode("utf-8")
                request_sha = hashlib.sha256(payload).hexdigest()

            if binder is not None:
                op = _render_lifecycle.OperationIdentity(
                    binder.capability.instance_id,
                    resolved_op_id,
                    request_sha,
                    scene_epoch=_resolve_scene_epoch(binder),
                )
                binder.bind_render_events(op)

        bpy.ops.render.render(write_still=write_still)

        artifact_path = str(scene.render.filepath)
        output_verified = (not write_still) or (
            Path(artifact_path).is_file() and Path(artifact_path).stat().st_size > 0
        )
        if receipt_path is not None and receipt_mod is not None:
            receipt_mod.write_worker_status(
                receipt_path,
                {
                    "job_id": resolved_op_id,
                    "kind": "render_probe",
                    "status": "completed",
                    "request_sha256": request_sha,
                    "artifact_path": artifact_path,
                    "output_verified": output_verified,
                },
            )

        extra = {}
        if op is not None:
            extra["operation_id"] = op.operation_id
            extra["request_sha256"] = op.request_sha256
            extra["scene_epoch"] = op.scene_epoch
            extra["output_verified"] = output_verified
        return skill_success(
            "Scene rendered",
            output_path=artifact_path,
            write_still=write_still,
            prompt="Render complete. The image has been saved to the output path.",
            **extra,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        if receipt_path is not None and receipt_mod is not None:
            try:
                receipt_mod.write_worker_status(
                    receipt_path,
                    {
                        "job_id": op.operation_id if op is not None else (operation_id or ""),
                        "kind": "render_probe",
                        "status": "failed",
                        "request_sha256": op.request_sha256 if op is not None else request_sha,
                        "error": str(exc).strip(),
                    },
                )
            except Exception:
                pass
        if binder is not None and op is not None:
            try:
                binder.publish_lifecycle(op, "task.failed", {"error": str(exc).strip()})
                with binder._lock:
                    if binder._active_identity == op:
                        binder._active_identity = None
            except Exception:
                pass
        return skill_exception(exc, message="Failed to render scene")


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`render_scene`."""
    return render_scene(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
