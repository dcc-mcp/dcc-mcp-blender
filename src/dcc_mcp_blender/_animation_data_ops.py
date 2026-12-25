"""Animation data management, Action lifecycle, F-curve detail, and timeline tools.

Contracts are deliberately separated from keyframe insertion and NLA strip
editing: Action ownership, animation data lifecycle, and strip edits are each
their own operation so callers can see exactly what changed. Every result
returns data-block user counts and active Action / NLA state so an agent can
avoid orphaning an Action or mutating the wrong owner.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from dcc_mcp_core.skill import skill_error, skill_exception, skill_success

# Keep this module import-safe on Python 3.7 (Maya 2022 / Blender 2.83 hosts).
# Runtime type hints in this file are quoted where they use built-in generics.
from dcc_mcp_blender._nla_ops import (
    _action_fcurves,
    _animated_object,
    _animation_data,
    _iter_items,
    _track_context,
    _UnsupportedHost,
)

_MODIFIER_TYPES = (
    "CYCLES",
    "GENERATOR",
    "FNGENERATOR",
    "ENVELOPE",
    "NOISE",
    "LIMITS",
    "STEPPED",
    "SMOOTH",
)
_BLEND_MODES = ("REPLACE", "ADD", "MULTIPLY")


def _users_of(datablock: Any) -> Optional[int]:
    users = getattr(datablock, "users", None)
    return int(users) if isinstance(users, (int, float)) else None


def _action_fcurves_any(action: Any) -> List[Any]:
    """Return fcurves from legacy or Blender 4.4+/5.x layered Actions.

    Layered Actions store curves inside channelbags selected by slot handle.
    Iterating every channelbag keeps inspection and retiming usable on 5.x,
    where ``Action.fcurves`` no longer exists.
    """
    try:
        return _action_fcurves(action)
    except _UnsupportedHost:
        pass
    curves: List[Any] = []
    for layer in _iter_items(getattr(action, "layers", [])):
        for strip in _iter_items(getattr(layer, "strips", [])):
            for bag in _iter_items(getattr(strip, "channelbags", [])):
                curves.extend(_iter_items(getattr(bag, "fcurves", [])))
    return curves


def _action_groups(action: Any) -> List[str]:
    """Return group names from legacy Actions or layered channelbags."""
    names: List[str] = []
    for group in _iter_items(getattr(action, "groups", [])):
        name = group if isinstance(group, str) else getattr(group, "name", None)
        if name and name not in names:
            names.append(name)
    for fcurve in _action_fcurves_any(action):
        name = _fcurve_group_name(fcurve)
        if name and name not in names:
            names.append(name)
    for layer in _iter_items(getattr(action, "layers", [])):
        for strip in _iter_items(getattr(layer, "strips", [])):
            for bag in _iter_items(getattr(strip, "channelbags", [])):
                for group in _iter_items(getattr(bag, "groups", [])):
                    name = getattr(group, "name", None)
                    if name and name not in names:
                        names.append(name)
    return names


def _fcurve_group_name(fcurve: Any) -> Optional[str]:
    def _name(group: Any) -> Optional[str]:
        if isinstance(group, str):
            return group
        return getattr(group, "name", None)

    group = getattr(fcurve, "group", None)
    name = _name(group)
    if name:
        return name
    groups = getattr(fcurve, "groups", None)
    for candidate in _iter_items(groups):
        name = _name(candidate)
        if name:
            return name
    return None


def _action_summary(action: Any, source: str = "file") -> Dict[str, Any]:
    """Summarize an Action without assuming a specific Blender version's API."""
    frame_range = getattr(action, "frame_range", None) or getattr(action, "curve_frame_range", None)
    try:
        range_value = [float(frame_range[0]), float(frame_range[1])] if frame_range is not None else []
    except (TypeError, IndexError, ValueError):
        range_value = []
    slots = [
        {
            "identifier": getattr(slot, "identifier", None),
            "target_id_type": getattr(slot, "target_id_type", None),
            "name_display": getattr(slot, "name_display", None),
            "users": _users_of(slot),
        }
        for slot in _iter_items(getattr(action, "slots", []))
    ]
    layers = [
        {
            "name": getattr(layer, "name", None),
            "strip_count": len(_iter_items(getattr(layer, "strips", []))),
        }
        for layer in _iter_items(getattr(action, "layers", []))
    ]
    return {
        "name": getattr(action, "name", ""),
        "users": _users_of(action),
        "use_fake_user": bool(getattr(action, "use_fake_user", False)),
        "frame_range": range_value,
        "fcurve_count": len(_action_fcurves_any(action)),
        "slot_count": len(slots) if getattr(action, "slots", None) is not None else None,
        "layer_count": len(layers) if getattr(action, "layers", None) is not None else None,
        "slots": slots,
        "layers": layers,
        "source": source,
    }


def _animation_state(bpy: Any, object_name: Optional[str] = None) -> Dict[str, Any]:
    """Report the animation_data attachment and active Action / NLA state."""
    obj = None
    if object_name:
        obj = bpy.data.objects.get(object_name) if hasattr(bpy.data, "objects") else None
    elif getattr(bpy.context, "active_object", None) is not None:
        obj = bpy.context.active_object

    state: Dict[str, Any] = {"object_name": getattr(obj, "name", None) if obj is not None else None}
    if obj is None:
        state["has_animation_data"] = False
        state["active_action"] = None
        state["action_slot"] = None
        state["nla_track_count"] = 0
        state["nla_tracks"] = []
        return state

    data = getattr(obj, "animation_data", None)
    if data is None:
        state["has_animation_data"] = False
        state["active_action"] = None
        state["action_slot"] = None
        state["nla_track_count"] = 0
        state["nla_tracks"] = []
        return state

    action = getattr(data, "action", None)
    slot = getattr(data, "action_slot", None)
    tracks = _iter_items(getattr(data, "nla_tracks", []))
    state.update(
        {
            "has_animation_data": True,
            "active_action": {
                "name": getattr(action, "name", None),
                "users": _users_of(action),
                "use_fake_user": bool(getattr(action, "use_fake_user", False)),
            }
            if action is not None
            else None,
            "action_slot": {
                "identifier": getattr(slot, "identifier", None),
                "target_id_type": getattr(slot, "target_id_type", None),
            }
            if slot is not None
            else None,
            "nla_track_count": len(tracks),
            "nla_tracks": [_track_context(track) for track in tracks],
        }
    )
    return state


def _resolve_action(bpy: Any, action_name: str) -> Tuple[Any, Optional[dict]]:
    actions = getattr(bpy.data, "actions", None)
    action = actions.get(action_name) if actions is not None and hasattr(actions, "get") else None
    if action is None:
        return None, skill_error(f"Action not found: {action_name}", f"No action named '{action_name}'.")
    return action, None


def _require_function(name: str, owner: Any) -> Tuple[Optional[Any], Optional[dict]]:
    fn = getattr(owner, name, None)
    if not callable(fn):
        return None, skill_error(
            "Action operation unavailable",
            f"The running Blender does not expose {type(owner).__name__}.{name}.",
        )
    return fn, None


def _active_action_and_data(obj: Any) -> Tuple[Any, Any]:
    data = getattr(obj, "animation_data", None)
    return getattr(data, "action", None), data


def _slot_for_action(bpy: Any, obj: Any, action: Any) -> Any:
    """Find the action slot matching this object's ID type (Blender 4.4+)."""
    slots = _iter_items(getattr(action, "slots", []))
    if not slots:
        return None
    id_type = getattr(obj, "id_type", None)
    if id_type is None:
        id_type = getattr(getattr(obj, "bl_rna", None), "identifier", type(obj).__name__).upper()
    for slot in slots:
        if getattr(slot, "target_id_type", None) == id_type:
            return slot
    return slots[0]


def _frame_of_point(point: Any) -> float:
    co = getattr(point, "co", None)
    if co is None:
        return 0.0
    if hasattr(co, "x"):
        return float(co.x)
    return float(co[0])


def _value_of_point(point: Any) -> float:
    co = getattr(point, "co", None)
    if co is None:
        return 0.0
    if hasattr(co, "y"):
        return float(co.y)
    return float(co[1])


def _interpolation_of_point(point: Any) -> Optional[str]:
    value = getattr(point, "interpolation", None)
    return str(value) if value is not None else None


def _fcurve_summary(fcurve: Any) -> Dict[str, Any]:
    points = _iter_items(getattr(fcurve, "keyframe_points", []))
    frames = [_frame_of_point(point) for point in points]
    modifiers = [
        {
            "type": getattr(mod, "type", None),
            "mute": bool(getattr(mod, "mute", False)),
        }
        for mod in _iter_items(getattr(fcurve, "modifiers", []))
    ]
    return {
        "data_path": getattr(fcurve, "data_path", ""),
        "array_index": getattr(fcurve, "array_index", None),
        "group": _fcurve_group_name(fcurve),
        "extrapolation": getattr(fcurve, "extrapolation", None),
        "keyframe_count": len(points),
        "frame_range": [min(frames), max(frames)] if frames else [],
        "modifiers": modifiers,
    }


def _matching_fcurves(
    action: Any,
    data_path: Optional[str],
    array_index: Optional[int],
    slot_identifier: Optional[str] = None,
) -> List[Any]:
    if slot_identifier:
        handles = {
            getattr(slot, "handle", None)
            for slot in _iter_items(getattr(action, "slots", []))
            if getattr(slot, "identifier", None) == slot_identifier
        }
        result = []
        for layer in _iter_items(getattr(action, "layers", [])):
            for strip in _iter_items(getattr(layer, "strips", [])):
                for bag in _iter_items(getattr(strip, "channelbags", [])):
                    if getattr(bag, "slot_handle", None) in handles:
                        result.extend(_iter_items(getattr(bag, "fcurves", [])))
    else:
        result = _action_fcurves_any(action)
    filtered = []
    for fcurve in result:
        path = getattr(fcurve, "data_path", "")
        if data_path and path != data_path and not path.endswith(f".{data_path}"):
            continue
        if array_index is not None and getattr(fcurve, "array_index", None) != int(array_index):
            continue
        filtered.append(fcurve)
    return filtered


def _action_or_object_error(bpy: Any, object_name: str) -> Tuple[Any, Any, Optional[dict]]:
    obj, error = _animated_object(bpy, object_name)
    if error:
        return None, None, error
    return obj, _animation_data(obj, create=False), None


# ---------------------------------------------------------------------------
# Action lifecycle
# ---------------------------------------------------------------------------


def manage_animation_action(
    operation: str,
    action_name: str,
    new_name: Optional[str] = None,
    object_name: Optional[str] = None,
    use_fake_user: Optional[bool] = None,
) -> dict:
    """Create, rename, duplicate, assign, unassign, or remove an Action.

    ``operation`` is one of ``create``, ``rename``, ``duplicate``, ``assign``,
    ``unassign``, ``remove``. Action ownership and keyframe edits are separate
    contracts. Deleting an Action never removes keyframes or NLA strips from
    other data-blocks; the returned user counts make sharing visible.
    """
    op = str(operation or "").lower()
    valid = {"create", "rename", "duplicate", "assign", "unassign", "remove"}
    if op not in valid:
        return skill_error("Unsupported operation", f"Use one of: {', '.join(sorted(valid))}.")
    if not isinstance(action_name, str) or not action_name.strip():
        return skill_error("Invalid action_name", "action_name must be a non-empty string.")
    if op in {"rename", "duplicate"} and (not isinstance(new_name, str) or not new_name.strip()):
        return skill_error("Invalid new_name", f"{op} requires a non-empty new_name.")
    if op == "assign" and not isinstance(object_name, str):
        return skill_error("Invalid object_name", "assign requires an object_name.")
    if op == "unassign" and not object_name:
        return skill_error("Invalid object_name", "unassign requires an object_name.")
    if op == "create" and object_name:
        return skill_error("Invalid arguments", "create does not take object_name; use assign to attach an Action.")
    if op == "remove" and use_fake_user is not None:
        return skill_error(
            "Invalid arguments", "use_fake_user is only valid for create, rename, duplicate, and assign."
        )

    try:
        import bpy

        actions = getattr(bpy.data, "actions", None)
        if actions is None:
            return skill_error("Blender not available", "bpy.data.actions is unavailable.")

        obj = None
        if object_name:
            obj, error = _animated_object(bpy, object_name)
            if error:
                return error

        action = None
        state: Dict[str, Any] = {}

        if op == "create":
            if actions.get(action_name) is not None:
                return skill_error(
                    "Action already exists",
                    f"An Action named '{action_name}' already exists; use duplicate or rename.",
                )
            new_fn, err = _require_function("new", actions)
            if err:
                return err
            action = new_fn(action_name)
        else:
            action, err = _resolve_action(bpy, action_name)
            if err:
                return err

        if op == "rename":
            if getattr(action, "name", None) == new_name:
                return skill_error("No action changes supplied", f"Action is already named '{new_name}'.")
            if actions.get(new_name) is not None:
                return skill_error("Action already exists", f"An Action named '{new_name}' already exists.")
            action.name = new_name
        elif op == "duplicate":
            if actions.get(new_name) is not None:
                return skill_error("Action already exists", f"An Action named '{new_name}' already exists.")
            copy_fn, err = _require_function("copy", action)
            if err:
                return err
            action = copy_fn()
            action.name = new_name
        elif op == "assign":
            data = _animation_data(obj, create=True)
            if data is None:
                return skill_error(
                    "Animation data unavailable", f"Blender would not create animation_data on {object_name}."
                )
            old = getattr(data, "action", None)
            old_name = getattr(old, "name", None)
            data.action = action
            # Blender 4.4+ layered Actions require an explicit slot on the
            # owning data-block; legacy Actions ignore this attribute.
            if getattr(action, "slots", None) is not None:
                slot = getattr(data, "action_slot", None)
                wanted = _slot_for_action(bpy, obj, action)
                if wanted is not None and (
                    slot is None or getattr(slot, "identifier", None) != getattr(wanted, "identifier", None)
                ):
                    data.action_slot = wanted
            state["previous_action"] = old_name
            state["previous_action_users"] = _users_of(old)
        elif op == "unassign":
            data = getattr(obj, "animation_data", None)
            old = getattr(data, "action", None) if data is not None else None
            if old is None:
                return skill_error("No active action", f"{object_name} has no active Action to unassign.")
            if getattr(old, "name", None) != action_name:
                return skill_error(
                    "Action is not assigned",
                    f"{object_name} has active Action '{getattr(old, 'name', None)}', not '{action_name}'.",
                )
            state["previous_action"] = getattr(old, "name", None)
            state["previous_action_users"] = _users_of(old)
            data.action = None
            action = old
        elif op == "remove":
            # A fake user keeps an Action alive (users >= 1 in real Blender), so
            # check it first; then refuse any remaining real user.
            if bool(getattr(action, "use_fake_user", False)):
                return skill_error(
                    "Action has a fake user",
                    f"Action '{action_name}' has use_fake_user=True; clear it before removal.",
                )
            users = _users_of(action)
            if users is not None and users > 0:
                return skill_error(
                    "Action still in use",
                    f"Action '{action_name}' has {users} user(s). Unassign it from every owner "
                    "before removal; use manage_animation_data for orphan cleanup.",
                )
            removed = _action_summary(action, source="removed")
            actions.remove(action)
            state["removed_action"] = removed
            state["object"] = _animation_state(bpy, object_name)
            return skill_success(
                f"Removed Action {action_name}",
                operation=op,
                action=None,
                remaining_actions=_action_summaries(actions),
                **state,
            )

        if op in {"create", "rename", "duplicate", "assign"} and use_fake_user is not None:
            action.use_fake_user = bool(use_fake_user)

        summary = _action_summary(
            action,
            source="active"
            if getattr(obj, "animation_data", None) is not None
            and getattr(getattr(obj, "animation_data", None), "action", None) is action
            else "file",
        )
        state["object"] = _animation_state(bpy, object_name)
        return skill_success(
            f"{op.capitalize()} Action {getattr(action, 'name', '')}",
            operation=op,
            action=summary,
            remaining_actions=_action_summaries(actions),
            **state,
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to {op} Action {action_name}")


def _action_summaries(actions: Any) -> List[Dict[str, Any]]:
    return [_action_summary(action) for action in _iter_items(actions)]


# ---------------------------------------------------------------------------
# F-curve inspection, groups, slots, and modifiers
# ---------------------------------------------------------------------------


def inspect_animation_fcurves(
    action_name: str,
    data_path: Optional[str] = None,
    array_index: Optional[int] = None,
    include_keyframes: bool = False,
    slot_identifier: Optional[str] = None,
) -> dict:
    """Inspect F-curves, groups, slots, ranges, extrapolation, and modifiers."""
    try:
        import bpy

        action, err = _resolve_action(bpy, action_name)
        if err:
            return err
        curves = _matching_fcurves(action, data_path, array_index, slot_identifier)
        if slot_identifier and not any(
            getattr(slot, "identifier", None) == slot_identifier for slot in _iter_items(getattr(action, "slots", []))
        ):
            return skill_error("Slot not found", f"Action '{action_name}' has no slot '{slot_identifier}'.")

        summaries = []
        for fcurve in curves:
            summary = _fcurve_summary(fcurve)
            if include_keyframes:
                summary["keyframes"] = [
                    {
                        "frame": _frame_of_point(point),
                        "value": _value_of_point(point),
                        "interpolation": _interpolation_of_point(point),
                    }
                    for point in _iter_items(getattr(fcurve, "keyframe_points", []))
                ]
            summaries.append(summary)

        groups = _action_groups(action)
        slots = [
            {
                "identifier": getattr(slot, "identifier", None),
                "target_id_type": getattr(slot, "target_id_type", None),
                "name_display": getattr(slot, "name_display", None),
                "users": _users_of(slot),
            }
            for slot in _iter_items(getattr(action, "slots", []))
            if not slot_identifier or getattr(slot, "identifier", None) == slot_identifier
        ]
        frames = [frame for summary in summaries for frame in summary["frame_range"]]
        return skill_success(
            f"Found {len(summaries)} fcurve(s) in {action_name}",
            action=_action_summary(action),
            data_path=data_path,
            array_index=array_index,
            slot_identifier=slot_identifier,
            count=len(summaries),
            keyframe_range=[min(frames), max(frames)] if frames else [],
            fcurves=summaries,
            groups=groups,
            slots=slots,
            prompt="Use set_action_fcurve_modifier to add bounded curve modifiers.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to inspect fcurves in {action_name}")


def _modifier_summary(mod: Any) -> Dict[str, Any]:
    """Snapshot RNA fields before a modifier can be invalidated by removal."""
    return {"type": getattr(mod, "type", None), "mute": bool(getattr(mod, "mute", False))}


def _apply_modifier_settings(
    mod: Any, mode: Optional[str], value: Optional[float], muted: Optional[bool]
) -> Optional[str]:
    """Apply modifier fields; return an error string if the host lacks one."""
    if mode is not None:
        try:
            current = getattr(mod, "blend_mode")
            if current is None:
                return "Blender's F-curve modifier no longer exposes blend_mode; omit mode on this version."
            setattr(mod, "blend_mode", str(mode).upper())
        except (AttributeError, TypeError):
            return "Blender's F-curve modifier no longer exposes blend_mode; omit mode on this version."
    if value is not None:
        if not hasattr(mod, "value"):
            return "This F-curve modifier has no value property; omit value."
        mod.value = float(value)
    if muted is not None:
        mod.mute = bool(muted)
    return None


def set_action_fcurve_modifier(
    action_name: str,
    operation: str,
    data_path: Optional[str] = None,
    array_index: Optional[int] = None,
    modifier_type: Optional[str] = None,
    modifier_index: Optional[int] = None,
    mode: Optional[str] = None,
    value: Optional[float] = None,
    muted: Optional[bool] = None,
    slot_identifier: Optional[str] = None,
) -> dict:
    """Add, update, or remove an F-curve modifier (e.g. CYCLES for looping)."""
    op = str(operation or "").lower()
    if op not in {"add", "update", "remove"}:
        return skill_error("Unsupported operation", "Use add, update, or remove.")
    if op == "add" and not modifier_type:
        return skill_error("Invalid modifier_type", "add requires a modifier_type.")
    if modifier_type is not None and str(modifier_type).upper() not in _MODIFIER_TYPES:
        return skill_error("Unsupported modifier_type", f"Supported values: {', '.join(_MODIFIER_TYPES)}.")
    if mode is not None and str(mode).upper() not in _BLEND_MODES:
        return skill_error("Unsupported mode", f"Supported values: {', '.join(_BLEND_MODES)}.")
    if op in {"update", "remove"} and modifier_index is None:
        return skill_error("Invalid modifier_index", f"{op} requires modifier_index.")
    if op == "update" and all(v is None for v in (mode, value, muted)):
        return skill_error("No modifier changes supplied", "Provide at least one of mode, value, or muted.")

    try:
        import bpy

        action, err = _resolve_action(bpy, action_name)
        if err:
            return err
        curves = _matching_fcurves(action, data_path, array_index, slot_identifier)
        if not curves:
            return skill_error("No matching fcurves", f"No fcurve in '{action_name}' matches the filter.")

        affected = []
        for fcurve in curves:
            mods = getattr(fcurve, "modifiers", None)
            if mods is None:
                return skill_error("Fcurve modifiers unavailable", "This Blender build exposes no fcurve.modifiers.")
            if op == "add":
                mod = mods.new(str(modifier_type).upper())
                problem = _apply_modifier_settings(mod, mode, value, muted)
                if problem:
                    mods.remove(mod)
                    return skill_error("Modifier setting unavailable", problem)
                summary = _modifier_summary(mod)
            else:
                items = _iter_items(mods)
                try:
                    idx = int(modifier_index)
                except (TypeError, ValueError):
                    return skill_error("Invalid modifier_index", "modifier_index must be an integer.")
                if idx < 0 or idx >= len(items):
                    return skill_error(
                        "Modifier not found",
                        f"Fcurve {getattr(fcurve, 'data_path', '')}[{getattr(fcurve, 'array_index', 0)}] "
                        f"has no modifier at index {idx}.",
                    )
                mod = items[idx]
                if op == "update":
                    problem = _apply_modifier_settings(mod, mode, value, muted)
                    if problem:
                        return skill_error("Modifier setting unavailable", problem)
                    summary = _modifier_summary(mod)
                else:
                    summary = _modifier_summary(mod)
                    mods.remove(mod)
            affected.append(
                {
                    "data_path": getattr(fcurve, "data_path", ""),
                    "array_index": getattr(fcurve, "array_index", None),
                    "modifier": summary,
                }
            )

        return skill_success(
            f"{op.capitalize()} fcurve modifier on {len(affected)} curve(s)",
            operation=op,
            action=_action_summary(action),
            count=len(affected),
            affected=affected,
            prompt="Use inspect_animation_fcurves to verify modifiers.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to {op} fcurve modifier on {action_name}")


# ---------------------------------------------------------------------------
# NLA track state and reordering
# ---------------------------------------------------------------------------


def set_nla_track(
    object_name: str,
    track_name: str,
    muted: Optional[bool] = None,
    is_solo: Optional[bool] = None,
    move_to_index: Optional[int] = None,
) -> dict:
    """Mute, solo, or reorder an NLA track (does not edit its strips)."""
    if all(value is None for value in (muted, is_solo, move_to_index)):
        return skill_error("No track changes supplied", "Provide at least one of muted, is_solo, or move_to_index.")
    try:
        import bpy

        obj, data, err = _action_or_object_error(bpy, object_name)
        if err:
            return err
        tracks = getattr(data, "nla_tracks", None) if data is not None else None
        if tracks is None or len(_iter_items(tracks)) == 0:
            return skill_error("No NLA tracks", f"{object_name} has no NLA tracks.")
        track = None
        for candidate in _iter_items(tracks):
            if getattr(candidate, "name", None) == track_name:
                track = candidate
                break
        if track is None:
            return skill_error(
                f"Track not found: {track_name}", f"{object_name} has no NLA track named '{track_name}'."
            )

        items = _iter_items(tracks)
        old_index = items.index(track)
        applied: Dict[str, Any] = {}
        if muted is not None:
            track.mute = bool(muted)
            applied["muted"] = bool(track.mute)
        if is_solo is not None:
            track.is_solo = bool(is_solo)
            applied["is_solo"] = bool(track.is_solo)
        if move_to_index is not None:
            target = int(move_to_index)
            if target < 0 or target >= len(items):
                return skill_error("Invalid move_to_index", f"move_to_index must be between 0 and {len(items) - 1}.")
            if target != old_index:
                move_fn = getattr(tracks, "move", None)
                if callable(move_fn):
                    # RNA NlaTracks.move takes a delta relative to the current index.
                    move_fn(old_index, target - old_index)
                else:
                    # Blender 5.x removed NlaTracks.move; rebuild the stack from
                    # a full snapshot so track flags and strips are preserved.
                    # Snapshot every strip before removing any track: deleting a
                    # track invalidates its RNA strips, so reading action/type
                    # afterwards raises ReferenceError in real Blender.
                    remove_fn = getattr(tracks, "remove", None)
                    add_fn = getattr(tracks, "new", None)
                    if not callable(remove_fn) or not callable(add_fn):
                        return skill_error("Track reorder unavailable", "This Blender build cannot reorder NLA tracks.")
                    track_fields = ("mute", "is_solo", "lock", "select")
                    strip_fields = (
                        "frame_end",
                        "action_frame_start",
                        "action_frame_end",
                        "blend_type",
                        "extrapolation",
                        "blend_in",
                        "blend_out",
                        "influence",
                        "repeat",
                        "scale",
                        "use_reverse",
                        "use_auto_blend",
                        "use_sync_length",
                        "use_animated_influence",
                        "use_animated_time",
                        "use_animated_time_cyclic",
                        "mute",
                        "select",
                        "action_slot",
                    )
                    snapshot = []
                    for item in items:
                        strips_snapshot = []
                        for strip in _iter_items(getattr(item, "strips", [])):
                            action = getattr(strip, "action", None)
                            if action is None:
                                # Non-CLIP strips (TRANSITION/META/SOUND) have no
                                # Action to recreate; refuse before mutating the
                                # track stack instead of silently dropping them.
                                return skill_error(
                                    f"Cannot reorder NLA track '{track_name}': "
                                    f"strip '{getattr(strip, 'name', '')}' has no Action.",
                                    "Track reorder unavailable",
                                )
                            strips_snapshot.append(
                                {
                                    "name": getattr(strip, "name", ""),
                                    "type": getattr(strip, "type", None),
                                    "action": action,
                                    "frame_start": getattr(strip, "frame_start", 1),
                                    "fields": {name: getattr(strip, name, None) for name in strip_fields},
                                }
                            )
                        snapshot.append(
                            {
                                "name": getattr(item, "name", ""),
                                "fields": {name: getattr(item, name, None) for name in track_fields},
                                "strips": strips_snapshot,
                            }
                        )
                    moved = snapshot.pop(old_index)
                    snapshot.insert(target, moved)
                    for item in list(items):
                        remove_fn(item)
                    for spec in snapshot:
                        created = add_fn()
                        created.name = spec["name"]
                        for name, value in spec["fields"].items():
                            if value is not None:
                                setattr(created, name, value)
                        for strip_spec in spec["strips"]:
                            start = strip_spec["frame_start"]
                            created_strip = created.strips.new(
                                strip_spec["name"],
                                start if isinstance(start, int) else int(start),
                                strip_spec["action"],
                            )
                            for name, value in strip_spec["fields"].items():
                                if value is not None:
                                    setattr(created_strip, name, value)
                            if not isinstance(start, int) and float(start) != float(created_strip.frame_start):
                                created_strip.frame_start = float(start)
            applied["move_to_index"] = target

        current_items = _iter_items(tracks)
        return skill_success(
            f"Updated NLA track {track_name}",
            object_name=object_name,
            applied=applied,
            tracks=[_track_context(item) for item in current_items],
            animation=_animation_state(bpy, object_name),
            prompt="Use list_nla_tracks to review the stack order.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to update NLA track {track_name}")


# ---------------------------------------------------------------------------
# Animation data creation / cleanup
# ---------------------------------------------------------------------------


def manage_animation_data(object_name: str, operation: str) -> dict:
    """Create animation data or clear active Action and NLA tracks on an object.

    ``operation`` is ``create`` or ``clear``. ``clear`` detaches the active
    Action and removes NLA tracks without deleting any Action data-block, so
    shared Actions keep their user counts and keyframes intact. Use
    ``manage_animation_action(action_name=..., operation='remove')`` for
    deliberate orphan cleanup after user counts drop to zero.
    """
    op = str(operation or "").lower()
    if op not in {"create", "clear"}:
        return skill_error("Unsupported operation", "Use create or clear.")
    try:
        import bpy

        obj, error = _animated_object(bpy, object_name)
        if error:
            return error
        data = getattr(obj, "animation_data", None)
        if op == "create":
            if data is None:
                data = obj.animation_data_create()
                if data is None:
                    return skill_error(
                        "Animation data unavailable",
                        f"Blender would not create animation_data on {object_name}.",
                    )
                created = True
            else:
                created = False
        else:
            created = False
            if data is not None:
                active = getattr(data, "action", None)
                detached = getattr(active, "name", None) if active is not None else None
                data.action = None
                tracks = _iter_items(getattr(data, "nla_tracks", []))
                remove_fn = getattr(getattr(data, "nla_tracks", None), "remove", None)
                if callable(remove_fn):
                    for track in list(tracks):
                        remove_fn(track)
            else:
                detached = None

        state = _animation_state(bpy, object_name)
        result: Dict[str, Any] = {
            "object_name": object_name,
            "operation": op,
            "created": created,
            "has_animation_data": state["has_animation_data"],
            "animation": state,
            "remaining_actions": _action_summaries(getattr(bpy.data, "actions", [])),
            "prompt": (
                "Use manage_animation_action or add_nla_track to attach content."
                if op == "create"
                else "Review remaining_actions; zero-user Actions are safe to remove explicitly."
            ),
        }
        if op == "clear":
            result["detached_action"] = detached
        return skill_success(f"{op.capitalize()} animation data on {object_name}", **result)
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to {op} animation data on {object_name}")


# ---------------------------------------------------------------------------
# Timeline markers, dependencies, and bounded retiming
# ---------------------------------------------------------------------------


def inspect_animation_dependencies(object_name: Optional[str] = None) -> dict:
    """Inspect timeline ranges, markers, and animation dependencies."""
    try:
        import bpy

        scene = getattr(bpy.context, "scene", None)
        if scene is None:
            return skill_error("No scene", "bpy.context.scene is unavailable.")
        markers = [
            {
                "name": getattr(marker, "name", None),
                "frame": getattr(marker, "frame", None),
                "camera": getattr(getattr(marker, "camera", None), "name", None),
            }
            for marker in _iter_items(getattr(scene, "timeline_markers", []))
        ]
        markers.sort(key=lambda entry: (entry["frame"] is None, entry["frame"] or 0, entry["name"] or ""))

        bpy_data = getattr(bpy.data, "actions", [])
        dependency_users: Dict[str, List[str]] = {}
        for collection_name in ("objects", "cameras", "lights", "armatures", "meshes", "materials"):
            collection = getattr(bpy.data, collection_name, None)
            for datablock in _iter_items(collection):
                data = getattr(datablock, "animation_data", None)
                if data is None:
                    continue
                if getattr(data, "action", None) is not None:
                    dependency_users.setdefault(getattr(data.action, "name", ""), []).append(
                        f"{collection_name}:{getattr(datablock, 'name', '')}"
                    )
                for track in _iter_items(getattr(data, "nla_tracks", [])):
                    for strip in _iter_items(getattr(track, "strips", [])):
                        if getattr(strip, "action", None) is not None:
                            dependency_users.setdefault(getattr(strip.action, "name", ""), []).append(
                                f"{collection_name}:{getattr(datablock, 'name', '')}:nla:{getattr(track, 'name', '')}"
                            )

        drivers = []
        if object_name:
            obj, error = _animated_object(bpy, object_name)
            if error:
                return error
            data = getattr(obj, "animation_data", None)
            for driver in _iter_items(getattr(data, "drivers", [])):
                drivers.append(
                    {
                        "data_path": getattr(driver, "data_path", None),
                        "array_index": getattr(driver, "array_index", None),
                        "expression": getattr(getattr(driver, "driver", None), "expression", None),
                    }
                )

        return skill_success(
            "Animation dependencies inspected",
            frame_start=getattr(scene, "frame_start", None),
            frame_end=getattr(scene, "frame_end", None),
            frame_current=getattr(scene, "frame_current", None),
            marker_count=len(markers),
            markers=markers,
            action_users=[
                {"action": name, "users": _users_of(action), "owners": dependency_users.get(name, [])}
                for name, action in ((getattr(a, "name", ""), a) for a in _iter_items(bpy_data))
            ],
            drivers=drivers,
            animation=_animation_state(bpy, object_name),
            prompt="Use retime_animation for bounded keyframe retiming.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message="Failed to inspect animation dependencies")


def retime_animation(
    object_name: str,
    frame_start: float,
    frame_end: float,
    scale: float = 1.0,
    offset: float = 0.0,
    action_name: Optional[str] = None,
) -> dict:
    """Retime keyframes in a bounded frame range with readback.

    Applies ``new_frame = frame_start + (frame - frame_start) * scale + offset``
    to each keyframe in ``[frame_start, frame_end]``. Only explicit keyframe
    coordinates are moved; NLA strip duration is not altered.
    """
    try:
        start = float(frame_start)
        end = float(frame_end)
        factor = float(scale)
        shift = float(offset)
    except (TypeError, ValueError):
        return skill_error("Invalid retiming parameters", "frame_start, frame_end, scale, and offset must be numbers.")
    if start > end:
        return skill_error("Invalid frame range", "frame_start must be <= frame_end.")
    if not 0.01 <= factor <= 100.0:
        return skill_error("Invalid scale", "scale must be between 0.01 and 100.")
    if abs(shift) > 100000.0:
        return skill_error("Invalid offset", "offset must be between -100000 and 100000.")

    try:
        import bpy

        obj, data, err = _action_or_object_error(bpy, object_name)
        if err:
            return err
        if action_name is not None:
            action, err = _resolve_action(bpy, action_name)
            if err:
                return err
        else:
            action = getattr(data, "action", None) if data is not None else None
            if action is None:
                return skill_error(
                    "No active action", f"{object_name} has no active Action; pass action_name explicitly."
                )

        curves = _action_fcurves_any(action)

        changed = 0
        readback: List[Dict[str, Any]] = []
        for fcurve in curves:
            for point in _iter_items(getattr(fcurve, "keyframe_points", [])):
                frame = _frame_of_point(point)
                if frame < start or frame > end:
                    continue
                new_frame = start + (frame - start) * factor + shift
                co = getattr(point, "co", None)
                if co is not None and hasattr(co, "x"):
                    co.x = new_frame
                else:
                    point.co = (new_frame, _value_of_point(point))
                changed += 1
                readback.append(
                    {
                        "data_path": getattr(fcurve, "data_path", ""),
                        "array_index": getattr(fcurve, "array_index", None),
                        "frame": _frame_of_point(point),
                    }
                )
            update = getattr(fcurve, "update", None)
            if callable(update):
                update()

        return skill_success(
            f"Retimed {changed} keyframe(s)",
            object_name=object_name,
            action=_action_summary(action),
            frame_range=[start, end],
            scale=factor,
            offset=shift,
            changed_count=changed,
            readback=readback,
            animation=_animation_state(bpy, object_name),
            prompt="Use inspect_animation_fcurves to confirm the new keyframe range.",
        )
    except ImportError:
        return skill_error("Blender not available", "bpy could not be imported")
    except Exception as exc:
        return skill_exception(exc, message=f"Failed to retime animation on {object_name}")
