"""Offline contract tests for the Video Sequencer ops modules."""

from __future__ import annotations

from dcc_mcp_blender import _vse_ops as ops
from dcc_mcp_blender import _vse_render_ops as render_ops


def test_strip_types_and_effects_cover_vse_domains():
    assert {"MOVIE", "IMAGE", "SCENE", "MOVIECLIP", "SOUND", "META", "EFFECT"} <= ops.STRIP_TYPES
    assert {"CROSS", "GAMMA_CROSS", "COLOR", "SPEED", "MULTICAM", "ADJUSTMENT"} <= ops.EFFECT_TYPES
    assert render_ops.OUTPUT_FORMATS == frozenset({"FFMPEG", "PNG", "JPEG", "TIFF", "WAV"})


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
        name = "image"
        type = "IMAGE"
        directory = "//media/"
        elements = [Element()]

    class SoundStrip:
        name = "sound"
        type = "SOUND"
        directory = ""
        elements = []

        class sound:
            filepath = "//audio/mix.wav"

    image_entries = ops._media_entries(None, None, ImageStrip())
    sound_entries = ops._media_entries(None, None, SoundStrip())
    assert len(image_entries) == 1 and image_entries[0][0] == "image"
    assert image_entries[0][1].replace("\\", "/").endswith("media/frame.png")
    assert len(sound_entries) == 1 and sound_entries[0][0] == "sound"
    assert sound_entries[0][1].replace("\\", "/").endswith("audio/mix.wav")


def test_fail_includes_error_code_without_duplicate_message():
    result = ops._fail("ValueError", "bad range")
    assert result["success"] is False
    assert result["error"] == "ValueError"
    assert result["message"] == "bad range"


def test_worker_script_uses_native_mixdown_for_audio_only():
    source = render_ops._worker_script()
    assert "bpy.ops.sound.mixdown(" in source
    assert 'settings.media_type = "VIDEO" if output_format == "FFMPEG" else "IMAGE"' in source
    assert 'key=lambda entry: entry["name"]' in source


def test_new_effect_kwargs_adapt_to_host_signature():
    class RNAFunction:
        def __init__(self, names):
            self.parameters = [type("Param", (), {"identifier": name})() for name in names]

    class Collection:
        def __init__(self, names):
            self.bl_rna = type("RNA", (), {"functions": {"new_effect": RNAFunction(names)}})()

    keyword = Collection(["name", "type", "channel", "frame_start", "length", "input1", "input2"])
    assert ops._new_effect_kwargs(keyword, "CROSS", 2, 11, 21, "a", "b") == {
        "name": "",
        "type": "CROSS",
        "channel": 2,
        "frame_start": 11,
        "length": 10,
        "input1": "a",
        "input2": "b",
    }
    positional = Collection(["name", "type", "channel", "frame_start", "frame_end", "input1", "input2"])
    assert ops._new_effect_kwargs(positional, "COLOR", 1, 1, 11, None, None) == {
        "name": "",
        "type": "COLOR",
        "channel": 1,
        "frame_start": 1,
        "frame_end": 11,
    }
    legacy = Collection(["name", "type", "channel", "frame_start", "frame_end", "seq1", "seq2"])
    assert ops._new_effect_kwargs(legacy, "CROSS", 2, 1, 11, "a", "b") == {
        "name": "",
        "type": "CROSS",
        "channel": 2,
        "frame_start": 1,
        "frame_end": 11,
        "seq1": "a",
        "seq2": "b",
    }


def test_validate_format_capability_rejects_unsupported_enum_without_writing():
    import pytest

    class Property:
        def __init__(self, identifiers):
            self.enum_items = [type("Item", (), {"identifier": item})() for item in identifiers]

    properties = {"file_format": Property(["PNG", "FFMPEG"])}

    class Settings:
        bl_rna = type("RNA", (), {"properties": properties})()

    class Render:
        image_settings = Settings()

    class Scene:
        render = Render()

    scene = Scene()
    render_ops._validate_format_capability(scene, "PNG")
    with pytest.raises(ValueError, match="unsupported output_format"):
        render_ops._validate_format_capability(scene, "TIFF")


def test_rna_property_lookup_uses_mapping_get():
    class Prop:
        enum_items = [type("Item", (), {"identifier": "PNG"})()]

    class Mapping(dict):
        pass

    class Settings:
        bl_rna = type("RNA", (), {"properties": Mapping(file_format=Prop())})()

    assert render_ops._rna_property(Settings(), "file_format") is not None
    assert render_ops._rna_property(Settings(), "missing") is None
    assert render_ops._supported_enum_values(render_ops._rna_property(Settings(), "file_format")) == {"PNG"}


def test_audio_only_skips_image_format_assignment():
    class Settings:
        media_type = "IMAGE"
        file_format = "PNG"

        def __setattr__(self, key, value):
            if key == "file_format" and value == "WAV":
                raise ValueError("WAV is not an image file format")
            object.__setattr__(self, key, value)

    class Render:
        image_settings = Settings()

    class Scene:
        render = Render()

    scene = Scene()
    render_ops._validate_format_capability(scene, "WAV")
    assert render_ops._resolve_output_format(scene, None, True) == "WAV"


def test_get_vse_render_job_checks_process_liveness():
    class Process:
        alive = True

        def poll(self):
            return None if self.alive else 0

    job = {
        "job_id": "live",
        "status": "running",
        "job_directory": "",
        "stdout_path": "",
        "stderr_path": "",
        "process": Process(),
    }
    with render_ops.LOCK:
        render_ops.JOBS["live"] = job
    try:
        status = render_ops.get_vse_render_job("live")
        assert status["success"] and status["context"]["status"] == "running"
        job["process"].alive = False
        status = render_ops.get_vse_render_job("live")
        assert status["success"] and status["context"]["status"] == "failed"
    finally:
        with render_ops.LOCK:
            render_ops.JOBS.pop("live", None)


def test_media_entries_walk_movieclips_and_meta_children():
    class Clip:
        filepath = "//media/clip.mp4"

    class MovieClipStrip:
        name = "movieclip"
        type = "MOVIECLIP"
        clip = Clip()
        filepath = None

    class SoundData:
        filepath = "//audio/inner.wav"

    class Child:
        name = "inner"
        type = "SOUND"
        sound = SoundData()

    class MetaStrip:
        name = "group"
        type = "META"
        strips = [Child()]
        sequences = None

    movie_entries = ops._media_entries(None, None, MovieClipStrip())
    meta_entries = ops._media_entries(None, None, MetaStrip())
    assert [owner for owner, _ in movie_entries] == ["movieclip"]
    assert [path.replace("\\", "/") for _, path in movie_entries] == ["media/clip.mp4"]
    assert [owner for owner, _ in meta_entries] == ["inner"]
    assert [path.replace("\\", "/") for _, path in meta_entries] == ["audio/inner.wav"]


def test_validate_payloads_rejects_self_and_cyclic_effect_inputs():
    class Scene:
        frame_end = 100

    class Strip:
        name = "existing"
        channel = 1
        frame_final_start = 1
        frame_final_end = 11

    class Collection:
        def __iter__(self):
            return iter([Strip()])

    scene, collection = Scene(), Collection()
    base = {"type": "EFFECT", "effect_type": "CROSS", "frame_start": 1, "frame_end": 11, "channel": 2}
    for payloads in (
        [{**base, "name": "a", "input1_name": "a", "input2_name": "existing"}],
        [
            {**base, "name": "a", "input1_name": "b", "input2_name": "existing"},
            {**base, "name": "b", "input1_name": "a", "input2_name": "existing"},
        ],
    ):
        try:
            ops._validate_payloads(None, scene, collection, payloads)
            assert False, "expected effect reference validation to fail"
        except ValueError:
            pass
    ops._validate_payloads(
        None,
        scene,
        collection,
        [
            {**base, "name": "a", "input1_name": "b", "input2_name": "existing"},
            {
                "name": "b",
                "type": "IMAGE",
                "filepath": "/missing/b.png",
                "frame_start": 21,
                "frame_end": 31,
                "channel": 3,
            },
        ],
    )


def test_create_vse_strips_rejects_cyclic_batch_without_partial_mutation():
    import pytest

    class FakeBpy:
        class app:
            version = (5, 2, 1)

        class data:
            scenes = {"Scene": "scene"}

        class context:
            scene = "scene"

    class FakeCollection(list):
        def new_effect(self, **kwargs):
            raise AssertionError("new_effect must not be called for a cyclic batch")

    class FakeEditor:
        strips = FakeCollection()

    class FakeScene:
        name = "Scene"
        frame_start = 1
        frame_end = 100
        sequence_editor = FakeEditor()

    fake_bpy = FakeBpy()
    fake_bpy.data.scenes = {"Scene": FakeScene()}
    fake_bpy.context.scene = fake_bpy.data.scenes["Scene"]
    cycle = [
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
    ]
    with pytest.raises(ValueError, match="cyclic effect input references"):
        ops._validate_payloads(fake_bpy, fake_bpy.context.scene, FakeEditor().strips, cycle)
    assert len(fake_bpy.context.scene.sequence_editor.strips) == 0


def test_create_vse_strips_rejects_duplicate_names_without_partial_mutation(monkeypatch):
    class FakeBpy:
        class app:
            version = (5, 2, 1)

        class data:
            scenes = {}

        class context:
            scene = None

    class FakeCollection(list):
        def new_effect(self, **kwargs):
            strip = type(
                "Strip",
                (),
                {
                    "name": kwargs["name"],
                    "channel": kwargs["channel"],
                    "frame_final_start": kwargs["frame_start"],
                    "frame_final_end": kwargs["frame_end"],
                    "type": "EFFECT",
                    "effect_type": kwargs.get("effect_type"),
                },
            )()
            self.append(strip)
            return strip

    class FakeEditor:
        strips = FakeCollection()

    class FakeScene:
        name = "Scene"
        frame_start = 1
        frame_end = 100
        sequence_editor = FakeEditor()

    fake_bpy = FakeBpy()
    fake_bpy.data.scenes = {"Scene": FakeScene()}
    fake_bpy.context.scene = fake_bpy.data.scenes["Scene"]
    monkeypatch.setitem(__import__("sys").modules, "bpy", fake_bpy)
    duplicate = [
        {
            "name": "same",
            "type": "EFFECT",
            "effect_type": "COLOR",
            "frame_start": 1,
            "frame_end": 11,
            "channel": 1,
        },
        {
            "name": "same",
            "type": "EFFECT",
            "effect_type": "COLOR",
            "frame_start": 11,
            "frame_end": 21,
            "channel": 1,
        },
    ]
    result = ops.create_vse_strips(duplicate, scene_name="Scene")
    assert result["success"] is False
    assert result["error"] == "ValueError"
    assert "duplicate strip name" in result["message"]
    assert len(fake_bpy.context.scene.sequence_editor.strips) == 0


def test_set_vse_render_settings_rejects_audio_params_in_audio_only_mode(monkeypatch):
    class FakeBpy:
        class app:
            version = (5, 2, 1)

        class data:
            scenes = {}

        class context:
            scene = None

    class ImageSettings:
        file_format = "PNG"

    class Ffmpeg:
        format = "MPEG4"
        codec = "H264"
        audio_codec = "NONE"

    class Render:
        fps = 24
        fps_base = 1.0
        use_sequencer = False
        filepath = ""
        image_settings = ImageSettings()
        ffmpeg = Ffmpeg()

    class FakeScene:
        name = "Scene"
        frame_start = 1
        frame_end = 100
        render = Render()

    fake_bpy = FakeBpy()
    fake_bpy.data.scenes = {"Scene": FakeScene()}
    fake_bpy.context.scene = fake_bpy.data.scenes["Scene"]
    monkeypatch.setitem(__import__("sys").modules, "bpy", fake_bpy)
    for param in ({"sample_rate": 44100}, {"audio_channels": 1}):
        result = render_ops.set_vse_render_settings(scene_name="Scene", audio_only=True, **param)
        assert result["success"] is False
        assert result["error"] == "ValueError"
        assert "not supported with audio_only" in result["message"]
    assert fake_bpy.context.scene.render.image_settings.file_format == "PNG"
