"""Blender image lifecycle and lighting detail operations.

Image tools here own the datablock lifecycle: loading, saving, packing,
unpacking, and UDIM inspection. They reuse the reporting helpers from
_material_pipeline_ops so a caller sees the same shape as list_images and
reload_image.

Lighting tools here cover what create_light and set_light_properties do not:
Blender 4.x light linking, which is version dependent and therefore checked
before being reported as available, and IES photometric profiles, which are a
node in the light's shader tree rather than a property on the light.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

from dcc_mcp_blender._material_pipeline_ops import _image_info, _image_named, _iter_collection


def _resolve_image(bpy: Any, image_name: str) -> Tuple[Any, Optional[dict]]:
    """Return a loaded image, or an error for the caller."""
    image = _image_named(bpy, image_name)
    if image is None:
        return None, skill_error(f"Image not found: {image_name}", f"No image named '{image_name}'.")
    return image, None


def _abspath(bpy: Any, value: str) -> str:
    """Resolve a Blender path, including the ``//`` blend-relative form.

    ``//`` is Blender's default way to store image paths, so reading it as a
    literal makes a file that sits next to the .blend look missing, and makes a
    successful save look failed because the write is checked at the wrong path.
    """
    resolve = getattr(getattr(bpy, "path", None), "abspath", None)
    if callable(resolve):
        try:
            resolved = resolve(value)
        except Exception:
            resolved = None
        if isinstance(resolved, str) and resolved:
            return resolved
    return str(Path(value).expanduser())


def _file_state(path: Path) -> Optional[Tuple[int, int]]:
    """Return (mtime_ns, size) for a write check, or None when absent."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def load_image(
    file_path: str,
    image_name: Optional[str] = None,
    check_existing: bool = True,
    color_space: Optional[str] = None,
) -> dict:
    """Load an image from disk into the file.

    Args:
        file_path: Path to the image file.
        image_name: Override the datablock name; defaults to Blender's name.
        check_existing: Reuse an already loaded image for the same path
            instead of creating a duplicate datablock.
        color_space: Color space to assign, for example ``sRGB`` or
            ``Non-Color``. Blender ignores names this build does not define,
            which is reported back rather than silently dropped.
    """
    path = Path(file_path).expanduser()
    if not path.is_file():
        return skill_error(f"Image file not found: {path}", f"No file at '{path}'.")

    try:
        import bpy

        image = bpy.data.images.load(str(path), check_existing=bool(check_existing))
        if image_name:
            image.name = image_name

        applied: Dict[str, Any] = {}
        skipped: List[str] = []
        if color_space:
            settings = getattr(image, "colorspace_settings", None)
            if settings is None:
                skipped.append("color_space")
            else:
                try:
                    settings.name = color_space
                    applied["color_space"] = color_space
                except Exception:
                    # Blender raises for names this build does not define.
                    skipped.append("color_space")

        return skill_success(
            f"Loaded image {image.name}",
            image=_image_info(image),
            applied=applied,
            not_applied=list(skipped),
            prompt="Use pack_image to embed it, or list_images to review loaded images.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to load image {path}")


def _decode_pixels(image: Any) -> Tuple[bool, Optional[str]]:
    """Materialise an image's pixel data.

    Under blender --background an image loaded from disk has no decoded pixels
    until one is actually read. Indexing is what forces the decode; len() does
    not, because a lazily loaded collection already reports the full count while
    has_data is still False.

    Returns (ok, reason). reason is None on success and explains the failure
    otherwise, so a caller can surface it rather than guessing.
    """
    pixels = getattr(image, "pixels", None)
    if pixels is None:
        return True, None
    try:
        _ = pixels[0]
    except Exception as exc:
        # An empty collection raises IndexError rather than returning short, so
        # treat that the same as a decode that produced nothing.
        return False, f"could not read pixel data ({type(exc).__name__}: {exc})"
    if getattr(image, "has_data", None) is False:
        return False, "the image still reports no pixel data after decoding"
    return True, None


def save_image(image_name: str, file_path: Optional[str] = None) -> dict:
    """Save an image datablock to disk.

    With ``file_path`` this is "save a copy at that path"; without it, the
    image is written back over its own file.

    Args:
        image_name: Loaded image to save.
        file_path: Destination path; defaults to the image's current path.
    """
    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error

        if file_path:
            destination = Path(_abspath(bpy, file_path))
        else:
            if not image.filepath:
                return skill_error(
                    f"{image_name} has no file path",
                    "The image was generated or packed; pass file_path explicitly.",
                )
            # image.filepath is usually blend-relative ("//textures/x.png"), and
            # image.save() writes relative to the .blend, so the destination has
            # to be resolved the same way or a successful save is reported as a
            # failure.
            destination = Path(_abspath(bpy, image.filepath))

        # Assigning image.filepath is deliberately avoided. Under background
        # mode it re-associates the datablock with that file and invalidates the
        # decoded pixel buffer: assigning before the decode leaves pixels empty
        # (IndexError on read), assigning after it makes save() fail with
        # "does not have any image data". No ordering of the assignment works,
        # so save_render is used to write to an explicit path instead, which
        # writes without re-pointing the datablock.

        decoded, reason = _decode_pixels(image)
        has_data = getattr(image, "has_data", None)
        if not decoded:
            return skill_error(
                f"Image has no pixel data to save: {image_name}",
                f"The image could not be decoded, so there is nothing to write: {reason}. "
                "This is typical under blender --background for images loaded from disk.",
                filepath=str(destination),
                has_data=has_data,
            )

        # Record the state before writing: a file that is already there proves
        # nothing about this call, so the check below has to be a change, not an
        # existence test.
        before = _file_state(destination)

        try:
            if file_path:
                image.save_render(str(destination))
            else:
                image.save()
        except Exception as exc:
            # Report the measured state so the failure is diagnosable instead of
            # a bare operator error.
            return skill_exception(
                exc,
                message=f"Failed to save image {image_name}",
                filepath=str(destination),
                has_data=getattr(image, "has_data", None),
            )

        # Confirm the write rather than trusting the call. A file that already
        # existed is not evidence of this save, so require the file both to
        # exist and to differ from the state recorded before the write.
        after = _file_state(destination)
        if after is None:
            return skill_error(
                f"Image was not saved: {image_name}",
                f"Blender completed the save call but no file exists at '{destination}'.",
                filepath=str(destination),
                has_data=getattr(image, "has_data", None),
            )
        if before is not None and before == after:
            return skill_error(
                f"Image was not written: {image_name}",
                f"Blender completed the save call but '{destination}' is unchanged "
                f"(mtime_ns {before[0]}, size {before[1]}), so nothing was written this time.",
                filepath=str(destination),
                has_data=getattr(image, "has_data", None),
            )

        return skill_success(
            f"Saved image {image.name}",
            image=_image_info(image),
            filepath=str(destination),
            size_bytes=destination.stat().st_size,
            has_data=getattr(image, "has_data", None),
            method="save_render" if file_path else "save",
            prompt="Use pack_image or unpack_image to control how the file is stored.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to save image {image_name}")


def pack_image(image_name: str) -> dict:
    """Embed an image into the .blend file.

    Args:
        image_name: Loaded image to pack.
    """
    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error

        if getattr(image, "packed_file", None) is not None:
            return skill_success(
                f"Image {image.name} is already packed",
                image=_image_info(image),
                packed=True,
                changed=False,
            )

        packer = getattr(image, "pack", None)
        if not callable(packer):
            return skill_error("Packing unavailable", f"{image.name} exposes no pack() method.")
        try:
            packer()
        except Exception as exc:
            return skill_exception(exc, message=f"Failed to pack image {image_name}")

        packed = getattr(image, "packed_file", None) is not None
        if not packed:
            return skill_error(
                f"Image was not packed: {image_name}",
                "Blender completed the pack call but no packed file is attached. "
                "The image may have no source file on disk to read from.",
            )
        return skill_success(f"Packed image {image.name}", image=_image_info(image), packed=True, changed=True)
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to pack image {image_name}")


def unpack_image(image_name: str, method: str = "USE_ORIGINAL") -> dict:
    """Write a packed image out to disk and stop embedding it.

    Args:
        image_name: Packed image to unpack.
        method: One of ``USE_ORIGINAL``, ``WRITE_ORIGINAL``, ``USE_LOCAL``,
            or ``WRITE_LOCAL``.
    """
    wanted = str(method or "USE_ORIGINAL").upper()
    valid = {"USE_ORIGINAL", "WRITE_ORIGINAL", "USE_LOCAL", "WRITE_LOCAL"}
    if wanted not in valid:
        return skill_error(
            f"Unsupported unpack method: {method}",
            f"Supported methods: {', '.join(sorted(valid))}.",
        )
    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error

        if getattr(image, "packed_file", None) is None:
            return skill_success(
                f"Image {image.name} is not packed",
                image=_image_info(image),
                packed=False,
                changed=False,
                prompt="Only packed images need unpacking.",
            )

        unpacker = getattr(image, "unpack", None)
        if not callable(unpacker):
            return skill_error("Unpacking unavailable", f"{image.name} exposes no unpack() method.")
        try:
            unpacker(method=wanted)
        except Exception as exc:
            return skill_exception(exc, message=f"Failed to unpack image {image_name}")

        if getattr(image, "packed_file", None) is not None:
            return skill_error(
                f"Image was not unpacked: {image_name}",
                "Blender completed the unpack call but the image is still packed.",
            )
        return skill_success(f"Unpacked image {image.name}", image=_image_info(image), packed=False, method=wanted)
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to unpack image {image_name}")


def image_file_status(image_name: str) -> dict:
    """Report where an image lives and whether the file is reachable.

    Covers the states that matter before saving or packing: unsaved, missing
    from disk, packed inside the blend, or edited in memory since load.
    """
    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error

        filepath = getattr(image, "filepath", "") or ""
        packed = getattr(image, "packed_file", None) is not None
        # Resolve "blend-relative" paths before asking the disk, or an image
        # that is present next to the .blend is reported as missing.
        resolved = _abspath(bpy, filepath) if filepath else ""
        exists_on_disk = bool(resolved) and Path(resolved).expanduser().is_file()

        if packed:
            state = "packed"
        elif not filepath:
            state = "unsaved"
        elif not exists_on_disk:
            state = "missing"
        elif bool(getattr(image, "is_dirty", False)):
            state = "modified_unsaved"
        else:
            state = "external"

        return skill_success(
            f"Image {image.name} is {state}",
            image=_image_info(image),
            state=state,
            packed=packed,
            exists_on_disk=exists_on_disk,
            is_dirty=bool(getattr(image, "is_dirty", False)),
            prompt="Use save_image, pack_image, or unpack_image to change how it is stored.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to inspect image {image_name}")


def list_image_tiles(image_name: str) -> dict:
    """List the UDIM tiles of an image.

    A non-UDIM image reports one tile and ``is_udim: False`` rather than an
    error, so a caller can ask about any image.
    """
    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error

        source = getattr(image, "source", None)
        tiles = []
        for tile in _iter_collection(getattr(image, "tiles", [])):
            tiles.append(
                {
                    "number": getattr(tile, "number", None),
                    "label": getattr(tile, "label", None),
                }
            )

        return skill_success(
            f"Image {image.name} has {len(tiles)} tile(s)",
            image=_image_info(image),
            source=source,
            # TILED is Blender's single-tile UDIM source, so matching UDIM alone
            # misreports a one-tile UDIM image as a plain image.
            is_udim=source in ("UDIM", "TILED") or len(tiles) > 1,
            count=len(tiles),
            tiles=tiles,
            prompt="Use load_image with a UDIM path pattern to populate tiles, then save_image.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to list tiles for {image_name}")


_VALID_ALPHA_MODES = ("STRAIGHT", "PREMUL", "CHANNEL_PACKED", "NONE")
_VALID_IMAGE_SOURCES = ("FILE", "SEQUENCE", "MOVIE", "GENERATED", "VIEWER", "TILED")
_VALID_GENERATED_TYPES = ("BLANK", "UV_GRID", "COLOR_GRID")


def _validate_image_color(value: Any, label: str = "color") -> Tuple[Optional[List[float]], Optional[dict]]:
    """Validate an RGB or RGBA float list and return a 4-channel RGBA list."""
    if not isinstance(value, (list, tuple)) or len(value) not in (3, 4):
        return None, skill_error(f"Invalid {label}", f"{label} must be a list of 3 or 4 finite numbers.")
    rgba: List[float] = []
    for item in value:
        if isinstance(item, bool):
            return None, skill_error(f"Invalid {label}", f"{label} components must be numbers, not booleans.")
        try:
            num = float(item)
        except (TypeError, ValueError):
            return None, skill_error(f"Invalid {label}", f"{label} components must be finite numbers.")
        if not math.isfinite(num):
            return None, skill_error(f"Invalid {label}", f"{label} components must be finite numbers.")
        rgba.append(num)
    if len(rgba) == 3:
        rgba.append(1.0)
    return rgba, None


def _allowed_image_sources(image: Any) -> set:
    """Return valid ``image.source`` values for this specific image datablock."""
    current = str(getattr(image, "source", "") or "").upper()
    if current == "VIEWER":
        return {"VIEWER"}
    bl_rna = getattr(image, "bl_rna", None)
    props = getattr(bl_rna, "properties", None) if bl_rna is not None else None
    getter = getattr(props, "get", None) if props is not None else None
    rna_prop = getter("source") if callable(getter) else None
    enum_items = getattr(rna_prop, "enum_items", None) if rna_prop is not None else None
    if enum_items:
        allowed = {str(getattr(item, "identifier", "")).upper() for item in enum_items}
        allowed.discard("")
        allowed.discard("VIEWER")
        if allowed:
            return allowed
    allowed = set(_VALID_IMAGE_SOURCES)
    allowed.discard("VIEWER")
    return allowed


def _validate_positive_dim(value: Any, label: str) -> Tuple[Optional[int], Optional[dict]]:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None, skill_error(f"Invalid {label}", f"{label} must be a positive integer.")
    return value, None


def _detailed_image_info(bpy: Any, image: Any) -> Dict[str, Any]:
    """Build detailed image datablock metadata including color space, alpha, and generated fields."""
    info = dict(_image_info(image))
    filepath = getattr(image, "filepath", "") or ""
    filepath_raw = getattr(image, "filepath_raw", "") or ""
    resolved = _abspath(bpy, filepath) if filepath else ""
    exists_on_disk = bool(resolved) and Path(resolved).expanduser().is_file()
    packed = getattr(image, "packed_file", None) is not None
    is_dirty = bool(getattr(image, "is_dirty", False))
    if packed:
        state = "packed"
    elif not filepath:
        state = "unsaved"
    elif not exists_on_disk:
        state = "missing"
    elif is_dirty:
        state = "modified_unsaved"
    else:
        state = "external"

    raw_gen_color = getattr(image, "generated_color", None)
    gen_color = None
    if raw_gen_color is not None:
        try:
            gen_color = [float(item) for item in raw_gen_color]
        except Exception:
            gen_color = None

    info.update(
        {
            "filepath_raw": filepath_raw or None,
            "resolved_filepath": resolved or None,
            "exists_on_disk": exists_on_disk,
            "state": state,
            "packed": packed,
            "is_dirty": is_dirty,
            "has_data": bool(getattr(image, "has_data", False)),
            "alpha_mode": getattr(image, "alpha_mode", None),
            "file_format": getattr(image, "file_format", None),
            "depth": getattr(image, "depth", None),
            "channels": getattr(image, "channels", None),
            "users": getattr(image, "users", 0),
            "generated": {
                "type": getattr(image, "generated_type", None),
                "width": getattr(image, "generated_width", None),
                "height": getattr(image, "generated_height", None),
                "color": gen_color,
                "use_float": getattr(image, "use_generated_float", None),
            },
        }
    )
    return info


def inspect_image(image_name: str) -> dict:
    """Inspect detailed metadata for one loaded Blender image data-block."""
    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error
        info = _detailed_image_info(bpy, image)
        return skill_success(
            f"Inspected image {image.name}",
            image=info,
            state=info["state"],
            prompt="Use configure_image, pack_image, unpack_image, reload_image, or save_image next.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to inspect image {image_name}")


def create_generated_image(
    name: str,
    width: int,
    height: int,
    generated_type: str = "BLANK",
    color: Optional[List[float]] = None,
    alpha: bool = True,
    float_buffer: bool = False,
    color_space: Optional[str] = None,
    alpha_mode: Optional[str] = None,
) -> dict:
    """Create a new generated Blender image data-block."""
    image_name = str(name or "").strip()
    if not image_name:
        return skill_error("Invalid image name", "name must be a non-empty string.")
    checked_w, w_err = _validate_positive_dim(width, "width")
    if w_err:
        return w_err
    checked_h, h_err = _validate_positive_dim(height, "height")
    if h_err:
        return h_err
    gen_type = str(generated_type or "BLANK").upper()
    if gen_type not in _VALID_GENERATED_TYPES:
        return skill_error(
            f"Unsupported generated_type: {generated_type}",
            f"Choose one of: {', '.join(_VALID_GENERATED_TYPES)}.",
        )
    rgba = None
    if color is not None:
        rgba, color_err = _validate_image_color(color, "color")
        if color_err:
            return color_err
    wanted_alpha_mode = None
    if alpha_mode is not None:
        wanted_alpha_mode = str(alpha_mode).upper()
        if wanted_alpha_mode not in _VALID_ALPHA_MODES:
            return skill_error(
                f"Unsupported alpha_mode: {alpha_mode}",
                f"Choose one of: {', '.join(_VALID_ALPHA_MODES)}.",
            )

    try:
        import bpy

        if _image_named(bpy, image_name) is not None:
            return skill_error(f"Image already exists: {image_name}", "Choose a unique image name.")

        image = bpy.data.images.new(
            image_name,
            width=checked_w,
            height=checked_h,
            alpha=bool(alpha),
            float_buffer=bool(float_buffer),
        )
        applied: Dict[str, Any] = {}
        skipped: List[str] = []

        if hasattr(image, "generated_type"):
            image.generated_type = gen_type
            applied["generated_type"] = getattr(image, "generated_type", gen_type)
        if rgba is not None and hasattr(image, "generated_color"):
            image.generated_color = rgba
            applied["generated_color"] = list(getattr(image, "generated_color", rgba))
        if wanted_alpha_mode is not None:
            if hasattr(image, "alpha_mode"):
                image.alpha_mode = wanted_alpha_mode
                applied["alpha_mode"] = getattr(image, "alpha_mode", wanted_alpha_mode)
            else:
                skipped.append("alpha_mode")
        if color_space:
            settings = getattr(image, "colorspace_settings", None)
            if settings is None:
                skipped.append("color_space")
            else:
                try:
                    settings.name = color_space
                    applied["color_space"] = getattr(settings, "name", color_space)
                except Exception:
                    skipped.append("color_space")

        return skill_success(
            f"Created generated image {image.name}",
            image=_detailed_image_info(bpy, image),
            applied=applied,
            not_applied=skipped,
            prompt="Use configure_image or save_image to adjust or export this image.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to create generated image {image_name}")


def configure_image(
    image_name: str,
    color_space: Optional[str] = None,
    alpha_mode: Optional[str] = None,
    source: Optional[str] = None,
    filepath: Optional[str] = None,
    generated_type: Optional[str] = None,
    generated_width: Optional[int] = None,
    generated_height: Optional[int] = None,
    generated_color: Optional[List[float]] = None,
    use_generated_float: Optional[bool] = None,
) -> dict:
    """Configure color space, alpha mode, source filepath, and generated settings on an image data-block."""
    has_update = any(
        item is not None
        for item in (
            color_space,
            alpha_mode,
            source,
            filepath,
            generated_type,
            generated_width,
            generated_height,
            generated_color,
            use_generated_float,
        )
    )
    if not has_update:
        return skill_error(
            "No image properties specified",
            "Provide at least one setting (color_space, alpha_mode, source, filepath, or generated_*).",
        )

    wanted_alpha_mode = None
    if alpha_mode is not None:
        wanted_alpha_mode = str(alpha_mode).upper()
        if wanted_alpha_mode not in _VALID_ALPHA_MODES:
            return skill_error(
                f"Unsupported alpha_mode: {alpha_mode}",
                f"Choose one of: {', '.join(_VALID_ALPHA_MODES)}.",
            )
    wanted_source = None
    if source is not None:
        wanted_source = str(source).upper()
        if wanted_source not in _VALID_IMAGE_SOURCES:
            return skill_error(
                f"Unsupported image source: {source}",
                f"Choose one of: {', '.join(_VALID_IMAGE_SOURCES)}.",
            )
    wanted_gen_type = None
    if generated_type is not None:
        wanted_gen_type = str(generated_type).upper()
        if wanted_gen_type not in _VALID_GENERATED_TYPES:
            return skill_error(
                f"Unsupported generated_type: {generated_type}",
                f"Choose one of: {', '.join(_VALID_GENERATED_TYPES)}.",
            )
    checked_w = None
    if generated_width is not None:
        checked_w, w_err = _validate_positive_dim(generated_width, "generated_width")
        if w_err:
            return w_err
    checked_h = None
    if generated_height is not None:
        checked_h, h_err = _validate_positive_dim(generated_height, "generated_height")
        if h_err:
            return h_err
    rgba = None
    if generated_color is not None:
        rgba, c_err = _validate_image_color(generated_color, "generated_color")
        if c_err:
            return c_err
    if use_generated_float is not None and not isinstance(use_generated_float, bool):
        return skill_error("Invalid use_generated_float", "use_generated_float must be a boolean.")

    try:
        import bpy

        image, error = _resolve_image(bpy, image_name)
        if error:
            return error

        if wanted_source is not None:
            allowed_sources = _allowed_image_sources(image)
            if wanted_source not in allowed_sources:
                current_source = getattr(image, "source", None)
                return skill_error(
                    f"Unsupported image source transition: {current_source} -> {wanted_source}",
                    f"Image '{image_name}' allows sources: {', '.join(sorted(allowed_sources))}.",
                )

        applied: Dict[str, Any] = {}
        skipped: List[str] = []

        if color_space is not None:
            settings = getattr(image, "colorspace_settings", None)
            if settings is None:
                skipped.append("color_space")
            else:
                try:
                    settings.name = str(color_space)
                    applied["color_space"] = getattr(settings, "name", str(color_space))
                except Exception:
                    skipped.append("color_space")

        if wanted_alpha_mode is not None:
            if hasattr(image, "alpha_mode"):
                image.alpha_mode = wanted_alpha_mode
                applied["alpha_mode"] = getattr(image, "alpha_mode", wanted_alpha_mode)
            else:
                skipped.append("alpha_mode")

        if wanted_source is not None:
            if hasattr(image, "source"):
                image.source = wanted_source
                applied["source"] = getattr(image, "source", wanted_source)
            else:
                skipped.append("source")

        if filepath is not None:
            image.filepath = str(filepath)
            applied["filepath"] = getattr(image, "filepath", str(filepath))

        if wanted_gen_type is not None:
            if hasattr(image, "generated_type"):
                image.generated_type = wanted_gen_type
                applied["generated_type"] = getattr(image, "generated_type", wanted_gen_type)
            else:
                skipped.append("generated_type")

        if checked_w is not None:
            if hasattr(image, "generated_width"):
                image.generated_width = checked_w
                applied["generated_width"] = getattr(image, "generated_width", checked_w)
            else:
                skipped.append("generated_width")

        if checked_h is not None:
            if hasattr(image, "generated_height"):
                image.generated_height = checked_h
                applied["generated_height"] = getattr(image, "generated_height", checked_h)
            else:
                skipped.append("generated_height")

        if rgba is not None:
            if hasattr(image, "generated_color"):
                image.generated_color = rgba
                applied["generated_color"] = list(getattr(image, "generated_color", rgba))
            else:
                skipped.append("generated_color")

        if use_generated_float is not None:
            if hasattr(image, "use_generated_float"):
                image.use_generated_float = use_generated_float
                applied["use_generated_float"] = bool(getattr(image, "use_generated_float", use_generated_float))
            else:
                skipped.append("use_generated_float")

        return skill_success(
            f"Configured image {image.name}",
            image=_detailed_image_info(bpy, image),
            applied=applied,
            not_applied=skipped,
            prompt="Use inspect_image or reload_image to verify updated image settings.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to configure image {image_name}")


# The adapter's declared host baseline, mirrored from install.MIN_BLENDER_VERSION
# (Blender 4.5, see "raise the supported host baseline to Blender 4.5"). It is
# copied rather than imported so the IES path stays importable on its own.
#
# This floor is the adapter's support window, NOT an IES requirement:
# ShaderNodeTexIES predates 4.5 by years. It is checked first because a refusal
# that names the supported window is more actionable than one naming a node type
# the caller has never heard of. The floor is deliberately not the real gate --
# that is the "can this build create the node" check below, which is what decides
# support on any build that clears the baseline.
MIN_BLENDER_VERSION_FOR_IES = (4, 5)

# Node type that carries a photometric profile. Named once so the refusal, the
# lookup, and the verification all agree on what "IES support" means.
IES_NODE_TYPE = "ShaderNodeTexIES"
IES_NODE_TREE_TYPE = "TEX_IES"


def _resolve_light(bpy: Any, light_name: str) -> Tuple[Any, Optional[dict]]:
    """Return a light object's data, or an error for the caller."""
    obj = bpy.data.objects.get(light_name)
    if obj is None:
        return None, skill_error(f"Object not found: {light_name}", f"No object named '{light_name}'.")
    if getattr(obj, "type", None) != "LIGHT":
        return None, skill_error(
            f"{light_name} is not a light", f"Object type is {getattr(obj, 'type', '?')}, expected LIGHT."
        )
    return obj, None


def set_light_linking(
    light_name: str,
    receiver_collection: Optional[str] = None,
    blocker_collection: Optional[str] = None,
    clear: bool = False,
) -> dict:
    """Restrict which objects a light affects using Blender 4.x light linking.

    Light linking makes a light only illuminate a chosen collection, and lets
    another collection block it. Blender 4.1 added it on the *object*
    (``Object.light_linking``), not on the light data block, so the object is
    what is read here. Earlier versions have no such property and are reported
    rather than assumed.

    Args:
        light_name: Light to constrain.
        receiver_collection: Collection the light is allowed to illuminate.
        blocker_collection: Collection that blocks this light.
        clear: Remove existing linking instead of setting it.
    """
    if not clear and receiver_collection is None and blocker_collection is None:
        return skill_error(
            "No linking change supplied",
            "Provide receiver_collection, blocker_collection, or clear=true.",
        )
    try:
        import bpy

        obj, error = _resolve_light(bpy, light_name)
        if error:
            return error

        # Light linking lives on the object. Reading it from obj.data (the Light
        # data block) reports "unavailable" on the builds that do have the
        # feature, which turns the tool into a permanent no-op.
        linking = getattr(obj, "light_linking", None)
        if linking is None:
            return skill_error(
                "Light linking unavailable on this Blender version",
                f"{light_name} exposes no light_linking property; this build does not support light linking.",
            )

        # Resolve every collection before writing any of them. Assigning the
        # receiver and then failing on the blocker leaves the light half-linked
        # while the caller is told the call failed.
        resolved: List[Tuple[str, Optional[Any]]] = []
        for role, collection_name in (
            ("receiver_collection", receiver_collection),
            ("blocker_collection", blocker_collection),
        ):
            if collection_name is None and not clear:
                continue
            # hasattr matters, not truthiness: an unset link is None, which is
            # different from a build that has no such property at all.
            if not hasattr(linking, role):
                return skill_error(
                    "Light linking incomplete on this Blender version",
                    f"light_linking exposes no {role}; this build does not support {role.replace('_', ' ')}.",
                )
            if clear or collection_name is None:
                resolved.append((role, None))
                continue
            collection = bpy.data.collections.get(collection_name)
            if collection is None:
                return skill_error(
                    f"Collection not found: {collection_name}",
                    f"No collection named '{collection_name}'.",
                )
            resolved.append((role, collection))

        applied: Dict[str, Any] = {}
        for role, collection in resolved:
            setattr(linking, role, collection)
            applied[role] = getattr(collection, "name", None)

        return skill_success(
            f"Updated light linking on {light_name}",
            object_name=light_name,
            applied=applied,
            receiver=getattr(getattr(linking, "receiver_collection", None), "name", None),
            blocker=getattr(getattr(linking, "blocker_collection", None), "name", None),
            prompt="Light linking affects Cycles and EEVEE Next; render to see the result.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to set light linking on {light_name}")


def _first_socket(sockets: Any) -> Any:
    """Return the first socket of a collection, or None when there is none.

    Blender collections index by position, while a plain mapping only supports
    its keys, so both shapes are handled rather than assuming that indexing by
    0 works everywhere.
    """
    if sockets is None:
        return None
    try:
        return sockets[0]
    except (KeyError, IndexError, TypeError):
        pass
    values = getattr(sockets, "values", None)
    if callable(values):
        for socket in values():
            return socket
    try:
        for socket in sockets:
            return socket
    except TypeError:
        return None
    return None


def _find_node(nodes: Any, node_type: str) -> Any:
    """Return the first node of ``node_type``, or None."""
    if nodes is None:
        return None
    for node in nodes:
        if getattr(node, "type", None) == node_type:
            return node
    return None


def _socket_by_name(sockets: Any, name: str) -> Any:
    """Return the named socket, or None when there is no such socket."""
    if sockets is None:
        return None
    getter = getattr(sockets, "get", None)
    if callable(getter):
        try:
            socket = getter(name)
        except Exception:
            socket = None
        if socket is not None:
            return socket
    try:
        return sockets[name]
    except (KeyError, IndexError, TypeError):
        return None


def _driving_emission_node(nodes: Any) -> Any:
    """Return the Emission node that feeds ``ShaderNodeOutputLight.Surface``.

    A light tree can hold several emission nodes, and node order says nothing
    about which one the renderer reads. Following the link back from the light
    output is what makes the difference between writing the node that lights the
    scene and writing an orphan that renders nothing. Returns None when the link
    cannot be traced.
    """
    output = _find_node(nodes, "OUTPUT_LIGHT")
    if output is None:
        return None
    surface = _socket_by_name(getattr(output, "inputs", None), "Surface")
    if surface is None:
        return None
    links = getattr(surface, "links", None)
    if not links:
        return None
    try:
        link = links[0]
    except (IndexError, KeyError, TypeError):
        return None
    source_name = getattr(getattr(link, "from_node", None), "name", None)
    if not isinstance(source_name, str):
        return None
    for node in nodes:
        if getattr(node, "name", None) == source_name:
            return node
    return None


def _ensure_emission_node(node_tree: Any) -> Tuple[Any, Optional[dict]]:
    """Return the light's driving Emission node, or an error for the caller.

    IES shapes a light by driving an emission node's ``Strength`` input, so the
    node it is attached to has to be the one the renderer reads. When the light
    output is already driven by something that is not an emission node there is
    no Strength input to drive at all, and attaching to any other emission node
    in the tree would wire the profile into something that renders nothing while
    still passing every check on the node itself. That case is refused rather
    than guessed.
    """
    nodes = node_tree.nodes

    driving = _driving_emission_node(nodes)
    if driving is not None:
        if getattr(driving, "type", None) == "EMISSION":
            return driving, None
        # Something other than an emission shader feeds the light output, so the
        # profile has nowhere to land that the renderer would read.
        node_type = getattr(driving, "type", None) or "unknown"
        return None, skill_error(
            f"Light output is driven by a {node_type} node, not an emission shader",
            f"IES drives an emission node's Strength input, but ShaderNodeOutputLight is fed by "
            f"'{node_type}'. Remove that node or route the light through an emission shader first.",
        )

    # Nothing drives the output yet, so the light is free to be taken over.
    emission = _find_node(nodes, "EMISSION")
    if emission is None:
        emission = nodes.new("ShaderNodeEmission")

    output = _find_node(nodes, "OUTPUT_LIGHT")
    if output is None:
        output = nodes.new("ShaderNodeOutputLight")
    surface = _socket_by_name(getattr(output, "inputs", None), "Surface")
    if surface is not None and not getattr(surface, "is_linked", False):
        node_tree.links.new(_first_socket(getattr(emission, "outputs", None)), surface)
    return emission, None


def _ies_node_on(light: Any) -> Any:
    """Return the light's existing IES node, or None."""
    node_tree = getattr(light, "node_tree", None)
    if node_tree is None:
        return None
    return _find_node(getattr(node_tree, "nodes", None), IES_NODE_TREE_TYPE)


def _remove_ies_nodes(node_tree: Any) -> int:
    """Delete every IES node from a light tree; return how many went away."""
    nodes = getattr(node_tree, "nodes", None)
    if nodes is None:
        return 0
    removed = 0
    for node in [node for node in nodes if getattr(node, "type", None) == IES_NODE_TREE_TYPE]:
        try:
            nodes.remove(node)
            removed += 1
        except Exception:
            # A node that cannot be removed must not hide the ones that can.
            continue
    return removed


def _remove_ies_strength_links(node_tree: Any) -> int:
    """Drop only the Strength links an IES node was driving; return how many.

    Clearing must not touch anything the user wired themselves. An emission
    node's Strength can be driven by a Value node, a driver, or a fallback the
    rigger set up, and removing that to "tidy up" would silently undo their work
    while still reporting success. So a link is only removed when the node on
    the far end is one of ours.

    Every emission node is checked, not just the one driving the light output,
    so a profile attached before this tool refused that shape is still cleaned
    up rather than left behind.
    """
    nodes = getattr(node_tree, "nodes", None)
    if nodes is None:
        return 0
    removed = 0
    for node in nodes:
        if getattr(node, "type", None) != "EMISSION":
            continue
        strength = _socket_by_name(getattr(node, "inputs", None), "Strength")
        links = getattr(strength, "links", None)
        if not links:
            continue
        for link in list(links):
            if getattr(getattr(link, "from_node", None), "type", None) != IES_NODE_TREE_TYPE:
                continue
            try:
                node_tree.links.remove(link)
                removed += 1
            except Exception:
                # A link that will not go must not stop the rest from going.
                continue
    return removed


def _ies_node_from_link(link: Any) -> Any:
    """Return the IES node at the far end of a link, or None.

    Used to find the node that is currently driving an emission node's Strength
    input, which is the only one whose profile actually reaches the render.
    """
    if link is None:
        return None
    node = getattr(link, "from_node", None)
    if getattr(node, "type", None) != IES_NODE_TREE_TYPE:
        return None
    return node


def _ies_link_is_from(emission: Any, ies: Any) -> bool:
    """True when ``ies`` is the node driving ``emission``'s Strength input.

    Compares by node name rather than identity. Blender returns a fresh wrapper
    object on every attribute access, so a node reached through a link is never
    identity-equal to the same node reached by iterating the tree -- an ``is``
    check here would report failure for a wiring that is perfectly correct.
    Node names are unique within a tree, which makes the name check exact.
    """
    link = _strength_link(emission)
    if link is None:
        return False
    source = getattr(link, "from_node", None)
    if getattr(source, "type", None) != IES_NODE_TREE_TYPE:
        return False
    expected = getattr(ies, "name", None)
    actual = getattr(source, "name", None)
    if not isinstance(expected, str) or not isinstance(actual, str):
        # Without names to compare, fall back to identity rather than assume.
        return source is ies
    return actual == expected


def _socket_identity(socket: Any) -> Optional[Tuple[str, str]]:
    """Return a stable identifier for a socket, or None when it has none.

    Blender hands out a fresh Python wrapper for a socket on every access, so
    two wrappers for the same socket are not identity-equal. Node names are
    unique within a tree and socket names are unique within a node, so the pair
    identifies a socket without relying on object identity.
    """
    if socket is None:
        return None
    node_name = getattr(getattr(socket, "node", None), "name", None)
    socket_name = getattr(socket, "name", None)
    if not isinstance(node_name, str) or not isinstance(socket_name, str):
        return None
    return (node_name, socket_name)


def _strength_link_is(emission: Any, socket: Any) -> bool:
    """True when ``socket`` is what currently drives ``emission``'s Strength.

    Used to confirm a restored link really landed. The socket being compared was
    captured from the link that was removed, while the one read back belongs to
    the link that replaced it -- two different link objects, so an identity
    check between them would report "not restored" for a restore that worked.
    Comparison is therefore by stable identifiers, with identity as a fallback
    for objects that expose neither a node nor a name.
    """
    if socket is None:
        return False
    link = _strength_link(emission)
    if link is None:
        return False
    current = getattr(link, "from_socket", None)
    if current is None:
        return False
    expected = _socket_identity(socket)
    actual = _socket_identity(current)
    if expected is not None and actual is not None:
        return expected == actual
    return current is socket


def _strength_link(emission: Any) -> Any:
    """Return the link driving an emission node's Strength input, or None."""
    strength = _socket_by_name(getattr(emission, "inputs", None), "Strength")
    if strength is None:
        return None
    links = getattr(strength, "links", None)
    if not links:
        return None
    try:
        return links[0]
    except (IndexError, KeyError, TypeError):
        return None


def set_light_ies(
    light_name: str,
    ies_path: Optional[str] = None,
    strength: Optional[float] = None,
    clear: bool = False,
) -> dict:
    """Attach an IES photometric profile to a light.

    Blender has no ``Light.ies_file`` property. A photometric profile is a
    ``ShaderNodeTexIES`` in the light's shader tree whose ``Fac`` output drives
    the emission node's ``Strength`` input, so that is what this builds.

    Two things decide whether the profile actually reaches the render, and both
    are verified here rather than assumed:

    * the node has to feed the emission node that drives the light output -- an
      emission node that renders nothing would make the whole call a no-op; and
    * an external profile has to point at a file that exists. Blender accepts a
      missing path without complaint and then renders the light unshaped, which
      is the failure this check exists to catch.

    The node's ``Vector`` input is deliberately left unconnected: the renderer
    resolves the profile direction from the light itself, and connecting a
    Geometry node there mis-aims the beam.

    Args:
        light_name: Light to shape.
        ies_path: Path to an ``.ies`` photometric file. Required unless ``clear``.
        strength: Optional multiplier on the profile's contribution.
        clear: Remove the IES node instead of setting one.
    """
    if not clear and not ies_path:
        return skill_error(
            "No IES profile supplied",
            "Provide ies_path, or clear=true to remove an existing profile.",
        )

    try:
        import bpy

        obj, error = _resolve_light(bpy, light_name)
        if error:
            return error

        version = tuple(bpy.app.version[:3])
        if version < MIN_BLENDER_VERSION_FOR_IES:
            return skill_error(
                "IES profiles unavailable on this Blender version",
                "this build runs Blender {0}.{1}.{2}; the adapter supports {3}.{4} and newer".format(
                    version[0], version[1], version[2], MIN_BLENDER_VERSION_FOR_IES[0], MIN_BLENDER_VERSION_FOR_IES[1]
                ),
            )

        light = obj.data

        # Clearing leaves the light unshaped; the profile file is not needed.
        if clear:
            node_tree = getattr(light, "node_tree", None)
            if node_tree is None:
                return skill_success(
                    f"No IES profile on {light_name}",
                    object_name=light_name,
                    applied=False,
                    removed=0,
                    prompt="The light has no shader tree, so there is no profile to remove.",
                )
            removed = _remove_ies_nodes(node_tree)
            links_removed = _remove_ies_strength_links(node_tree)

            # Confirm the tree no longer carries a profile before calling it done.
            still_present = _ies_node_on(light) is not None
            if still_present:
                return skill_error(
                    f"IES profile not removed from {light_name}",
                    "an IES node is still present in the light's shader tree after removal.",
                )
            return skill_success(
                f"Removed IES profile from {light_name}",
                object_name=light_name,
                applied=False,
                removed=removed,
                links_removed=links_removed,
                prompt="The light renders unshaped again; render to confirm.",
            )

        # An external profile Blender cannot open shapes nothing at all, and the
        # failure is silent at render time, so the file is checked up front.
        resolved_path = os.path.abspath(os.path.expanduser(str(ies_path)))
        if not os.path.isfile(resolved_path):
            return skill_error(
                f"IES profile not found: {ies_path}",
                f"No readable file at '{resolved_path}'. Blender accepts a missing path and then "
                "renders the light unshaped, so the path is verified before it is used.",
            )

        node_tree = getattr(light, "node_tree", None)
        if node_tree is None:
            # Blender materialises the default tree once nodes are switched on.
            use_nodes = getattr(light, "use_nodes", None)
            if use_nodes is not None and not use_nodes:
                light.use_nodes = True
            node_tree = getattr(light, "node_tree", None)
        if node_tree is None:
            return skill_error(
                f"{light_name} has no shader tree",
                "this build does not expose a node tree on the light, so no IES node can be added.",
            )

        emission, ensure_error = _ensure_emission_node(node_tree)
        if ensure_error:
            return ensure_error

        # Reuse the node that is actually driving the light, so repeat calls
        # update the profile the renderer reads instead of stacking a second one.
        # Taking the first IES node in the tree is not enough: with two of them,
        # configuring the one that is not connected reports success for a profile
        # that never renders.
        target = _socket_by_name(getattr(emission, "inputs", None), "Strength")
        existing_link = _strength_link(emission)
        ies = _ies_node_from_link(existing_link)
        if ies is None:
            ies = _ies_node_on(light)
        if ies is None:
            try:
                ies = node_tree.nodes.new(IES_NODE_TYPE)
            except Exception as exc:
                return skill_error(
                    "IES profiles unavailable on this Blender version",
                    f"this build cannot create a {IES_NODE_TYPE} node ({exc}).",
                )

        ies.mode = "EXTERNAL"
        ies.filepath = resolved_path
        if strength is not None:
            strength_socket = _socket_by_name(getattr(ies, "inputs", None), "Strength")
            if strength_socket is None:
                return skill_error(
                    f"IES node on {light_name} has no Strength input",
                    "this build's IES node exposes no Strength socket, so the multiplier cannot be applied.",
                )
            strength_socket.default_value = float(strength)

        fac = _socket_by_name(getattr(ies, "outputs", None), "Fac")
        if fac is None or target is None:
            return skill_error(
                f"IES node cannot drive {light_name}",
                "the IES node has no Fac output, or the emission node has no Strength input.",
            )
        # Taking over the socket is destructive, so the previous wiring is
        # remembered and put back if anything goes wrong afterwards. Without
        # this, a link that fails to land leaves the caller being told "it did
        # not work" while the light has in fact lost whatever drove it before --
        # the caller reasonably reads a failure as "nothing changed".
        previous = None
        if existing_link is not None:
            previous = (existing_link.from_socket, existing_link.to_socket)
        previous_type = None
        if existing_link is not None:
            previous_type = getattr(getattr(existing_link, "from_node", None), "type", None)
        rewired = False

        restored = False

        def _restore_previous_link() -> None:
            """Put the previous wiring back; remember whether it actually landed.

            A restore that silently fails would leave the light un driven while
            the caller is told the previous wiring is in place, so the outcome is
            recorded and surfaced rather than assumed.
            """
            nonlocal restored
            if not rewired or previous is None:
                return
            try:
                node_tree.links.new(previous[0], previous[1])
            except Exception:
                return
            # Confirm the link is really back instead of trusting the call.
            restored = _strength_link_is(emission, previous[0])

        def _previous_state_note() -> str:
            """Describe what actually happened to the wiring we took over.

            A hardcoded "nothing was changed" would be a lie whenever the
            restore did not land, and the caller reads a failure as "nothing
            changed". So the wording follows the observed outcome.
            """
            if not rewired or previous is None:
                return "the previous wiring was left as it was."
            if restored:
                return "the previous wiring was put back, so the light renders as it did before."
            return (
                "the previous wiring could not be restored, so the light is left with nothing "
                "driving its Strength input."
            )

        # Rewire when a different IES node currently holds the socket; otherwise
        # the profile we just configured stays off the render path.
        if not _ies_link_is_from(emission, ies):
            if existing_link is not None:
                try:
                    node_tree.links.remove(existing_link)
                    # The take-over is committed the moment the old link comes
                    # off, not once the new one lands. Everything after this
                    # point has to put it back on failure, including a link
                    # attempt that raises.
                    rewired = True
                except Exception:
                    pass
            try:
                node_tree.links.new(fac, target)
            except Exception as exc:
                _restore_previous_link()
                return skill_error(
                    f"IES profile could not be wired into {light_name}",
                    f"the emission node's Strength input could not be linked ({exc}); " + _previous_state_note(),
                    previous_link=previous_type,
                    took_over_link=rewired,
                    previous_link_restored=restored if rewired else None,
                )

        # ── Verify: the node we configured is the one actually driving the
        # emission node the renderer reads. Every failure from here on puts the
        # previous wiring back before reporting, so a refusal never leaves the
        # light in a worse state than it was found.
        confirmed = ies

        def _refuse(message: str, error: str) -> dict:
            _restore_previous_link()
            detail = (error or "").rstrip()
            if detail and not detail.endswith("."):
                detail += "."
            return skill_error(
                message,
                (detail + " " + _previous_state_note()).strip(),
                previous_link=previous_type,
                took_over_link=rewired and previous is not None,
                previous_link_restored=restored if (rewired and previous is not None) else None,
            )

        if _ies_node_on(light) is None:
            return _refuse(
                f"IES profile not applied to {light_name}",
                "no IES node is present in the light's shader tree after the write.",
            )

        confirmed_path = getattr(confirmed, "filepath", None)
        if confirmed_path and os.path.abspath(os.path.expanduser(str(confirmed_path))) != resolved_path:
            return _refuse(
                f"IES profile not applied to {light_name}",
                f"the node points at '{confirmed_path}', not '{resolved_path}'.",
            )

        if not _ies_link_is_from(emission, confirmed):
            return _refuse(
                f"IES profile is not driving {light_name}",
                "the IES node's Fac output did not take over the emission node's Strength input, "
                "so the profile would not render",
            )

        strength_socket = _socket_by_name(getattr(confirmed, "inputs", None), "Strength")
        return skill_success(
            f"Set IES profile on {light_name}",
            object_name=light_name,
            applied=True,
            ies_path=resolved_path,
            mode="EXTERNAL",
            node_name=getattr(confirmed, "name", None),
            strength=getattr(strength_socket, "default_value", None),
            # Taking over somebody else's wiring is a real change to their scene,
            # so it is reported rather than done quietly.
            # Only report a take-over when one actually happened. Reusing the
            # existing IES node replaces nothing, and reporting the node it
            # happens to be wired from would claim a change that did not occur.
            replaced_link=previous_type if rewired else None,
            prompt="IES shapes the light in Cycles and EEVEE Next; render to see the beam.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to set IES profile on {light_name}")
