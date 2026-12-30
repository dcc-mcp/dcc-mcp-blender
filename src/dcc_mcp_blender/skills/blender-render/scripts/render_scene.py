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
    epoch = getattr(resource_binder, "scene_epoch", None) if resource_binder is not None else None
    if isinstance(epoch, int) and epoch >= 0:
        return epoch
    return int(binder.metrics().get("current_scene_epoch", 0))


_EXT_ALIASES = {
    ".jpg": (".jpg", ".jpeg"),
    ".jpeg": (".jpg", ".jpeg"),
    ".tif": (".tif", ".tiff"),
    ".tiff": (".tif", ".tiff"),
}


def _resolve_artifact_path(bpy: Any, scene: Any, raw_path: str) -> str:
    """Resolve Blender ``//`` relative output paths and automatic file extensions for still renders."""
    render_cfg = getattr(scene, "render", None)
    path_mod = getattr(bpy, "path", None)
    abspath = getattr(path_mod, "abspath", None) if path_mod is not None else None
    resolved = str(abspath(raw_path)) if callable(abspath) else str(raw_path)
    use_ext = bool(getattr(render_cfg, "use_file_extension", False))
    ext = getattr(render_cfg, "file_extension", "")
    if use_ext and isinstance(ext, str) and ext:
        low_resolved = resolved.lower()
        low_ext = ext.lower()
        accepted = _EXT_ALIASES.get(low_ext, (low_ext,))
        if not any(low_resolved.endswith(suffix) for suffix in accepted):
            stem_path = Path(resolved)
            known_exts = {
                ".png",
                ".jpg",
                ".jpeg",
                ".tif",
                ".tiff",
                ".exr",
                ".bmp",
                ".tga",
                ".hdr",
                ".webp",
                ".cin",
                ".dpx",
            }
            if stem_path.suffix.lower() in known_exts:
                resolved = str(stem_path.with_suffix(ext))
            else:
                resolved = resolved + ext
    return resolved


def _file_identity(path: str) -> Optional[tuple]:
    """Return ``(dev, ino, mtime_ns, size)`` for an existing file, else ``None``."""
    try:
        file_path = Path(path)
        if not file_path.is_file():
            return None
        st = file_path.stat()
        return (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _clear_active_identity(binder: Any, op: Any) -> None:
    if binder is None or op is None:
        return
    try:
        with binder._lock:
            if binder._active_identity == op:
                binder._active_identity = None
    except Exception:
        pass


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
    receipt_path = Path(receipt_dir).expanduser().resolve() if receipt_dir else None
    resolved_op_id = operation_id or uuid.uuid4().hex
    request_sha: Optional[str] = None
    pre_render_identity: Optional[tuple] = None
    op = None
    receipt_mod = None
    try:
        import bpy

        scene = bpy.context.scene

        if output_path:
            scene.render.filepath = output_path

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
                # Write a fresh running receipt before rendering so stale completed receipts cannot survive.
                try:
                    receipt_mod.write_worker_status(
                        receipt_path,
                        {
                            "job_id": resolved_op_id,
                            "kind": "render_probe",
                            "status": "running",
                            "request_sha256": request_sha,
                        },
                    )
                except Exception as receipt_exc:
                    return skill_error(
                        "Could not initialize render receipt",
                        str(receipt_exc),
                        receipt_dir=str(receipt_path),
                        operation_id=resolved_op_id,
                    )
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

        if write_still:
            pre_render_identity = _file_identity(_resolve_artifact_path(bpy, scene, str(scene.render.filepath)))
        render_result = bpy.ops.render.render(write_still=write_still)
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        if receipt_path is not None and receipt_mod is not None and request_sha is not None:
            try:
                receipt_mod.write_worker_status(
                    receipt_path,
                    {
                        "job_id": op.operation_id if op is not None else resolved_op_id,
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
            except Exception:
                pass
            _clear_active_identity(binder, op)
        return skill_exception(exc, message="Failed to render scene")

    extra = {}
    if op is not None:
        extra["operation_id"] = op.operation_id
        extra["request_sha256"] = op.request_sha256
        extra["scene_epoch"] = op.scene_epoch
    if receipt_path is not None:
        extra["receipt_dir"] = str(receipt_path)

    # Check Blender operator return value so cancelled renders are not reported as completed.
    if isinstance(render_result, (set, frozenset, list, tuple)) and "FINISHED" not in render_result:
        if receipt_path is not None and receipt_mod is not None and request_sha is not None:
            try:
                receipt_mod.write_worker_status(
                    receipt_path,
                    {
                        "job_id": op.operation_id if op is not None else resolved_op_id,
                        "kind": "render_probe",
                        "status": "cancelled",
                        "request_sha256": op.request_sha256 if op is not None else request_sha,
                        "output_verified": False,
                    },
                )
            except Exception as receipt_exc:
                extra["receipt_write_error"] = str(receipt_exc)
        _clear_active_identity(binder, op)
        extra["output_verified"] = False
        return skill_error(
            "Render cancelled",
            "Blender render returned {!r}".format(render_result),
            **extra,
        )

    artifact_path = _resolve_artifact_path(bpy, scene, str(scene.render.filepath))
    artifact_identity = _file_identity(artifact_path)
    output_verified = (not write_still) or (
        artifact_identity is not None and artifact_identity != pre_render_identity and artifact_identity[3] > 0
    )
    if receipt_path is not None and receipt_mod is not None and request_sha is not None:
        try:
            receipt_mod.write_worker_status(
                receipt_path,
                {
                    "job_id": op.operation_id if op is not None else resolved_op_id,
                    "kind": "render_probe",
                    "status": "completed",
                    "request_sha256": op.request_sha256 if op is not None else request_sha,
                    "artifact_path": artifact_path,
                    "output_verified": output_verified,
                },
            )
        except Exception as receipt_exc:
            # Render already succeeded; do NOT overwrite with status="failed" or emit task.failed.
            extra["receipt_write_error"] = str(receipt_exc)
            extra["output_verified"] = output_verified
            return skill_error(
                "Render completed but receipt write failed",
                str(receipt_exc),
                output_path=artifact_path,
                write_still=write_still,
                **extra,
            )

    extra["output_verified"] = output_verified
    if write_still and not output_verified:
        prompt = "Render finished, but the output file was not written or changed. Check the output path and the render receipt."
    else:
        prompt = "Render complete. The image has been saved to the output path."
    return skill_success(
        "Scene rendered",
        output_path=artifact_path,
        write_still=write_still,
        prompt=prompt,
        **extra,
    )


@skill_entry
def main(**kwargs) -> dict:
    """Entry point; delegates to :func:`render_scene`."""
    return render_scene(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main

    run_main(main)
