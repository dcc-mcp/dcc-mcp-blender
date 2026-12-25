"""Animation data management, Action lifecycle, F-curve detail, and timeline tools.

Contracts are deliberately separated from keyframe insertion and NLA strip
editing: Action ownership, animation data lifecycle, and strip edits are each
their own operation so callers can see exactly what changed. Every result
returns data-block user counts, and object-scoped tools include active Action
and NLA state so an agent can avoid orphaning an Action or mutating the wrong
owner.
"""

from __future__ import annotations

from bisect import bisect_left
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
# Blender's BKE_fcurve_deduplicate_keys merges keys within BEZT_BINARYSEARCH_THRESH
# (0.01 frames in float32); reject retimed collisions with a small float32 margin.
_KEYFRAME_COLLISION_EPS = 0.0101


def _users_of(datablock: Any) -> Optional[int]:
    users = getattr(datablock, "users", None)
    return int(users) if isinstance(users, (int, float)) else None


def _is_layered_action(action: Any) -> bool:
    """Return True when ``action`` stores curves in Blender 4.4+/5.x channelbags.

    Blender 4.4 and 4.5 LTS expose both ``is_action_layered=True`` and a legacy
    ``Action.fcurves`` facade that only reflects the first slot. Prefer layered
    traversal whenever layered storage is active so additional slots are visible.
    """
    if getattr(action, "is_action_layered", False) is True:
        return True
    layers = getattr(action, "layers", None)
    if layers is not None and len(_iter_items(layers)) > 0:
        return True
    return getattr(action, "fcurves", None) is None and layers is not None


def _action_fcurves_any(action: Any) -> List[Any]:
    """Return fcurves from legacy or Blender 4.4+/5.x layered Actions.

    Layered Actions store curves inside channelbags selected by slot handle.
    Checking layered storage before ``Action.fcurves`` keeps multi-slot Actions
    complete on both Blender 4.5 LTS and 5.x.
    """
    if _is_layered_action(action):
        curves: List[Any] = []
        for layer in _iter_items(getattr(action, "layers", [])):
            for strip in _iter_items(getattr(layer, "strips", [])):
                for bag in _iter_items(getattr(strip, "channelbags", [])):
                    curves.extend(_iter_items(getattr(bag, "fcurves", [])))
        return curves
    try:
        return _action_fcurves(action)
    except _UnsupportedHost:
        return []


def _object_action_fcurves(obj: Any, action: Any) -> List[Any]:
    """Return fcurves evaluated for ``obj`` on its active ``action``.

    For layered Actions, restrict to the channelbag bound to
    ``obj.animation_data.action_slot`` so object-scoped operations never mutate
    sibling data-blocks sharing other slots on the same Action.
    """
    if _is_layered_action(action):
        data = getattr(obj, "animation_data", None)
        slot = getattr(data, "action_slot", None) if data is not None else None
        if slot is None:
            return []
        slot_handle = getattr(slot, "handle", None)
        slot_id = getattr(slot, "identifier", None)
        curves: List[Any] = []
        for layer in _iter_items(getattr(action, "layers", [])):
            for strip in _iter_items(getattr(layer, "strips", [])):
                for bag in _iter_items(getattr(strip, "channelbags", [])):
                    bag_handle = getattr(bag, "slot_handle", None)
                    bag_slot = getattr(bag, "slot", None)
                    if (slot_handle is not None and bag_handle == slot_handle) or (
                        bag_slot is not None
                        and slot_id is not None
                        and getattr(bag_slot, "identifier", None) == slot_id
                    ):
                        curves.extend(_iter_items(getattr(bag, "fcurves", [])))
        return curves
    return _action_fcurves_any(action)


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


def _object_id_type(obj: Any) -> str:
    id_type = getattr(obj, "id_type", None)
    if isinstance(id_type, str) and id_type:
        return id_type.upper()
    rna_id = getattr(getattr(obj, "bl_rna", None), "identifier", None)
    if isinstance(rna_id, str) and rna_id:
        return rna_id.upper()
    return "OBJECT"


def _slot_compatible_with_id_type(slot: Any, id_type: str) -> bool:
    target_type = getattr(slot, "target_id_type", None)
    return target_type in (None, "UNSPECIFIED", id_type)


def _is_valid_slot_for_object(slot: Any, obj: Any, action: Any) -> bool:
    if slot is None:
        return False
    slots = _iter_items(getattr(action, "slots", []))
    if not slots or not any(candidate == slot for candidate in slots):
        return False
    return _slot_compatible_with_id_type(slot, _object_id_type(obj))


def _slot_for_action(bpy: Any, obj: Any, action: Any) -> Any:
    """Find the first action slot compatible with this object's ID type (Blender 4.4+)."""
    slots = _iter_items(getattr(action, "slots", []))
    if not slots:
        return None
    id_type = _object_id_type(obj)
    for slot in slots:
        if getattr(slot, "target_id_type", None) == id_type:
            return slot
    for slot in slots:
        if _slot_compatible_with_id_type(slot, id_type):
            return slot
    return None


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
            prior_slot = getattr(data, "action_slot", None) if old is action else None
            data.action = action
            # Blender 4.4+ layered Actions bind curves through an explicit slot
            # on the owning data-block; preserve an existing valid slot (or one
            # Blender auto-selected on assignment) instead of overwriting it.
            if getattr(action, "slots", None) is not None:
                current_slot = getattr(data, "action_slot", None)
                if not _is_valid_slot_for_object(current_slot, obj, action):
                    if _is_valid_slot_for_object(prior_slot, obj, action):
                        data.action_slot = prior_slot
                    else:
                        wanted = _slot_for_action(bpy, obj, action)
                        if wanted is not None:
                            data.action_slot = wanted
                        elif current_slot is not None:
                            data.action_slot = None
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


def _validate_modifier_settings(mod: Any, mode: Optional[str], value: Optional[float]) -> Optional[str]:
    """Validate optional modifier fields without mutating ``mod``."""
    if mode is not None:
        try:
            current = getattr(mod, "blend_mode")
        except (AttributeError, TypeError):
            return "Blender's F-curve modifier no longer exposes blend_mode; omit mode on this version."
        if current is None:
            return "Blender's F-curve modifier no longer exposes blend_mode; omit mode on this version."
    if value is not None and not hasattr(mod, "value"):
        return "This F-curve modifier has no value property; omit value."
    return None


def _apply_modifier_settings(
    mod: Any, mode: Optional[str], value: Optional[float], muted: Optional[bool]
) -> Optional[str]:
    """Apply modifier fields; return an error string if the host lacks one."""
    problem = _validate_modifier_settings(mod, mode, value)
    if problem is not None:
        return problem
    if mode is not None:
        try:
            setattr(mod, "blend_mode", str(mode).upper())
        except (AttributeError, TypeError):
            return "Blender's F-curve modifier no longer exposes blend_mode; omit mode on this version."
    if value is not None:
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
        if slot_identifier and not any(
            getattr(slot, "identifier", None) == slot_identifier for slot in _iter_items(getattr(action, "slots", []))
        ):
            return skill_error("Slot not found", f"Action '{action_name}' has no slot '{slot_identifier}'.")
        curves = _matching_fcurves(action, data_path, array_index, slot_identifier)
        if not curves:
            return skill_error("No matching fcurves", f"No fcurve in '{action_name}' matches the filter.")

        idx: Optional[int] = None
        if op in {"update", "remove"}:
            if isinstance(modifier_index, bool):
                return skill_error("Invalid modifier_index", "modifier_index must be an integer.")
            try:
                idx = int(modifier_index)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                return skill_error("Invalid modifier_index", "modifier_index must be an integer.")

        # Pre-validate every matching curve before mutating any of them so a
        # multi-curve call never leaves partial removals or updates behind.
        targets: List[Tuple[Any, Any, Any]] = []
        for fcurve in curves:
            mods = getattr(fcurve, "modifiers", None)
            if mods is None:
                return skill_error("Fcurve modifiers unavailable", "This Blender build exposes no fcurve.modifiers.")
            if op == "add":
                if not callable(getattr(mods, "new", None)):
                    return skill_error(
                        "Fcurve modifiers unavailable", "This Blender build cannot add fcurve modifiers."
                    )
                targets.append((fcurve, mods, None))
            else:
                items = _iter_items(mods)
                assert idx is not None
                if idx < 0 or idx >= len(items):
                    return skill_error(
                        "Modifier not found",
                        f"Fcurve {getattr(fcurve, 'data_path', '')}[{getattr(fcurve, 'array_index', 0)}] "
                        f"has no modifier at index {idx}.",
                    )
                mod = items[idx]
                if op == "update":
                    problem = _validate_modifier_settings(mod, mode, value)
                    if problem:
                        return skill_error("Modifier setting unavailable", problem)
                elif not callable(getattr(mods, "remove", None)):
                    return skill_error(
                        "Fcurve modifiers unavailable", "This Blender build cannot remove fcurve modifiers."
                    )
                targets.append((fcurve, mods, mod))

        affected = []
        created_mods: List[Tuple[Any, Any]] = []
        for fcurve, mods, mod in targets:
            if op == "add":
                created = mods.new(str(modifier_type).upper())
                created_mods.append((mods, created))
                problem = _apply_modifier_settings(created, mode, value, muted)
                if problem:
                    for owner_mods, added_mod in reversed(created_mods):
                        remove_added = getattr(owner_mods, "remove", None)
                        if callable(remove_added):
                            remove_added(added_mod)
                    return skill_error("Modifier setting unavailable", problem)
                summary = _modifier_summary(created)
            elif op == "update":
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


def _snapshot_nla_stack(
    items: List[Any],
    track_name: str,
) -> Tuple[Optional[List[Dict[str, Any]]], Optional[dict]]:
    """Snapshot every track and strip before rebuilding an NLA stack.

    Refuses any strip that cannot be losslessly recreated via ``NlaStrips.new``
    (non-CLIP strips without an Action, nested meta strips, or strips carrying
    strip-owned F-curves / modifiers).
    """
    track_fields = ("mute", "is_solo", "lock", "select")
    strip_timing_fields = (
        "use_sync_length",
        "action_frame_start",
        "action_frame_end",
        "repeat",
        "scale",
    )
    strip_other_fields = (
        "blend_in",
        "blend_out",
        "use_auto_blend",
        "blend_type",
        "extrapolation",
        "influence",
        "use_reverse",
        "use_animated_time_cyclic",
        "mute",
        "select",
    )
    snapshot: List[Dict[str, Any]] = []
    for item in items:
        strips_snapshot: List[Dict[str, Any]] = []
        for strip in _iter_items(getattr(item, "strips", [])):
            strip_name = getattr(strip, "name", "")
            strip_type = getattr(strip, "type", None)
            action = getattr(strip, "action", None)
            if action is None or strip_type not in (None, "CLIP"):
                return None, skill_error(
                    "Track reorder unavailable: strip has no Action",
                    f"Cannot reorder NLA track '{track_name}': strip '{strip_name}' has no Action.",
                )
            if (
                bool(_iter_items(getattr(strip, "fcurves", [])))
                or bool(_iter_items(getattr(strip, "modifiers", [])))
                or bool(_iter_items(getattr(strip, "strips", [])))
                or bool(getattr(strip, "use_animated_influence", False))
                or bool(getattr(strip, "use_animated_time", False))
            ):
                return None, skill_error(
                    "Track reorder unavailable: strip has strip-owned animation",
                    f"Cannot reorder NLA track '{track_name}': strip '{strip_name}' owns "
                    "F-curves or modifiers that cannot be rebuilt losslessly.",
                )
            strips_snapshot.append(
                {
                    "name": strip_name,
                    "action": action,
                    "action_slot": getattr(strip, "action_slot", None),
                    "frame_start": float(getattr(strip, "frame_start", 1.0)),
                    "frame_end": getattr(strip, "frame_end", None),
                    "timing_fields": {name: getattr(strip, name, None) for name in strip_timing_fields},
                    "other_fields": {name: getattr(strip, name, None) for name in strip_other_fields},
                }
            )
        snapshot.append(
            {
                "name": getattr(item, "name", ""),
                "fields": {name: getattr(item, name, None) for name in track_fields},
                "strips": strips_snapshot,
            }
        )
    return snapshot, None


def _rebuild_nla_stack(
    tracks: Any,
    remove_fn: Any,
    add_fn: Any,
    snapshot: List[Dict[str, Any]],
) -> None:
    """Clear ``tracks`` and recreate every track and strip from ``snapshot``."""
    for existing in list(_iter_items(tracks)):
        remove_fn(existing)
    for spec in snapshot:
        created = add_fn()
        created.name = spec["name"]
        for name, value in spec["fields"].items():
            if value is not None:
                setattr(created, name, value)
        max_end = 0
        for strip_spec in spec["strips"]:
            end_val = strip_spec["frame_end"]
            ref = end_val if end_val is not None else strip_spec["frame_start"]
            if int(ref) > max_end:
                max_end = int(ref)
        cursor = max(10000, max_end + 1000)
        for strip_spec in spec["strips"]:
            created_strip = created.strips.new(
                strip_spec["name"],
                cursor,
                strip_spec["action"],
            )
            created_strip.name = strip_spec["name"]
            created_end = getattr(created_strip, "frame_end", None)
            cursor = (int(created_end) if created_end is not None else cursor) + 1000
            slot = strip_spec["action_slot"]
            if slot is not None:
                created_strip.action_slot = slot
            for name, value in strip_spec["timing_fields"].items():
                if value is not None:
                    setattr(created_strip, name, value)
            created_strip.frame_start = strip_spec["frame_start"]
            if strip_spec["frame_end"] is not None:
                created_strip.frame_end = float(strip_spec["frame_end"])
            for name, value in strip_spec["other_fields"].items():
                if value is not None:
                    setattr(created_strip, name, value)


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
        target: Optional[int] = None
        if move_to_index is not None:
            if isinstance(move_to_index, bool):
                return skill_error("Invalid move_to_index", "move_to_index must be an integer.")
            try:
                target = int(move_to_index)
            except (TypeError, ValueError):
                return skill_error("Invalid move_to_index", "move_to_index must be an integer.")
            if target < 0 or target >= len(items):
                return skill_error("Invalid move_to_index", f"move_to_index must be between 0 and {len(items) - 1}.")

        need_move = target is not None and target != old_index
        move_fn = getattr(tracks, "move", None) if need_move else None
        original_snapshot: Optional[List[Dict[str, Any]]] = None
        remove_fn = None
        add_fn = None
        if need_move and not callable(move_fn):
            # Blender 5.x removed NlaTracks.move; validate and snapshot the
            # entire stack before mutating mute/is_solo or deleting any track.
            remove_fn = getattr(tracks, "remove", None)
            add_fn = getattr(tracks, "new", None)
            if not callable(remove_fn) or not callable(add_fn):
                return skill_error("Track reorder unavailable", "This Blender build cannot reorder NLA tracks.")
            original_snapshot, snap_err = _snapshot_nla_stack(items, track_name)
            if snap_err is not None:
                return snap_err

        prev_mute = getattr(track, "mute", None)
        prev_solo = getattr(track, "is_solo", None)
        applied: Dict[str, Any] = {}
        if muted is not None:
            track.mute = bool(muted)
            applied["muted"] = bool(track.mute)
        if is_solo is not None:
            track.is_solo = bool(is_solo)
            applied["is_solo"] = bool(track.is_solo)

        if target is not None:
            if need_move:
                if callable(move_fn):
                    # RNA NlaTracks.move takes a delta relative to the current index.
                    move_fn(old_index, target - old_index)
                elif original_snapshot is not None:
                    reordered_snapshot = [
                        {
                            "name": spec["name"],
                            "fields": dict(spec["fields"]),
                            "strips": spec["strips"],
                        }
                        for spec in original_snapshot
                    ]
                    if muted is not None:
                        reordered_snapshot[old_index]["fields"]["mute"] = bool(muted)
                    if is_solo is not None:
                        reordered_snapshot[old_index]["fields"]["is_solo"] = bool(is_solo)
                    moved = reordered_snapshot.pop(old_index)
                    reordered_snapshot.insert(target, moved)
                    try:
                        _rebuild_nla_stack(tracks, remove_fn, add_fn, reordered_snapshot)
                    except Exception as rebuild_exc:
                        try:
                            if prev_mute is not None:
                                track.mute = bool(prev_mute)
                            if prev_solo is not None:
                                track.is_solo = bool(prev_solo)
                        except Exception:
                            pass
                        try:
                            _rebuild_nla_stack(tracks, remove_fn, add_fn, original_snapshot)
                        except Exception:
                            pass
                        return skill_exception(rebuild_exc, message=f"Failed to reorder NLA track {track_name}")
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

        curves = _action_fcurves_any(action) if action_name is not None else _object_action_fcurves(obj, action)

        # Pre-check every curve for keyframe collisions in O(n log n) before
        # mutating any coordinate: Blender's FCurve.update() silently
        # deduplicates equal or near-equal keyframe times.
        curve_plans: List[Tuple[Any, List[Tuple[Any, float]]]] = []
        for fcurve in curves:
            points = _iter_items(getattr(fcurve, "keyframe_points", []))
            moved_entries: List[Tuple[Any, float]] = []
            unchanged_frames: List[float] = []
            for point in points:
                frame = _frame_of_point(point)
                if frame < start or frame > end:
                    unchanged_frames.append(frame)
                else:
                    moved_entries.append((point, start + (frame - start) * factor + shift))
            if moved_entries:
                sorted_targets = sorted(target for _, target in moved_entries)
                for prev_target, curr_target in zip(sorted_targets, sorted_targets[1:]):
                    if curr_target - prev_target <= _KEYFRAME_COLLISION_EPS:
                        return skill_error(
                            "Keyframe collision",
                            f"Retiming {getattr(fcurve, 'data_path', '')}"
                            f"[{getattr(fcurve, 'array_index', 0)}] would collapse two keyframes "
                            f"onto frame {prev_target:g}.",
                        )
                if unchanged_frames:
                    unchanged_sorted = sorted(unchanged_frames)
                    unchanged_count = len(unchanged_sorted)
                    for target_a in sorted_targets:
                        pos = bisect_left(unchanged_sorted, target_a)
                        for neighbor_idx in (pos - 1, pos):
                            if 0 <= neighbor_idx < unchanged_count:
                                stationary = unchanged_sorted[neighbor_idx]
                                if abs(target_a - stationary) <= _KEYFRAME_COLLISION_EPS:
                                    return skill_error(
                                        "Keyframe collision",
                                        f"Retiming {getattr(fcurve, 'data_path', '')}"
                                        f"[{getattr(fcurve, 'array_index', 0)}] would place a keyframe at frame "
                                        f"{target_a:g} onto an existing keyframe at frame {stationary:g}.",
                                    )
            curve_plans.append((fcurve, moved_entries))

        changed = 0
        readback: List[Dict[str, Any]] = []
        for fcurve, moved_entries in curve_plans:
            if not moved_entries:
                continue
            for point, new_frame in moved_entries:
                co = getattr(point, "co", None)
                if co is not None and hasattr(co, "x"):
                    co.x = new_frame
                else:
                    point.co = (new_frame, _value_of_point(point))
                changed += 1
            update = getattr(fcurve, "update", None)
            if callable(update):
                update()
            # Build readback in O(n log n) after FCurve.update() sorts the
            # underlying BezTriple array in place when keyframe order changes.
            updated_frames = sorted(
                _frame_of_point(candidate) for candidate in _iter_items(getattr(fcurve, "keyframe_points", []))
            )
            indexed_targets = sorted((target, idx_orig) for idx_orig, (_, target) in enumerate(moved_entries))
            matched_frames = [target for _, target in moved_entries]
            if updated_frames:
                cursor = 0
                total_updated = len(updated_frames)
                for target_frame, orig_idx in indexed_targets:
                    if cursor >= total_updated:
                        matched_frames[orig_idx] = updated_frames[-1]
                        continue
                    while cursor + 1 < total_updated and abs(updated_frames[cursor + 1] - target_frame) <= abs(
                        updated_frames[cursor] - target_frame
                    ):
                        cursor += 1
                    matched_frames[orig_idx] = updated_frames[cursor]
                    cursor += 1
            data_path_val = getattr(fcurve, "data_path", "")
            array_index_val = getattr(fcurve, "array_index", None)
            for actual_frame in matched_frames:
                readback.append(
                    {
                        "data_path": data_path_val,
                        "array_index": array_index_val,
                        "frame": actual_frame,
                    }
                )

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
