"""Offline contract tests for the Video Sequencer ops modules."""

from __future__ import annotations

from dcc_mcp_blender import _vse_ops as ops
from dcc_mcp_blender import _vse_render_ops as render_ops


def test_strip_types_and_effects_cover_vse_domains():
    assert {"MOVIE", "IMAGE", "SCENE", "MOVIECLIP", "SOUND", "META", "EFFECT"} <= ops.STRIP_TYPES
    assert {"CROSS", "GAMMA_CROSS", "COLOR", "SPEED", "MULTICAM", "ADJUSTMENT"} <= ops.EFFECT_TYPES
    assert render_ops.OUTPUT_FORMATS == frozenset({"FFMPEG", "PNG", "JPEG", "TIFF"})


def test_validate_range_rejects_inverted_and_out_of_scene():
    class Scene:
        frame_end = 100

    try:
        ops._validate_range(Scene(), 10, 10, 1)
        assert False, "expected inverted range to fail"
    except ValueError:
        pass
    try:
        ops._validate_range(Scene(), 1, 105, 1)
        assert False, "expected out-of-scene range to fail"
    except ValueError:
        pass
    ops._validate_range(Scene(), 1, 101, 1)


def test_overlap_uses_half_open_frames_and_channel():
    class Strip:
        def __init__(self, name, start, end, channel):
            self.name = name
            self.frame_final_start = start
            self.frame_final_end = end
            self.channel = channel

    a = Strip("a", 1, 11, 1)
    assert ops._overlaps(a, 11, 21, 1, set()) is False
    assert ops._overlaps(a, 10, 21, 1, set()) is True
    assert ops._overlaps(a, 5, 9, 2, set()) is False
    assert ops._overlaps(a, 5, 9, 1, {"a"}) is False


def test_media_entries_resolve_image_elements_and_sound_paths():
    class Element:
        filename = "frame.png"

    class ImageStrip:
        type = "IMAGE"
        directory = "//media/"
        elements = [Element()]

    class SoundStrip:
        type = "SOUND"
        directory = ""
        elements = []

        class sound:
            filepath = "//audio/mix.wav"

    image_entries = ops._media_entries(None, None, ImageStrip())
    sound_entries = ops._media_entries(None, None, SoundStrip())
    assert len(image_entries) == 1 and image_entries[0].replace("\\", "/").endswith("media/frame.png")
    assert len(sound_entries) == 1 and sound_entries[0].replace("\\", "/").endswith("audio/mix.wav")


def test_fail_includes_error_code_without_duplicate_message():
    result = ops._fail("ValueError", "bad range")
    assert result["success"] is False
    assert result["error"] == "ValueError"
    assert result["message"] == "bad range"


def test_worker_script_uses_media_type_and_audio_only_codec():
    source = render_ops._worker_script()
    assert 'settings.media_type = "VIDEO" if output_format == "FFMPEG" else "IMAGE"' in source
    assert 'ffmpeg.codec = "NONE"' in source
    assert 'key=lambda entry: entry["name"]' in source
