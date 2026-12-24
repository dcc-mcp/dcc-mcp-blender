"""Configurable VSE render/export settings and isolated output jobs.

Scene configuration and filesystem output are deliberately separated:
``set_vse_render_settings`` only mutates the explicit scene's render settings,
while ``start_vse_render_job`` / ``get_vse_render_job`` /
``cancel_vse_render_job`` manage a detached Blender worker that writes into a
task-owned output directory.  No job writes over an existing directory, and no
job mutates the live Blender scene.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import uuid
from pathlib import Path

from dcc_mcp_core.skill import skill_exception, skill_success

from dcc_mcp_blender._vse_ops import (
    _fail,
    _media_dependencies,
    _scene_by_name,
    _strip_collection,
    _validate_range,
)

OUTPUT_FORMATS = frozenset({"FFMPEG", "PNG", "JPEG", "TIFF", "WAV"})
FFMPEG_FORMATS = frozenset({"MPEG4", "MKV", "MATROSKA", "AVI", "QUICKTIME", "WEBM"})
FFMPEG_CODECS = frozenset({"NONE", "H264", "MPEG4", "FFV1", "WEBM"})
AUDIO_CODECS = frozenset({"NONE", "AAC", "AC3", "FLAC", "MP2", "MP3", "OPUS", "PCM", "VORBIS"})
FFMPEG_AUDIO_BUILTIN = AUDIO_CODECS
JOBS = {}
LOCK = threading.RLock()
ACTIVE = frozenset({"running", "cancelling"})
MAX_JOBS = 8
MAX_STORED_LOGS = 8192


def _tail(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")[-MAX_STORED_LOGS:]
    except OSError:
        return ""


def _read_receipt(directory):
    path = Path(directory) / "result.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _persist(job):
    visible = {key: value for key, value in job.items() if key not in ("process", "thread")}
    try:
        path = Path(job["job_directory"]) / "status.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(visible, indent=2), encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass
    return visible


def _worker_script():
    """Return the inline worker script source (no local paths embedded)."""
    return r"""
import json
import sys
import wave
from pathlib import Path

import bpy

request = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
scene = bpy.data.scenes.get(request["scene_name"])
if scene is None:
    raise RuntimeError("Unknown scene: " + str(request["scene_name"]))
bpy.context.window.scene = scene

render = scene.render
start = int(request["start_frame"])
end = int(request["end_frame"])
if start >= end:
    raise RuntimeError("end_frame must be greater than start_frame")
scene.frame_start = start
scene.frame_end = end - 1
render.use_sequencer = True
if hasattr(render, "use_sequencer_override_scene_strip"):
    render.use_sequencer_override_scene_strip = True

output_format = request["output_format"]
output_dir = Path(request["output_directory"])
output_dir.mkdir(parents=True, exist_ok=False)
if request["audio_only"]:
    import time

    fps = render.fps / render.fps_base
    sample_rate = int(request["sample_rate"])
    channels = 2 if request["audio_channels"] == "STEREO" else 1
    target_frames = round((end - start) * (sample_rate / fps))
    # Use Blender's native audio mixer so VSE sound strips and scene audio are
    # mixed identically across Blender 4.x/5.x, independent of FFmpeg codecs.
    scene.frame_start = start
    scene.frame_end = end - 1
    raw_path = output_dir / (request["file_stem"] + ".raw-mix.wav")
    mixdown = bpy.ops.sound.mixdown(
        filepath=str(raw_path),
        container="WAV",
        codec="PCM",
        format="S16",
        mixrate=sample_rate,
        channels="STEREO" if request["audio_channels"] == "STEREO" else "MONO",
        split_channels=False,
        accuracy=1024,
    )
    if "FINISHED" not in mixdown:
        raise RuntimeError("Native audio mixdown failed: " + str(mixdown))
    # Blender 5.2 schedules the native mixer asynchronously; wait for the
    # artifact before readback instead of racing the output file.
    deadline = time.monotonic() + 10.0
    while not raw_path.is_file() and time.monotonic() < deadline:
        time.sleep(0.05)
    with wave.open(str(raw_path), "rb") as handle:
        if handle.getframerate() != sample_rate:
            raise RuntimeError("Native mixdown sample rate mismatch")
        native_channels = handle.getnchannels()
        native_frames = handle.getnframes()
        pcm = handle.readframes(native_frames)
    sample_width = 2
    frame_bytes = sample_width * native_channels
    native = memoryview(pcm)
    if native_channels > channels:
        # Keep the first channels interleaved samples of each frame.
        selected = [bytes(native[offset:offset + channels * sample_width])
                    for offset in range(0, len(native), frame_bytes)]
        native = memoryview(b"".join(selected))
    elif native_channels < channels:
        native = memoryview(b"".join(
            bytes(native[offset:offset + frame_bytes]) * channels
            for offset in range(0, len(native), frame_bytes)
        ))
    target_bytes = target_frames * channels * sample_width
    trimmed = bytes(native[:target_bytes])
    if len(trimmed) < target_bytes:
        trimmed += b"\x00" * (target_bytes - len(trimmed))
    raw_path.unlink()
    destination = output_dir / (request["file_stem"] + ".wav")
    with wave.open(str(destination), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(sample_width)
        handle.setframerate(sample_rate)
        handle.writeframes(trimmed)
else:
    settings = render.image_settings
    if hasattr(settings, "media_type"):
        settings.media_type = "VIDEO" if output_format == "FFMPEG" else "IMAGE"
    settings.file_format = output_format
    if output_format == "FFMPEG":
        ffmpeg = render.ffmpeg
        ffmpeg.format = request["ffmpeg_format"]
        ffmpeg.codec = request["ffmpeg_codec"]
        ffmpeg.audio_codec = request["audio_codec"]
        ffmpeg.audio_bitrate = int(request["audio_bitrate"])
        ffmpeg.audio_mixrate = int(request["sample_rate"])
        ffmpeg.audio_channels = request["audio_channels"]
    render.filepath = str(output_dir / (request["file_stem"] + "."))
    outcome = bpy.ops.render.render(animation=True)
    if "FINISHED" not in outcome:
        raise RuntimeError("VSE animation render failed: " + str(outcome))

files = sorted(
    ({"name": item.name, "bytes": item.stat().st_size}
     for item in output_dir.iterdir() if item.is_file()),
    key=lambda entry: entry["name"],
)
result = {
    "status": "completed",
    "scene_name": scene.name,
    "start_frame": start,
    "end_frame": end,
    "output_format": "WAV" if request["audio_only"] else output_format,
    "audio_only": bool(request["audio_only"]),
    "output_directory": str(output_dir),
    "files": files,
    "file_count": len(files),
}
(Path(request["job_directory"]) / "result.json").write_text(
    json.dumps(result, indent=2), encoding="utf-8"
)
"""


def _supported_enum_values(enum_property):
    """Read RNA enum identifiers without mutating a live scene."""
    if enum_property is None:
        return None
    try:
        items = enum_property.enum_items
        if items is None:
            return None
        return {str(item.identifier) for item in items}
    except (AttributeError, TypeError):
        return None


def _rna_property(owner, name):
    """Look up an RNA property by identifier (getattr returns None on RNA collections)."""
    properties = getattr(getattr(owner, "bl_rna", None), "properties", None)
    if properties is None:
        return None
    try:
        return properties.get(name)
    except (AttributeError, TypeError):
        return None


def _validate_format_capability(scene, resolved_format, ffmpeg_format=None, ffmpeg_codec=None, audio_codec=None):
    """Validate output settings against read-only RNA enums, never writing to the scene."""
    # Native WAV mixdown bypasses ImageFormatSettings.file_format entirely.
    if resolved_format == "WAV":
        return
    settings = scene.render.image_settings
    formats = _supported_enum_values(_rna_property(settings, "file_format"))
    if formats is not None and resolved_format not in formats:
        raise ValueError("unsupported output_format on this host: {}".format(resolved_format))
    if hasattr(settings, "media_type"):
        media_types = _supported_enum_values(_rna_property(settings, "media_type"))
        expected = "VIDEO" if resolved_format == "FFMPEG" else "IMAGE"
        if media_types is not None and expected not in media_types:
            raise ValueError("unsupported media_type on this host: {}".format(expected))
    if resolved_format == "FFMPEG":
        ffmpeg = scene.render.ffmpeg
        checks = (
            ("ffmpeg_format", "format", ffmpeg_format),
            ("ffmpeg_codec", "codec", ffmpeg_codec),
            ("audio_codec", "audio_codec", audio_codec),
        )
        for label, prop_name, value in checks:
            if value is None:
                continue
            allowed = _supported_enum_values(_rna_property(ffmpeg, prop_name))
            if allowed is not None and value not in allowed:
                raise ValueError("unsupported {} on this host: {}".format(label, value))


def _resolve_output_format(scene, output_format, audio_only):
    if audio_only:
        return "WAV"
    return output_format or str(scene.render.image_settings.file_format)


def set_vse_render_settings(
    scene_name=None,
    start_frame=None,
    end_frame=None,
    output_format=None,
    use_sequencer=None,
    audio_only=False,
    ffmpeg_format=None,
    ffmpeg_codec=None,
    audio_codec=None,
    audio_bitrate=None,
    sample_rate=None,
    audio_channels=None,
    output_directory=None,
    file_stem=None,
):
    """Configure VSE render settings on an explicit scene without writing files."""
    try:
        import bpy

        scene = _scene_by_name(bpy, scene_name)
        render = scene.render
        start = int(scene.frame_start if start_frame is None else start_frame)
        end = int(scene.frame_end + 1 if end_frame is None else end_frame)
        _validate_range(scene, start, end, 1)
        resolved_format = _resolve_output_format(scene, output_format, bool(audio_only))
        if resolved_format not in OUTPUT_FORMATS:
            raise ValueError("unsupported output_format: {}".format(resolved_format))
        if audio_only and (sample_rate is not None or audio_channels is not None):
            raise ValueError("sample_rate and audio_channels are not supported with audio_only")
        if output_directory is not None and not str(output_directory).strip():
            raise ValueError("output_directory must be a nonempty path")
        if file_stem is not None and ("/" in str(file_stem) or "\\" in str(file_stem)):
            raise ValueError("file_stem must not contain path separators")
        if sample_rate is not None and int(sample_rate) not in (44100, 48000):
            raise ValueError("sample_rate must be 44100 or 48000")
        if audio_channels is not None and int(audio_channels) not in (1, 2):
            raise ValueError("audio_channels must be 1 or 2")
        if audio_bitrate is not None:
            try:
                int(audio_bitrate)
            except (TypeError, ValueError):
                raise ValueError("audio_bitrate must be an integer in kbps")
        if end - start > int(render.fps / render.fps_base * 60):
            raise ValueError("export range exceeds the 60-second bound")

        ffmpeg = render.ffmpeg
        resolved = {"ffmpeg_format": None, "ffmpeg_codec": None, "audio_codec": None}
        if resolved_format == "FFMPEG":
            fmt = ffmpeg_format or (str(ffmpeg.format) if hasattr(ffmpeg, "format") else "MPEG4")
            codec = ffmpeg_codec or (str(ffmpeg.codec) if hasattr(ffmpeg, "codec") else "H264")
            acodec = audio_codec or (str(ffmpeg.audio_codec) if hasattr(ffmpeg, "audio_codec") else "NONE")
            if fmt not in FFMPEG_FORMATS:
                raise ValueError("unsupported ffmpeg_format: {}".format(fmt))
            if codec not in FFMPEG_CODECS:
                raise ValueError("unsupported ffmpeg_codec: {}".format(codec))
            if acodec not in AUDIO_CODECS:
                raise ValueError("unsupported audio_codec: {}".format(acodec))
            fmt = "MKV" if fmt == "MATROSKA" else fmt
            resolved = {
                "ffmpeg_format": fmt,
                "ffmpeg_codec": "NONE" if bool(audio_only) else codec,
                "audio_codec": acodec,
            }
        _validate_format_capability(
            scene,
            resolved_format,
            ffmpeg_format=resolved["ffmpeg_format"],
            ffmpeg_codec=resolved["ffmpeg_codec"],
            audio_codec=resolved["audio_codec"],
        )

        settings = render.image_settings
        # Native WAV mixdown does not map to an ImageFormatSettings enum.
        if resolved_format != "WAV":
            if hasattr(settings, "media_type"):
                settings.media_type = "VIDEO" if resolved_format == "FFMPEG" else "IMAGE"
            settings.file_format = resolved_format
        render.use_sequencer = True if use_sequencer is None else bool(use_sequencer)
        scene.frame_start = start
        scene.frame_end = end - 1
        if output_directory is not None:
            stem = str(file_stem or "sequence")
            render.filepath = str(Path(str(output_directory)) / (stem + "."))

        if resolved_format == "FFMPEG":
            ffmpeg.format = resolved["ffmpeg_format"]
            ffmpeg.codec = resolved["ffmpeg_codec"]
            ffmpeg.audio_codec = resolved["audio_codec"]
            if audio_bitrate is not None:
                ffmpeg.audio_bitrate = int(audio_bitrate)
            if sample_rate is not None:
                ffmpeg.audio_mixrate = int(sample_rate)
            if audio_channels is not None:
                ffmpeg.audio_channels = "MONO" if int(audio_channels) == 1 else "STEREO"

        return skill_success(
            "VSE render settings configured",
            scene_name=scene.name,
            start_frame=start,
            end_frame=end,
            output_format=resolved_format,
            use_sequencer=bool(render.use_sequencer),
            audio_only=bool(audio_only),
            ffmpeg_format=str(resolved["ffmpeg_format"] or getattr(ffmpeg, "format", "")),
            ffmpeg_codec=str(resolved["ffmpeg_codec"] or getattr(ffmpeg, "codec", "")),
            audio_codec=str(resolved["audio_codec"] or getattr(ffmpeg, "audio_codec", "")),
            blender_version=[int(part) for part in bpy.app.version],
        )
    except (LookupError, ValueError, RuntimeError, TypeError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="VSE render settings could not be configured")


def _public_job(job):
    return {key: value for key, value in job.items() if key not in ("process", "thread")}


def _finalize(job):
    with LOCK:
        receipt = _read_receipt(job["job_directory"])
        stdout = _tail(job["stdout_path"])
        stderr = _tail(job["stderr_path"])
        if job["status"] == "running":
            if receipt and receipt.get("status") == "completed":
                job["status"] = "completed"
                job["result"] = receipt
            else:
                job["status"] = "failed"
                job["error"] = (stderr or stdout or "Worker exited without a completion receipt").strip()
        job["stdout_tail"] = stdout
        job["stderr_tail"] = stderr
        _persist(job)
        return _public_job(job)


def _stop_process(process):
    try:
        process.terminate()
        process.wait(timeout=5)
    except Exception:
        try:
            process.kill()
            process.wait(timeout=5)
        except Exception:
            pass


def _watch(job, timeout_seconds, stderr=None):
    process = job["process"]
    try:
        code = process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        with LOCK:
            if job["status"] in ACTIVE:
                job["status"] = "timed_out"
        _stop_process(process)
        if stderr is None:
            try:
                stderr = process.communicate(timeout=1)[1] or b""
            except Exception:
                stderr = b""
    else:
        with LOCK:
            job["returncode"] = code
    if stderr:
        try:
            Path(job["stderr_path"]).write_bytes(stderr)
        except OSError:
            pass
    _finalize(job)


def start_vse_render_job(
    job_directory,
    scene_name=None,
    start_frame=None,
    end_frame=None,
    output_format=None,
    audio_only=False,
    ffmpeg_format=None,
    ffmpeg_codec=None,
    audio_codec=None,
    audio_bitrate=None,
    sample_rate=48000,
    audio_channels=2,
    file_stem="sequence",
    timeout_seconds=120,
):
    """Start a detached, isolated VSE render/export job for a saved scene."""
    try:
        import bpy

        if not isinstance(job_directory, str) or not job_directory.strip():
            raise ValueError("job_directory is required")
        if not 1 <= int(timeout_seconds) <= 600:
            raise ValueError("timeout_seconds must be 1..600")
        if int(sample_rate) not in (44100, 48000):
            raise ValueError("sample_rate must be 44100 or 48000")
        if int(audio_channels) not in (1, 2):
            raise ValueError("audio_channels must be 1 or 2")
        scene = _scene_by_name(bpy, scene_name)
        if scene.library is not None:
            raise ValueError("linked scenes are not supported")
        editor = getattr(scene, "sequence_editor", None)
        if editor is None or not list(_strip_collection(editor)):
            raise ValueError("scene has no VSE strips")
        deps = _media_dependencies(bpy, scene, _strip_collection(editor))
        if deps["missing_count"]:
            return _fail(
                "MissingMedia",
                "Sequence references missing media",
                missing_media=deps["missing"],
                missing_media_count=deps["missing_count"],
            )
        blend_path = getattr(bpy.data, "filepath", "")
        if not blend_path or not Path(bpy.path.abspath(blend_path)).is_file():
            raise ValueError("blend file must be saved before an isolated render job")

        start = int(scene.frame_start if start_frame is None else start_frame)
        end = int(scene.frame_end + 1 if end_frame is None else end_frame)
        _validate_range(scene, start, end, 1)
        resolved_format = _resolve_output_format(scene, output_format, bool(audio_only))
        if resolved_format not in OUTPUT_FORMATS:
            raise ValueError("unsupported output_format: {}".format(resolved_format))
        if end - start > int(scene.render.fps / scene.render.fps_base * 60):
            raise ValueError("export range exceeds the 60-second bound")
        fmt = ffmpeg_format or "MPEG4"
        codec = ffmpeg_codec or "H264"
        acodec = audio_codec or ("AAC" if bool(audio_only) else "NONE")
        if fmt not in FFMPEG_FORMATS or codec not in FFMPEG_CODECS or acodec not in FFMPEG_AUDIO_BUILTIN:
            raise ValueError("unsupported FFmpeg settings")
        fmt = "MKV" if fmt == "MATROSKA" else fmt
        if not isinstance(file_stem, str) or not file_stem or "/" in file_stem or "\\" in file_stem:
            raise ValueError("file_stem must be a plain filename stem")
        # Verify the host accepts the requested settings without touching the live scene.
        _validate_format_capability(scene, resolved_format, ffmpeg_format=fmt, ffmpeg_codec=codec, audio_codec=acodec)

        root = Path(job_directory).resolve()
        if root.exists() and any(root.iterdir()):
            raise ValueError("job_directory must not exist or must be empty")
        root.mkdir(parents=True, exist_ok=True)
        output_dir = root / "output"
        request = {
            "job_id": uuid.uuid4().hex,
            "scene_name": scene.name,
            "start_frame": start,
            "end_frame": end,
            "output_format": resolved_format,
            "audio_only": bool(audio_only),
            "ffmpeg_format": fmt,
            "ffmpeg_codec": codec,
            "audio_codec": acodec,
            "audio_bitrate": 192 if audio_bitrate is None else int(audio_bitrate),
            "sample_rate": int(sample_rate),
            "audio_channels": "MONO" if int(audio_channels) == 1 else "STEREO",
            "file_stem": file_stem,
            "output_directory": str(output_dir),
            "job_directory": str(root),
            "scene_path": str(Path(bpy.path.abspath(blend_path))),
        }
        request_path = root / "request.json"
        request_path.write_text(json.dumps(request, indent=2), encoding="utf-8")
        script_path = root / "worker.py"
        script_path.write_text(_worker_script(), encoding="utf-8")
        stdout_path = root / "stdout.log"
        stderr_path = root / "stderr.log"
        # Resolve before Popen(cwd=root) so a relative binary_path cannot break.
        blender = Path(bpy.app.binary_path).resolve()
        if not blender.is_file():
            raise RuntimeError("Blender executable is unavailable")
        # The saved .blend is loaded before --python so the worker script sees
        # the persisted scene rather than live unsaved edits.
        cmd = [
            str(blender),
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
        ]
        if request["scene_path"]:
            cmd.append(request["scene_path"])
        cmd.extend(["--python", str(script_path), "--", str(request_path)])

        with LOCK:
            active = sum(1 for item in JOBS.values() if item["status"] in ACTIVE)
            if active >= MAX_JOBS:
                raise ValueError("too many active VSE render jobs")
            stdout = stdout_path.open("w", encoding="utf-8")
            try:
                process = subprocess.Popen(
                    cmd,
                    stdout=stdout,
                    stderr=subprocess.PIPE,
                    cwd=str(root),
                    env=dict(os.environ),
                )
            except Exception:
                stdout.close()
                raise
            job = {
                "job_id": request["job_id"],
                "status": "running",
                "scene_name": scene.name,
                "start_frame": start,
                "end_frame": end,
                "output_format": resolved_format,
                "audio_only": bool(audio_only),
                "job_directory": str(root),
                "stdout_path": str(stdout_path),
                "stderr_path": str(stderr_path),
                "process": process,
                "thread": None,
            }
            JOBS[job["job_id"]] = job

            def _run():
                try:
                    try:
                        stderr = process.communicate(timeout=int(timeout_seconds))[1] or b""
                    except subprocess.TimeoutExpired:
                        with LOCK:
                            if job["status"] in ACTIVE:
                                job["status"] = "timed_out"
                        _stop_process(process)
                        try:
                            stderr = process.communicate(timeout=1)[1] or b""
                        except Exception:
                            stderr = b""
                    _watch(job, int(timeout_seconds), stderr=stderr)
                finally:
                    stdout.close()

            thread = threading.Thread(target=_run, name="vse-render-{}".format(job["job_id"][:8]))
            thread.daemon = True
            job["thread"] = thread
            thread.start()
            _persist(job)
            return skill_success("VSE render job started", **_public_job(job))
    except (LookupError, ValueError, RuntimeError, TypeError, OSError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="VSE render job could not be started")


def get_vse_render_job(job_id):
    """Read the status of an owned VSE render job."""
    if not isinstance(job_id, str) or not job_id.strip():
        return _fail("ValueError", "job_id is required")
    with LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return _fail("LookupError", "Unknown VSE render job: {}".format(job_id))
        if job["status"] in ACTIVE and job["process"].poll() is not None:
            _finalize(job)
        return skill_success("VSE render job status", **_public_job(job))


def cancel_vse_render_job(job_id):
    """Terminate only an owned running VSE render job."""
    if not isinstance(job_id, str) or not job_id.strip():
        return _fail("ValueError", "job_id is required")
    with LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return _fail("LookupError", "Unknown VSE render job: {}".format(job_id))
        if job["status"] not in ACTIVE:
            return skill_success("VSE render job already terminal", **_public_job(job))
        process = job["process"]
        job["status"] = "cancelling"
    _stop_process(process)
    with LOCK:
        if job["status"] == "cancelling":
            job["status"] = "cancelled"
    return skill_success("VSE render job cancelled", **_finalize(job))
