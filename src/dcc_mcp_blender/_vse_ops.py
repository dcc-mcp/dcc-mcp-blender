"""Deterministic Video Sequencer scene operations and media dependency reports.

All edits are explicit by ``scene_name`` and ``strip_name``; the active UI
selection or active strip is never used as an implicit target.  Blender 4.4+
exposes ``scene.sequence_editor.strips`` while earlier releases use
``sequences``, so collection access goes through :func:`_strip_collection`.
"""

from __future__ import annotations

import math
from pathlib import Path

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

STRIP_TYPES = frozenset({"MOVIE", "IMAGE", "SCENE", "MOVIECLIP", "SOUND", "META", "EFFECT"})
EFFECT_TYPES = frozenset(
    {
        "CROSS",
        "ADD",
        "SUBTRACT",
        "ALPHA_OVER",
        "ALPHA_UNDER",
        "GAMMA_CROSS",
        "MULTIPLY",
        "WIPE",
        "GLOW",
        "COLOR",
        "SPEED",
        "MULTICAM",
        "ADJUSTMENT",
        "GAUSSIAN_BLUR",
        "TEXT",
        "COLORMIX",
    }
)
CROSSFADE_EFFECTS = frozenset({"CROSS", "GAMMA_CROSS"})
BLEND_MODES = frozenset(
    {
        "REPLACE",
        "CROSS",
        "DARKEN",
        "MULTIPLY",
        "BURN",
        "LINEAR_BURN",
        "LIGHTEN",
        "SCREEN",
        "DODGE",
        "ADD",
        "OVERLAY",
        "SOFT_LIGHT",
        "HARD_LIGHT",
        "VIVID_LIGHT",
        "LINEAR_LIGHT",
        "PIN_LIGHT",
        "DIFFERENCE",
        "EXCLUSION",
        "SUBTRACT",
        "HUE",
        "SATURATION",
        "COLOR",
        "VALUE",
        "ALPHA_OVER",
        "ALPHA_UNDER",
        "GAMMA_CROSS",
    }
)
# Two-input effects; SPEED and single-input effects take only input1.
TWO_INPUT_EFFECTS = frozenset(
    {"CROSS", "ADD", "SUBTRACT", "ALPHA_OVER", "ALPHA_UNDER", "GAMMA_CROSS", "MULTIPLY", "WIPE", "COLORMIX"}
)
SINGLE_INPUT_EFFECTS = frozenset({"GLOW", "GAUSSIAN_BLUR", "SPEED"})
ZERO_INPUT_EFFECTS = frozenset({"COLOR", "MULTICAM", "ADJUSTMENT", "TEXT"})


def _fail(code, message, **details):
    return skill_error(message, error=code, code=code, **details)


def _resolved_path(base_directory, filepath):
    """Resolve a Blender VSE path without relying on bpy.path or OS CWD."""
    if not isinstance(filepath, str) or not filepath.strip():
        return ""
    path = filepath.strip()
    if path.startswith("//"):
        return str(Path(str(base_directory)) / path[2:])
    return path


def _strip_collection(editor):
    """Return the strip collection across Blender 4.x/5.x naming."""
    collection = getattr(editor, "strips", None)
    if collection is None:
        collection = getattr(editor, "sequences", None)
    if collection is None:
        raise RuntimeError("Sequence editor exposes neither strips nor sequences")
    return collection


def _editor_strips(collection):
    """Return strips in deterministic creation order (Blender 5.x has no __iter__)."""
    return list(collection)


def _scene_by_name(bpy, scene_name):
    if not isinstance(scene_name, str) or not scene_name.strip():
        raise ValueError("scene_name is required")
    scene = bpy.data.scenes.get(scene_name)
    if scene is None:
        raise LookupError("Unknown scene: {}".format(scene_name))
    return scene


def _editor_for(bpy, scene_name, create=False):
    scene = _scene_by_name(bpy, scene_name)
    editor = getattr(scene, "sequence_editor", None)
    if editor is None and create:
        editor = scene.sequence_editor_create()
    if editor is None:
        raise LookupError("Scene {} has no sequence editor".format(scene.name))
    return scene, editor


def _strip_by_name(collection, strip_name):
    for strip in _editor_strips(collection):
        if strip.name == strip_name:
            return strip
    raise LookupError("Unknown strip: {}".format(strip_name))


def _find_free_name(collection, base):
    existing = {strip.name for strip in _editor_strips(collection)}
    if base not in existing:
        return base
    index = 1
    while "{}.{:03d}".format(base, index) in existing:
        index += 1
    return "{}.{:03d}".format(base, index)


def _frame_bounds(strip):
    start = int(strip.frame_final_start)
    end = int(strip.frame_final_end)
    return start, end


def _overlaps(strip, start, end, channel, ignore_names):
    if int(strip.channel) != int(channel):
        return False
    if strip.name in ignore_names:
        return False
    other_start, other_end = _frame_bounds(strip)
    return other_start < end and start < other_end


def _validate_range(scene, start, end, channel):
    if start >= end:
        raise ValueError("end_frame must be greater than start_frame")
    if int(channel) < 1:
        raise ValueError("channel must be >= 1")
    limit = int(getattr(scene, "frame_end", 0))
    if limit > 0 and end > limit + 1:
        raise ValueError("end_frame {} exceeds scene frame_end {}".format(end, limit))


def _blender_version(bpy):
    return [int(part) for part in bpy.app.version]


def _new_effect_kwargs(collection, effect_type, channel, start, end, input1, input2):
    """Build ``new_effect`` keyword arguments for the host's Blender version.

    Blender 4.x expects ``frame_end`` while Blender 5.x expects ``length``;
    both accept ``input1`` / ``input2`` for the corresponding strip inputs.
    """
    function = getattr(getattr(collection, "bl_rna", None), "functions", {}).get("new_effect")
    parameters = {param.identifier for param in function.parameters} if function is not None else set()
    kwargs = {"name": "", "type": effect_type, "channel": channel, "frame_start": start}
    if not parameters or "length" in parameters:
        kwargs["length"] = end - start
    else:
        kwargs["frame_end"] = end
    if input1 is not None:
        key = "input1" if not parameters or "input1" in parameters else "seq1"
        kwargs[key] = input1
    if input2 is not None:
        key = "input2" if not parameters or "input2" in parameters else "seq2"
        kwargs[key] = input2
    return kwargs


def _collection_api(bpy):
    """Report the Blender-version-specific VSE collection API."""
    scene = bpy.context.scene
    editor = getattr(scene, "sequence_editor", None)
    if editor is None:
        # A scene without an editor still tells us which attribute this host uses.
        return "sequences" if hasattr(type(scene), "sequences") else "strips"
    return "strips" if hasattr(editor, "strips") else "sequences"


def _media_entries(bpy, scene, strip):
    """Return deterministic external media references for *strip*."""
    entries = []
    kind = str(strip.type)
    path_api = getattr(bpy, "path", None) if bpy is not None else None
    base = path_api.abspath("//") if path_api is not None and hasattr(path_api, "abspath") else "."
    if kind == "IMAGE":
        directory = _resolved_path(base, getattr(strip, "directory", ""))
        for element in getattr(strip, "elements", []):
            filename = getattr(element, "filename", "")
            if filename:
                entries.append(str(Path(directory) / filename))
    elif kind in {"MOVIE", "SOUND", "MOVIECLIP"}:
        data = getattr(strip, "sound", None) if kind == "SOUND" else None
        if data is None and kind == "MOVIECLIP":
            data = getattr(strip, "clip", None)
        filepath = getattr(data, "filepath", None) if data is not None else getattr(strip, "filepath", None)
        if filepath:
            entries.append(_resolved_path(base, filepath))
    elif kind == "META":
        for child in _iter_child_strips(getattr(strip, "strips", None)) + _iter_child_strips(
            getattr(strip, "sequences", None)
        ):
            for owner, path in _media_entries(bpy, scene, child):
                entries.append((owner, path))
        return entries
    owner_name = getattr(strip, "name", "")
    return [(owner_name, entry) for entry in entries]


def _iter_child_strips(collection):
    if collection is None:
        return []
    try:
        return list(collection)
    except TypeError:
        return []


def _media_dependencies(bpy, scene, collection):
    missing = []
    media = []
    for strip in sorted(_editor_strips(collection), key=lambda item: item.name):
        for owner_name, raw in _media_entries(bpy, scene, strip):
            path = str(Path(raw))
            exists = Path(path).is_file()
            item = {
                "strip_name": owner_name,
                "strip_type": str(strip.type),
                "path": path,
                "exists": exists,
            }
            media.append(item)
            if not exists:
                missing.append(item)
    return {"media": media, "missing": missing, "missing_count": len(missing)}


def _strip_summary(strip):
    start, end = _frame_bounds(strip)
    return {
        "name": strip.name,
        "type": str(strip.type),
        "channel": int(strip.channel),
        "frame_start": start,
        "frame_end": end,
        "frame_duration": max(0, end - start),
        "mute": bool(getattr(strip, "mute", False)),
        "blend_type": str(getattr(strip, "blend_type", "REPLACE")),
        "blend_alpha": float(getattr(strip, "blend_alpha", 1.0)),
    }


def _create_strip(bpy, scene, collection, payload):
    """Create one typed strip from a validated request entry."""
    name = payload.get("name")
    kind = payload.get("type")
    channel = int(payload.get("channel", 1))
    start = int(payload.get("frame_start", 0))
    end = int(payload.get("frame_end", 0))
    if not isinstance(name, str) or not name.strip():
        raise ValueError("strip name must be a nonempty string")
    if kind not in STRIP_TYPES:
        raise ValueError("unsupported strip type: {}".format(kind))
    _validate_range(scene, start, end, channel)
    if any(item.name == name for item in _editor_strips(collection)):
        raise ValueError("strip already exists: {}".format(name))
    for existing in _editor_strips(collection):
        if _overlaps(existing, start, end, channel, set()):
            other_start, other_end = _frame_bounds(existing)
            raise ValueError(
                "frame overlap on channel {}: {} [{}..{}) intersects [{}..{})".format(
                    channel, existing.name, other_start, other_end, start, end
                )
            )

    if kind == "MOVIE":
        strip = collection.new_movie(name, payload["filepath"], channel, start)
    elif kind == "IMAGE":
        strip = collection.new_image(name, payload["filepath"], channel, start)
    elif kind == "SOUND":
        strip = collection.new_sound(name, payload["filepath"], channel, start)
    elif kind == "SCENE":
        source_name = payload.get("scene_name")
        if not isinstance(source_name, str) or not source_name.strip():
            raise ValueError("scene_name is required for SCENE strips")
        source = bpy.data.scenes.get(source_name)
        if source is None:
            raise LookupError("Unknown source scene: {}".format(payload.get("scene_name")))
        strip = collection.new_scene(name, source, channel, start)
    elif kind == "MOVIECLIP":
        clip_name = payload.get("clip_name")
        if not isinstance(clip_name, str) or not clip_name.strip():
            raise ValueError("clip_name is required for MOVIECLIP strips")
        clip = bpy.data.movieclips.get(clip_name)
        if clip is None:
            raise LookupError("Unknown movie clip: {}".format(payload.get("clip_name")))
        strip = collection.new_clip(name, clip, channel, start)
    elif kind == "META":
        strip = collection.new_meta(name, channel, start)
    else:
        effect_type = payload.get("effect_type")
        if effect_type not in EFFECT_TYPES:
            raise ValueError("unsupported effect type: {}".format(effect_type))
        input1 = _strip_by_name(collection, payload["input1_name"]) if payload.get("input1_name") else None
        input2 = _strip_by_name(collection, payload["input2_name"]) if payload.get("input2_name") else None
        if effect_type in TWO_INPUT_EFFECTS and (input1 is None or input2 is None):
            raise ValueError("effect {} requires input1_name and input2_name".format(effect_type))
        kwargs = _new_effect_kwargs(collection, effect_type, channel, start, end, input1, input2)
        kwargs["name"] = name
        strip = collection.new_effect(**kwargs)
        if effect_type == "COLOR" and "color" in payload and hasattr(strip, "color"):
            color = payload["color"]
            strip.color = list(color[:3])

    derived = _apply_strip_settings(strip, payload, start, end, channel)
    return derived if derived is not None else strip


def _apply_frame_bounds(strip, start, end):
    """Set exact [start, end) bounds on a native strip.

    ``frame_final_end`` on IMAGE-strip subclasses offsets from ``frame_start``
    rather than absolute frame, so a bounded correction loop converges on the
    requested native range.  Effects are created with ``length=end-start``;
    when the host derives their span from input strips, a mismatch is reported
    explicitly instead of silently returning a different timeline.
    """
    # Probe the runtime's effective writability: RNA metadata can report a
    # writable property that the concrete subtype rejects at assignment.
    try:
        probe_start, probe_end = _frame_bounds(strip)
        if probe_start != start:
            strip.frame_final_start = start
        if probe_end != end:
            strip.frame_final_end = end
    except AttributeError:
        return "host_derived"
    for _ in range(4):
        current_start, current_end = _frame_bounds(strip)
        if current_start == start and current_end == end:
            return
        if current_start != start:
            strip.frame_final_start = start
        current_start, current_end = _frame_bounds(strip)
        if current_end != end:
            strip.frame_final_end = end
    final_start, final_end = _frame_bounds(strip)
    if final_start != start or final_end != end:
        raise ValueError(
            "strip {} could not be bounded to [{}..{}); native range is [{}..{})".format(
                strip.name, start, end, final_start, final_end
            )
        )


def _validate_strip_settings(strip, payload):
    """Validate all optional strip settings before mutating the scene."""
    blend_type = payload.get("blend_type")
    if blend_type is not None and blend_type not in BLEND_MODES:
        raise ValueError("unsupported blend mode: {}".format(blend_type))
    if "blend_alpha" in payload:
        alpha = float(payload["blend_alpha"])
        if not 0.0 <= alpha <= 1.0 or not math.isfinite(alpha):
            raise ValueError("blend_alpha must be a finite number in 0..1")
    transform = payload.get("transform")
    if transform is not None:
        if strip.type == "SOUND" or not hasattr(strip, "transform"):
            raise ValueError("sound strips do not support transform")
        for key in ("scale_x", "scale_y", "offset_x", "offset_y", "rotation"):
            if key in transform and not math.isfinite(float(transform[key])):
                raise ValueError("transform.{} must be finite".format(key))
    if "speed_factor" in payload:
        speed = float(payload["speed_factor"])
        if speed <= 0 or not math.isfinite(speed):
            raise ValueError("speed_factor must be a positive finite number")
        if not hasattr(strip, "speed_factor"):
            raise ValueError("strip {} does not support speed_factor".format(strip.name))
    if "effect_fader" in payload:
        fader = float(payload["effect_fader"])
        if not 0.0 <= fader <= 1.0 or not math.isfinite(fader):
            raise ValueError("effect_fader must be a finite number in 0..1")
    if strip.type == "SOUND":
        if "volume" in payload:
            volume = float(payload["volume"])
            if volume < 0 or not math.isfinite(volume):
                raise ValueError("volume must be a non-negative finite number")
        if "pan" in payload:
            pan = float(payload["pan"])
            if not -1.0 <= pan <= 1.0 or not math.isfinite(pan):
                raise ValueError("pan must be a finite number in -1..1")


def _apply_strip_settings(strip, payload, start, end, channel):
    """Apply optional timing, transform, blend, speed and audio fields."""
    _validate_strip_settings(strip, payload)
    target_start = int(payload.get("frame_start", start))
    target_end = int(payload.get("frame_end", end))
    target_channel = int(payload.get("channel", channel))
    derived = _apply_frame_bounds(strip, target_start, target_end)
    strip.channel = target_channel
    if "mute" in payload:
        strip.mute = bool(payload["mute"])
    blend_type = payload.get("blend_type")
    if blend_type is not None and hasattr(strip, "blend_type"):
        strip.blend_type = blend_type
    if "blend_alpha" in payload and hasattr(strip, "blend_alpha"):
        strip.blend_alpha = float(payload["blend_alpha"])

    transform = payload.get("transform")
    if transform is not None and hasattr(strip, "transform"):
        for key in ("scale_x", "scale_y", "offset_x", "offset_y", "rotation"):
            if key in transform:
                setattr(strip.transform, key, float(transform[key]))

    if "speed_factor" in payload and hasattr(strip, "speed_factor"):
        strip.speed_factor = float(payload["speed_factor"])

    if "effect_fader" in payload and hasattr(strip, "effect_fader"):
        strip.effect_fader = float(payload["effect_fader"])

    if strip.type == "SOUND":
        if "volume" in payload:
            strip.volume = float(payload["volume"])
        if "pan" in payload:
            strip.pan = float(payload["pan"])
    return strip if derived == "host_derived" else None


def _validate_payloads(bpy, scene, collection, payloads, exclude=()):
    """Validate a batch of strip operations before mutating the scene."""
    ignore = set(exclude)
    names = set()
    existing_names = {item.name: item for item in _editor_strips(collection)}
    batch_names = {payload.get("name") for payload in payloads}
    occupied = []
    for payload in payloads:
        name = payload.get("name")
        kind = payload.get("type")
        channel = int(payload.get("channel", 1))
        start = int(payload.get("frame_start", 0))
        end = int(payload.get("frame_end", 0))
        if not isinstance(name, str) or not name.strip():
            raise ValueError("strip name must be a nonempty string")
        if name in names:
            raise ValueError("duplicate strip name in request: {}".format(name))
        names.add(name)
        if payload.get("_existing") is None and name in existing_names:
            raise ValueError("strip already exists: {}".format(name))
        _validate_range(scene, start, end, channel)
        if kind not in STRIP_TYPES:
            raise ValueError("unsupported strip type: {}".format(kind))
        if kind in {"MOVIE", "IMAGE", "SOUND"}:
            if not isinstance(payload.get("filepath"), str) or not payload["filepath"].strip():
                raise ValueError("filepath is required for {} strips".format(kind))
        elif kind == "SCENE":
            source_name = payload.get("scene_name")
            if not isinstance(source_name, str) or not source_name.strip() or bpy.data.scenes.get(source_name) is None:
                raise LookupError("Unknown source scene: {}".format(source_name))
        elif kind == "MOVIECLIP":
            clip_name = payload.get("clip_name")
            if not isinstance(clip_name, str) or not clip_name.strip() or bpy.data.movieclips.get(clip_name) is None:
                raise LookupError("Unknown movie clip: {}".format(clip_name))
        elif kind == "EFFECT":
            effect_type = payload.get("effect_type")
            if effect_type not in EFFECT_TYPES:
                raise ValueError("unsupported effect type: {}".format(effect_type))
            if effect_type in TWO_INPUT_EFFECTS and (not payload.get("input1_name") or not payload.get("input2_name")):
                raise ValueError("effect {} requires input1_name and input2_name".format(effect_type))
            if effect_type in SINGLE_INPUT_EFFECTS and not payload.get("input1_name"):
                raise ValueError("effect {} requires input1_name".format(effect_type))
            for key in ("input1_name", "input2_name"):
                ref = payload.get(key)
                if ref:
                    if ref == name:
                        raise ValueError("effect {} cannot reference itself".format(name))
                    if ref not in existing_names and ref not in batch_names:
                        raise LookupError("Unknown input strip: {}".format(ref))
            if effect_type == "COLOR" and "color" in payload:
                color = payload["color"]
                if (
                    not isinstance(color, (list, tuple))
                    or len(color) not in (3, 4)
                    or any(
                        not isinstance(value, (int, float))
                        or not math.isfinite(float(value))
                        or not 0 <= float(value) <= 1
                        for value in color
                    )
                ):
                    raise ValueError("color must be a 3- or 4-component RGB(A) list of finite numbers in 0..1")
        if "mute" in payload:
            if not isinstance(payload["mute"], bool):
                raise ValueError("mute must be a boolean")
        if "blend_type" in payload and payload["blend_type"] not in BLEND_MODES:
            raise ValueError("unsupported blend mode: {}".format(payload["blend_type"]))
        if "blend_alpha" in payload:
            alpha = float(payload["blend_alpha"])
            if not 0.0 <= alpha <= 1.0 or not math.isfinite(alpha):
                raise ValueError("blend_alpha must be a finite number in 0..1")
        if "speed_factor" in payload:
            speed = float(payload["speed_factor"])
            if speed <= 0 or not math.isfinite(speed):
                raise ValueError("speed_factor must be a positive finite number")
        if "effect_fader" in payload:
            fader = float(payload["effect_fader"])
            if not 0.0 <= fader <= 1.0 or not math.isfinite(fader):
                raise ValueError("effect_fader must be a finite number in 0..1")
        if isinstance(payload.get("transform"), dict):
            for key in ("scale_x", "scale_y", "offset_x", "offset_y", "rotation"):
                if key in payload["transform"] and not math.isfinite(float(payload["transform"][key])):
                    raise ValueError("transform.{} must be finite".format(key))
        if payload.get("type") == "SOUND":
            if "volume" in payload and (float(payload["volume"]) < 0 or not math.isfinite(float(payload["volume"]))):
                raise ValueError("volume must be a non-negative finite number")
            if "pan" in payload and (
                not -1.0 <= float(payload["pan"]) <= 1.0 or not math.isfinite(float(payload["pan"]))
            ):
                raise ValueError("pan must be a finite number in -1..1")
        for existing in _editor_strips(collection):
            if _overlaps(existing, start, end, channel, ignore):
                other_start, other_end = _frame_bounds(existing)
                raise ValueError(
                    "frame overlap on channel {}: {} [{}..{}) intersects [{}..{})".format(
                        channel, existing.name, other_start, other_end, start, end
                    )
                )
        occupied.append((name, channel, start, end))
    # Reject cycles in effect input references before any scene mutation.
    pending = {payload["name"]: payload for payload in payloads if payload.get("type") == "EFFECT"}
    resolved = (set(batch_names) - set(pending)) | set(existing_names)
    while pending:
        ready = [
            name
            for name, payload in pending.items()
            if all(not payload.get(key) or payload[key] in resolved for key in ("input1_name", "input2_name"))
        ]
        if not ready:
            raise ValueError("cyclic effect input references in request")
        for name in ready:
            del pending[name]
            resolved.add(name)
    for index, (name, channel, start, end) in enumerate(occupied):
        for other_name, other_channel, other_start, other_end in occupied[index + 1 :]:
            if channel == other_channel and start < other_end and other_start < end:
                raise ValueError(
                    "frame overlap on channel {}: {} [{}..{}) intersects {} [{}..{})".format(
                        channel, name, start, end, other_name, other_start, other_end
                    )
                )


def get_sequence_editor(scene_name=None):
    """Inspect an explicit scene's sequence editor and deterministic strip timeline."""
    try:
        import bpy

        scene, editor = _editor_for(bpy, scene_name, create=False)
        collection = _strip_collection(editor)
        strips = sorted(
            _editor_strips(collection), key=lambda item: (int(item.channel), _frame_bounds(item)[0], item.name)
        )
        deps = _media_dependencies(bpy, scene, collection)
        return skill_success(
            "Sequence editor inspected",
            scene_name=scene.name,
            strip_count=len(strips),
            strips=[_strip_summary(strip) for strip in strips],
            media_dependencies=deps["media"],
            missing_media=deps["missing"],
            missing_media_count=deps["missing_count"],
            blender_version=_blender_version(bpy),
            strip_collection_api=_collection_api(bpy),
            use_sequencer=bool(getattr(scene.render, "use_sequencer", False)),
        )
    except (LookupError, ValueError, RuntimeError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="Sequence editor could not be inspected")


def create_sequence_editor(scene_name=None, frame_start=None, frame_end=None):
    """Create a sequence editor on an explicit scene (idempotent if present)."""
    try:
        import bpy

        scene = _scene_by_name(bpy, scene_name)
        editor = getattr(scene, "sequence_editor", None)
        created = editor is None
        if created:
            editor = scene.sequence_editor_create()
        if frame_start is not None:
            scene.frame_start = int(frame_start)
        if frame_end is not None:
            scene.frame_end = int(frame_end)
        return skill_success(
            "Sequence editor ready",
            scene_name=scene.name,
            created=created,
            frame_start=int(scene.frame_start),
            frame_end=int(scene.frame_end),
            strip_count=len(_editor_strips(_strip_collection(editor))),
        )
    except (LookupError, ValueError, RuntimeError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="Sequence editor could not be created")


def create_vse_strips(strips=None, scene_name=None):
    """Create one or more explicitly identified VSE strips with overlap checks."""
    try:
        import bpy

        scene, editor = _editor_for(bpy, scene_name, create=True)
        collection = _strip_collection(editor)
        entries = list(strips or [])
        if not entries:
            raise ValueError("strips must be a nonempty list")
        _validate_payloads(bpy, scene, collection, entries)
        created = []
        remaining = list(entries)
        available = {item.name for item in _editor_strips(collection)}
        while remaining:
            ready = [
                payload
                for payload in remaining
                if payload.get("type") != "EFFECT"
                or all(not payload.get(key) or payload[key] in available for key in ("input1_name", "input2_name"))
            ]
            if not ready:
                raise ValueError("cyclic effect input references in request")
            for payload in ready:
                strip = _create_strip(bpy, scene, collection, payload)
                created.append(_strip_summary(strip))
                available.add(payload["name"])
                remaining.remove(payload)
        deps = _media_dependencies(bpy, scene, collection)
        return skill_success(
            "VSE strips created",
            scene_name=scene.name,
            created=created,
            missing_media=deps["missing"],
            missing_media_count=deps["missing_count"],
        )
    except (LookupError, ValueError, RuntimeError, KeyError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="VSE strips could not be created")


def update_vse_strip(scene_name=None, strip_name=None, **settings):
    """Update an explicitly named strip, rejecting channel/frame overlaps."""
    try:
        import bpy

        if not isinstance(strip_name, str) or not strip_name.strip():
            raise ValueError("strip_name is required")
        scene, editor = _editor_for(bpy, scene_name, create=False)
        collection = _strip_collection(editor)
        strip = _strip_by_name(collection, strip_name)
        current_start, current_end = _frame_bounds(strip)
        start = int(settings.get("frame_start", current_start))
        end = int(settings.get("frame_end", current_end))
        channel = int(settings.get("channel", int(strip.channel)))
        _validate_range(scene, start, end, channel)
        for existing in _editor_strips(collection):
            if _overlaps(existing, start, end, channel, {strip_name}):
                other_start, other_end = _frame_bounds(existing)
                raise ValueError(
                    "frame overlap on channel {}: {} [{}..{}) intersects [{}..{})".format(
                        channel, existing.name, other_start, other_end, start, end
                    )
                )
        _apply_strip_settings(strip, settings, current_start, current_end, int(strip.channel))
        deps = _media_dependencies(bpy, scene, collection)
        return skill_success(
            "VSE strip updated",
            scene_name=scene.name,
            strip=_strip_summary(strip),
            missing_media=deps["missing"],
            missing_media_count=deps["missing_count"],
        )
    except (LookupError, ValueError, RuntimeError, KeyError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="VSE strip could not be updated")


def remove_vse_strip(scene_name=None, strip_name=None):
    """Remove an explicitly named strip, rejecting strips still used by effects."""
    try:
        import bpy

        if not isinstance(strip_name, str) or not strip_name.strip():
            raise ValueError("strip_name is required")
        scene, editor = _editor_for(bpy, scene_name, create=False)
        collection = _strip_collection(editor)
        strip = _strip_by_name(collection, strip_name)
        dependents = []
        for candidate in _editor_strips(collection):
            if candidate.name == strip_name:
                continue
            inputs = [getattr(candidate, key, None) for key in ("input_1", "input_2", "input1", "input2")]
            if any(item is not None and getattr(item, "name", None) == strip_name for item in inputs):
                dependents.append(candidate.name)
        if dependents:
            raise ValueError("strip {} is referenced by effects: {}".format(strip_name, ", ".join(sorted(dependents))))
        summary = _strip_summary(strip)
        collection.remove(strip)
        return skill_success("VSE strip removed", scene_name=scene.name, removed=summary)
    except (LookupError, ValueError, RuntimeError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="VSE strip could not be removed")


def get_vse_timeline(scene_name=None):
    """Return a deterministic sorted strip timeline and media dependency report."""
    try:
        import bpy

        scene, editor = _editor_for(bpy, scene_name, create=False)
        collection = _strip_collection(editor)
        strips = sorted(
            _editor_strips(collection),
            key=lambda item: (int(item.channel), _frame_bounds(item)[0], item.name),
        )
        deps = _media_dependencies(bpy, scene, collection)
        return skill_success(
            "VSE timeline inspected",
            scene_name=scene.name,
            frame_start=int(scene.frame_start),
            frame_end=int(scene.frame_end),
            strip_count=len(strips),
            strips=[_strip_summary(strip) for strip in strips],
            media_dependencies=deps["media"],
            missing_media=deps["missing"],
            missing_media_count=deps["missing_count"],
            blender_version=_blender_version(bpy),
            strip_collection_api=_collection_api(bpy),
        )
    except (LookupError, ValueError, RuntimeError) as error:
        return _fail(type(error).__name__, str(error))
    except Exception as error:
        return skill_exception(error, message="VSE timeline could not be inspected")
