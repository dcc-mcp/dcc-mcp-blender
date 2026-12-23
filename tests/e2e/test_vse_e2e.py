"""Real headless Blender E2E tests for Video Sequencer strips and exports."""

from __future__ import annotations

import struct
import time
import wave
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy")
pytestmark = pytest.mark.e2e

from dcc_mcp_blender._vse_ops import (  # noqa: E402
    create_sequence_editor,
    create_vse_strips,
    get_sequence_editor,
    get_vse_timeline,
    remove_vse_strip,
    update_vse_strip,
)
from dcc_mcp_blender._vse_render_ops import (  # noqa: E402
    JOBS,
    cancel_vse_render_job,
    get_vse_render_job,
    set_vse_render_settings,
    start_vse_render_job,
)


def _reset_scene():
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 60
    if scene.sequence_editor is not None:
        collection = getattr(scene.sequence_editor, "strips", None)
        if collection is None:
            collection = getattr(scene.sequence_editor, "sequences", None)
        if collection is not None:
            while len(collection):
                try:
                    collection.remove(collection[0])
                except RuntimeError:
                    # Effect strips can be auto-removed with their inputs.
                    if not len(collection):
                        break
                    raise
        else:
            scene.sequence_editor_clear()
    return scene


def _timeline_names(scene):
    result = get_vse_timeline(scene_name=scene.name)
    assert result["success"], result
    return [
        (item["name"], item["channel"], item["frame_start"], item["frame_end"]) for item in result["context"]["strips"]
    ]


def _wait(job_id, timeout=60.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = get_vse_render_job(job_id)
        assert status["success"], status
        if status["context"]["status"] != "running":
            return status["context"]
        time.sleep(0.25)
    return get_vse_render_job(job_id)["context"]


def test_explicit_editor_and_deterministic_strip_timeline():
    _reset_scene()
    scene = _reset_scene()
    editor = create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=60)
    assert editor["success"], editor
    assert editor["context"]["frame_end"] == 60

    created = create_vse_strips(
        [
            {
                "name": "b",
                "type": "IMAGE",
                "filepath": "/missing/b.png",
                "frame_start": 11,
                "frame_end": 21,
                "channel": 1,
            },
            {
                "name": "a",
                "type": "IMAGE",
                "filepath": "/missing/a.png",
                "frame_start": 1,
                "frame_end": 11,
                "channel": 1,
            },
            {
                "name": "s",
                "type": "SOUND",
                "filepath": "/missing/s.wav",
                "frame_start": 1,
                "frame_end": 21,
                "channel": 3,
                "volume": 0.75,
                "pan": -0.25,
            },
            {
                "name": "fade",
                "type": "EFFECT",
                "effect_type": "CROSS",
                "input1_name": "a",
                "input2_name": "b",
                "frame_start": 11,
                "frame_end": 21,
                "channel": 2,
            },
            {
                "name": "color",
                "type": "EFFECT",
                "effect_type": "COLOR",
                "frame_start": 1,
                "frame_end": 11,
                "channel": 4,
            },
        ],
        scene_name=scene.name,
    )
    assert created["success"], created
    assert created["context"]["missing_media_count"] == 3

    timeline = get_vse_timeline(scene_name=scene.name)
    assert timeline["success"], timeline
    strips = timeline["context"]["strips"]
    names = [item["name"] for item in strips]
    assert names == sorted(names) or [item["channel"] for item in strips] == sorted(item["channel"] for item in strips)
    assert ("a", 1, 1, 11) in _timeline_names(scene)
    assert ("b", 1, 11, 21) in _timeline_names(scene)
    assert timeline["context"]["missing_media_count"] == 3
    assert timeline["context"]["strip_collection_api"] in {"strips", "sequences"}
    assert isinstance(timeline["context"]["blender_version"], list)

    inspector = get_sequence_editor(scene_name=scene.name)
    assert inspector["success"], inspector
    assert inspector["context"]["strip_count"] == len(strips)


def test_frame_overlap_is_rejected_without_partial_mutation():
    scene = _reset_scene()
    create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=60)
    first = create_vse_strips(
        [{"name": "a", "type": "IMAGE", "filepath": "/missing/a.png", "frame_start": 1, "frame_end": 11, "channel": 1}],
        scene_name=scene.name,
    )
    assert first["success"], first

    overlap = create_vse_strips(
        [
            {
                "name": "ok",
                "type": "IMAGE",
                "filepath": "/missing/ok.png",
                "frame_start": 21,
                "frame_end": 31,
                "channel": 1,
            },
            {
                "name": "bad",
                "type": "IMAGE",
                "filepath": "/missing/bad.png",
                "frame_start": 5,
                "frame_end": 9,
                "channel": 1,
            },
        ],
        scene_name=scene.name,
    )
    assert overlap["success"] is False
    assert overlap["error"] == "ValueError"
    assert "overlap" in overlap["message"]
    assert ("a", 1, 1, 11) in _timeline_names(scene)

    assert create_vse_strips(
        [
            {
                "name": "c",
                "type": "IMAGE",
                "filepath": "/missing/c.png",
                "frame_start": 21,
                "frame_end": 31,
                "channel": 1,
            }
        ],
        scene_name=scene.name,
    )["success"]
    moved = update_vse_strip(scene_name=scene.name, strip_name="a", frame_start=15, frame_end=25)
    assert moved["success"] is False
    assert "overlap" in moved["message"]

    same_channel_batch = create_vse_strips(
        [
            {
                "name": "x",
                "type": "IMAGE",
                "filepath": "/missing/x.png",
                "frame_start": 21,
                "frame_end": 31,
                "channel": 2,
            },
            {
                "name": "y",
                "type": "IMAGE",
                "filepath": "/missing/y.png",
                "frame_start": 25,
                "frame_end": 35,
                "channel": 2,
            },
        ],
        scene_name=scene.name,
    )
    assert same_channel_batch["success"] is False
    assert ("a", 1, 1, 11) in _timeline_names(scene)


def test_missing_media_report_and_effect_dependency_guard():
    scene = _reset_scene()
    create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=60)
    made = create_vse_strips(
        [
            {
                "name": "a",
                "type": "IMAGE",
                "filepath": "/missing/a.png",
                "frame_start": 1,
                "frame_end": 11,
                "channel": 1,
            },
            {
                "name": "b",
                "type": "IMAGE",
                "filepath": "/missing/b.png",
                "frame_start": 11,
                "frame_end": 21,
                "channel": 1,
            },
            {
                "name": "fade",
                "type": "EFFECT",
                "effect_type": "CROSS",
                "input1_name": "a",
                "input2_name": "b",
                "frame_start": 11,
                "frame_end": 21,
                "channel": 2,
            },
        ],
        scene_name=scene.name,
    )
    assert made["success"], made
    timeline = get_vse_timeline(scene_name=scene.name)
    assert timeline["context"]["missing_media_count"] == 2
    assert {entry["strip_name"] for entry in timeline["context"]["missing_media"]} == {"a", "b"}

    blocked = remove_vse_strip(scene_name=scene.name, strip_name="a")
    assert blocked["success"] is False
    assert "referenced by effects" in blocked["message"]

    export = start_vse_render_job(
        str(Path(bpy.path.abspath("//")) / "vse_missing_job"), scene_name=scene.name, output_format="PNG"
    )
    assert export["success"] is False
    assert export["error"] == "MissingMedia"


def test_settings_and_isolated_png_and_audio_only_exports(tmp_path):
    scene = _reset_scene()
    create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=3)
    color = create_vse_strips(
        [{"name": "color", "type": "EFFECT", "effect_type": "COLOR", "frame_start": 1, "frame_end": 4, "channel": 1}],
        scene_name=scene.name,
    )
    assert color["success"], color

    settings = set_vse_render_settings(
        scene_name=scene.name,
        start_frame=1,
        end_frame=3,
        output_format="PNG",
        output_directory=str(tmp_path / "out"),
        file_stem="frame",
    )
    assert settings["success"], settings
    assert scene.render.use_sequencer is True
    assert (scene.frame_start, scene.frame_end) == (1, 2)
    assert scene.render.image_settings.file_format == "PNG"

    blend_path = tmp_path / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    before_job = scene.render.image_settings.file_format

    png_job = start_vse_render_job(
        str(tmp_path / "png_job"),
        scene_name=scene.name,
        start_frame=1,
        end_frame=3,
        output_format="PNG",
        file_stem="frame",
        timeout_seconds=60,
    )
    assert png_job["success"], png_job
    assert scene.render.image_settings.file_format == before_job
    JOBS[png_job["context"]["job_id"]]["thread"].join(timeout=60)
    final = _wait(png_job["context"]["job_id"])
    assert final["status"] == "completed", final.get("stderr_tail", "")[-2000:]
    assert final["result"]["file_count"] == 2
    assert all(item["bytes"] > 0 for item in final["result"]["files"])

    # Swap to a real sound strip for an audio-only isolated export.
    remove_vse_strip(scene_name=scene.name, strip_name="color")
    create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=10)
    wave_path = tmp_path / "tone.wav"
    with wave.open(str(wave_path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(48000)
        handle.writeframes(b"".join(struct.pack("<hh", 0, 0) for _ in range(4800)))
    sound = create_vse_strips(
        [{"name": "snd", "type": "SOUND", "filepath": str(wave_path), "frame_start": 1, "frame_end": 4, "channel": 1}],
        scene_name=scene.name,
    )
    assert sound["success"], sound
    assert sound["context"]["missing_media_count"] == 0
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
    before_audio_job = scene.render.image_settings.file_format

    audio_job = start_vse_render_job(
        str(tmp_path / "audio_job"),
        scene_name=scene.name,
        start_frame=1,
        end_frame=3,
        audio_only=True,
        timeout_seconds=60,
    )
    assert audio_job["success"], audio_job
    assert scene.render.image_settings.file_format == before_audio_job
    JOBS[audio_job["context"]["job_id"]]["thread"].join(timeout=60)
    audio_final = _wait(audio_job["context"]["job_id"])
    assert audio_final["status"] == "completed", (
        audio_final.get("error"),
        audio_final.get("stderr_tail", "")[-2000:],
        audio_final.get("stdout_tail", "")[-2000:],
    )
    assert audio_final["result"]["audio_only"] is True
    assert audio_final["result"]["file_count"] == 1
    assert audio_final["result"]["files"][0]["name"].endswith(".wav")
    wav_path = Path(audio_job["context"]["job_directory"]) / "output" / audio_final["result"]["files"][0]["name"]
    with wave.open(str(wav_path), "rb") as handle:
        assert handle.getnchannels() == 2
        assert handle.getframerate() == 48000
        assert 0 < handle.getnframes() <= 4800


def test_cancel_owned_job_and_version_surface(tmp_path):
    scene = _reset_scene()
    create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=3)
    color = create_vse_strips(
        [{"name": "color", "type": "EFFECT", "effect_type": "COLOR", "frame_start": 1, "frame_end": 4, "channel": 1}],
        scene_name=scene.name,
    )
    assert color["success"], color
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "scene.blend"))
    job = start_vse_render_job(str(tmp_path / "job"), scene_name=scene.name, output_format="PNG", timeout_seconds=60)
    assert job["success"], job
    cancelled = cancel_vse_render_job(job["context"]["job_id"])
    assert cancelled["success"], cancelled
    assert cancelled["context"]["status"] == "cancelled"
    assert get_vse_render_job("unknown-id")["error"] == "LookupError"
    assert JOBS[job["context"]["job_id"]]["status"] == "cancelled"
    assert len(get_vse_timeline(scene_name=scene.name)["context"]["blender_version"]) >= 2


def test_cyclic_effect_batch_is_rejected_without_partial_mutation():
    scene = _reset_scene()
    create_sequence_editor(scene_name=scene.name, frame_start=1, frame_end=60)
    cyclic = create_vse_strips(
        [
            {
                "name": "a",
                "type": "EFFECT",
                "effect_type": "COLOR",
                "frame_start": 1,
                "frame_end": 11,
                "channel": 1,
            },
            {
                "name": "e1",
                "type": "EFFECT",
                "effect_type": "CROSS",
                "input1_name": "e2",
                "input2_name": "a",
                "frame_start": 11,
                "frame_end": 21,
                "channel": 2,
            },
            {
                "name": "e2",
                "type": "EFFECT",
                "effect_type": "CROSS",
                "input1_name": "e1",
                "input2_name": "a",
                "frame_start": 21,
                "frame_end": 31,
                "channel": 2,
            },
        ],
        scene_name=scene.name,
    )
    assert cyclic["success"] is False
    assert "cyclic" in cyclic["message"]
    assert _timeline_names(scene) == []
