---
name: blender-animation
description: "Blender animation for object and pose bone keyframes, frame ranges, curve inspection, key deletion, and baking"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    layer: domain
    stage: animation
    domain: animation
    version: "1.0.0"
    tags: [blender, animation, keyframes, curves, baking, timeline, NLA, action, fcurve]
    search-hint: "keyframe, pose bone keyframe, key bone transform, animation, frame range, action slot, timeline, fcurve, delete keyframes, bake animation, NLA track, NLA strip, action editor, extrapolation"
    search-aliases: [animate, set keyframe, keyframe editor, f-curve, action editor, delete animation, bake to keyframes, timeline scrubbing, NLA editor, animation layer, strip blending, cycle animation, action strip]
    intent: "Key object and pose-bone transforms, inspect or delete keys, bake actions, manage Actions/animation data, and edit NLA tracks and strips."
    recall-context:
      app_type: blender
      domain: animation
      workflow_stage: animation
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=4.0"
      - type: scene_state
        predicate: has_open_scene
    side-effects:
      modifies: true
      targets: [action, fcurve, keyframe, scene_frame]
    produces: [action, fcurve_data, keyframe_list]
    requires: []
    tools: tools.yaml
---

# blender-animation

Blender animation keyframe and timeline skill. Use it for frame ranges,
current-frame changes, inserting keys, inspecting f-curves, deleting keyframes,
and baking transform samples. Prefer `blender-rigging` for rig construction and
`blender-pose-library` for reusable armature poses.

## Keyframing: pose first, then key

`set_keyframe` writes the object's **current** property values into the curve at
the requested frame. It never moves the playhead and never re-evaluates the
scene, so the order is always: move the playhead (optional), pose the object,
then key it:

1. `set_current_frame(frame=1)` → pose → `set_keyframe(object_name=…, frame=1)`
2. `set_current_frame(frame=49)` → pose → `set_keyframe(object_name=…, frame=49)`

Keying two different poses at two different frames produces a real curve. If you
skip the pose (or key before posing), both keys store the same value and the
render is a still frame even though `get_keyframes` reports keys at both ends.
To inspect another frame, call `set_current_frame` — that is the tool that
evaluates the animation; `set_keyframe` leaves `frame_current` where it was.

`bake_animation` is the opposite: it *does* step the playhead, because it samples
the evaluated transform at each frame and keys that value.

### Pose bone components

1. Set the local pose with `blender-rigging.set_pose_bone_transforms`.
2. Call `set_pose_bone_keyframe` for each component to key. Supply the armature
   and bone names, channel, zero-based index, and integer frame. For example,
   use `channel="location", index=0` to key local X. For rotations, choose the
   channel that matches the bone's active rotation mode. The tool samples the
   current value and verifies the stored key with the playhead preserved.
   For an explicit curve contract, pass `interpolation` as `LINEAR`, `BEZIER`
   or `CONSTANT`. This affects the outgoing segment of the specified key.
   Check an interior frame after reopening as well as both endpoints.
3. Use the returned `data_path` in `get_keyframes` to read key times. Use
   `set_current_frame` followed by `blender-rigging.inspect_armature` to verify
   the evaluated pose. Save the scene before submitting a render job.

Key outside NLA tweak mode. When using a layered action with existing slots,
assign the target armature its slot first. The result identifies the action
and slot used for the key. Choose an integer frame clear of nearby subframe
keys so Blender can write at the requested time.

Mute NLA strips or set them to full-influence REPLACE before keying. Partial
influence and other blend modes can remap the value Blender writes; the tool
refuses those configurations before mutation instead of reporting success with
a different stored value.

## NLA: arranging actions over time

The keyframe tools work on one action at a time. The NLA tools arrange several
actions on a timeline: an NLA **track** is a layer, and a **strip** places an
action on that layer at a frame.

| Tool | Description |
|---|---|
| `list_animation_actions` | List actions in the file, or one object's active and NLA actions |
| `list_nla_tracks` | List an object's tracks and the strips each one holds |
| `add_nla_track` / `remove_nla_track` | Create or remove a track (removing a track drops its strips) |
| `add_nla_strip` | Place an existing action on a track at a frame |
| `set_nla_strip` | Move, trim, scale, repeat, blend, mute, or set influence on a strip |
| `remove_nla_strip` | Remove one strip |
| `list_action_fcurves` | List the fcurves in an action with their key ranges |
| `set_action_fcurve_extrapolation` | Control behaviour before the first and after the last key |

Notes that matter in practice:

- `add_nla_strip` needs an action that already exists; it does not create one.
  Use `set_keyframe` or `bake_animation` to produce an action first.
- A strip named for a missing action fails, and nothing is created. Pass
  `track_name` to target a specific track; without it the first track is used,
  and one is created if the object has none.
- `blend_type` (`REPLACE` / `ADD` / `SUBTRACT` / `MULTIPLY`) decides how a strip
  combines with the tracks below it; `influence` scales the contribution.
- Extrapolation on both strips and fcurves controls the gaps: `HOLD` repeats the
  end value, `NOTHING` falls back to the underlying value.
- `set_nla_strip` rejects out-of-range `influence`, `scale`, and `repeat` rather
  than clamping: Blender would silently clamp them, and reporting success while
  giving a different value is worse than refusing.
- Removing a track or strip is destructive and cannot be undone.

**Blender 5.x has no `Action.fcurves`.** It was replaced by layered animation
(`action.layers[].strips[].channelbags[].fcurves`). `list_action_fcurves` and
`set_action_fcurve_extrapolation` return an explicit "fcurves unavailable" error
on 5.x instead of reporting an action with no curves. The NLA track and strip
tools are unaffected and work across every supported version.

## Action lifecycle, animation data, and timeline state

Action ownership, keyframe edits, and NLA strip edits are separate contracts:

| Tool | Contract |
|---|---|
| `manage_animation_action` | Create, rename, duplicate, assign, unassign, or remove Actions |
| `inspect_animation_fcurves` | Read F-curves, groups, slots, keyframe ranges, extrapolation, and modifiers |
| `set_action_fcurve_modifier` | Add, update, or remove F-curve modifiers such as `CYCLES` |
| `set_nla_track` | Mute, solo, or reorder NLA tracks without touching strips |
| `manage_animation_data` | Create animation data or clear active Action and NLA tracks on an object |
| `inspect_animation_dependencies` | Read timeline ranges, markers, drivers, and Action users |
| `retime_animation` | Scale or offset keyframes inside a bounded frame range with readback |

All seven tools report Action user counts (`users`). Object-scoped tools
(`manage_animation_action`, `set_nla_track`, `manage_animation_data`,
`inspect_animation_dependencies`, and `retime_animation`) also return the target
object's active Action, assigned slot, and NLA track state; Action-only curve
tools (`inspect_animation_fcurves` and `set_action_fcurve_modifier`) inspect or
edit an Action directly without `object_name` — call
`inspect_animation_dependencies(object_name=...)` first when you need to confirm
which data-blocks share that Action. Check `users` before calling
`manage_animation_action` with `operation="remove"`: a shared Action with
`users > 0` or `use_fake_user=True` is refused rather than deleted. To clean up
an orphan safely, unassign or clear the owning animation data first, then remove
the zero-user Action. `manage_animation_data` with `operation="clear"` detaches
the Action and drops NLA tracks but never deletes Action data-blocks.

Blender 4.4+ layered Actions can be shared across data-blocks through slots:
`manage_animation_action(operation="assign")` preserves an existing compatible
slot on the target Action and otherwise selects a matching Action slot for the
object's ID type. `inspect_animation_fcurves` traverses channelbags across
`action.layers[].strips[].channelbags[].fcurves` on both Blender 4.4+/4.5 LTS
and 5.x; `retime_animation` defaults to the target object's assigned
`action_slot` and retimes every slot only when `action_name` is passed
explicitly. `slot_identifier` restricts curve inspection and modifier edits to
one slot.

F-curve modifiers differ across Blender versions: `mode` (`blend_mode`) and
`value` are legacy fields, so on hosts that no longer expose them the modifier
tool returns an explicit error rather than silently ignoring them; `muted` and
`CYCLES` looping work on both legacy and layered Actions.

`set_nla_track` can mute, solo, and reorder tracks. Blender 5.x removed
`NlaTracks.move`, so reordering there rebuilds the track stack from a validated
snapshot while preserving track flags and CLIP strip bounds; strips carrying
strip-owned F-curves or modifiers are refused upfront rather than dropped.

`retime_animation` changes explicit keyframe coordinates only (rejecting moves
that would collide with another keyframe on the same curve); it does not rescale
NLA strip bounds. Use `set_nla_strip` for strip timing.
