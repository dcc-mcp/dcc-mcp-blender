---
name: blender-render
description: "Blender rendering — render scenes, run observable background animation jobs, capture viewport images, and configure output"
license: "MIT"
allowed-tools: ["Bash", "Read"]
metadata:
  dcc-mcp:
    dcc: blender
    layer: domain
    stage: render
    domain: render
    version: "1.0.1"
    tags: [blender, render, viewport, camera, AOV, denoise, exr, border]
    search-hint: "render, viewport screenshot, output, resolution, camera, cycles, eevee, render preview, AOV, render pass, denoise, multilayer EXR, border render, frame range, fractional frame rate, fps, timebase, CPU render threads, thread budget"
    search-aliases: [saved scene render, render blend filepath, render scene, render preview, viewport capture, screenshot, set render resolution, render settings, cycles render, eevee render, image output, render engine, render pass, AOV switch, cryptomatte, denoise, denoising, multilayer exr, exr codec, render region, border render, frame range, render status, fractional frame rate, fps, timebase]
    intent: "Configure render settings, render live or saved scenes, submit/query/cancel isolated animation jobs, and capture viewport images."
    recall-context:
      app_type: blender
      domain: render
      workflow_stage: render
      task_category: mutate
    preconditions:
      - type: software
        name: blender
        version: ">=4.0"
      - type: scene_state
        predicate: has_open_scene
      - type: scene_state
        predicate: has_active_camera
    side-effects:
      file_output: true
      render: true
      targets: [file:image, render_result]
    produces: [file:image, render_result, render_settings]
    requires: []
    tools: tools.yaml
---

# blender-render

## OBJ tree diagnostics

Use `start_tree_diagnostic` with a local exported OBJ, an existing output
parent directory and an explicit material-to-`wood`/`card` mapping. It creates a
unique job directory and launches the current Blender binary in factory-startup
background mode with automatic script execution disabled. The active Blender
scene and source OBJ are not changed. `get_tree_diagnostic` reports status and
verifies image hashes; `cancel_tree_diagnostic` terminates an owned worker.
Workers use the shared Blender render process registry, a 600-second deadline,
and Core's quit hook to stop and reap owned workers on adapter stop/unload.
A forced host termination can bypass cleanup and its deadline supervisor.
Retain `job_id` and `job_directory`: pass both to `get_tree_diagnostic` after
restart to recover terminal receipts and verify the artifacts. A running
receipt without an owned process handle reports `unknown`; cancellation then
fails closed rather than trusting a stored PID. Partial outputs remain after
failure or cancellation. Submission errors after process creation return the
job identity and attempt to stop and reap that worker.

A successful manifest identifies the source OBJ, material libraries, resolved
textures, material categories, bounds, camera transforms and clip distances,
resolution, render and light settings, and SHA-256 hashes of 17 Blender-decoded
PNGs: full and wood-only four views,
their alpha masks, and one card closeup. Mapping is a caller assertion; wood
material separation does not prove generator ownership. The OBJ is interpreted
with Z up; exported units, native SpeedTree materials, absent material maps,
LOD, and artistic acceptance remain unverified. Review the warning list and
the images visually. Blender 4.5+ is required. This tool does not automatically
compose contact sheets or match images against visual references.
OBJ library references are parsed before import, including multiple library
names; malformed statements, missing libraries and line continuations fail
closed. The material categories must refer to the materials as imported by the
running Blender version.

Use `render_scene` for short stills. Use `start_render_job` for animation or
multi-layer EXR or display-ready PNG / JPEG / TIFF / BMP output so the
interactive Blender process remains responsive; poll with `get_render_job` and
cancel only through the returned job id.

Use `render_silhouette` for reference-fit diagnostics and hard-surface
presentation checks. It temporarily switches the active scene to a flat
Workbench pass, optionally filters objects by exact name or name prefix, writes
a PNG, and restores render settings, viewport shading, world color, and every
object's render visibility in a `finally` path. It does not save or overwrite
the Blender scene.

`start_render_job` launches a detached worker and returns a `job_id`
immediately. `dcc-mcp-cli --wait` polls the core `jobs_get_status` registry,
which does not track these owned background processes, so it returns before the
render finishes. Poll `get_render_job(job_id)` to completion instead (the tool's
`next-tools` hint names the same path) and stop a running job only through
`cancel_render_job(job_id)`. Because `output_format` already supports
display-ready containers, no separate EXR-to-PNG conversion pass is needed
before video encoding.

`start_render_job` accepts the output containers
`OPEN_EXR_MULTILAYER`, `OPEN_EXR`, `PNG`, `JPEG`, `TIFF`, `BMP`. Omit
`output_format` to reuse the scene's `render.image_settings.file_format`. A
scene set to any other container is rejected **before** any frame renders
rather than silently falling back to EXR — call `set_render_settings` or
`set_render_output` to change it and resubmit.

Animation PNG resume/progress checks validate chunk CRCs, a complete zlib
stream, and the filtered scanline layout (including Adam7), without calling
`bpy` from status-query threads. They do not reconstruct pixels, validate all
ancillary metadata, or establish visual quality. PNG files or inflated image
data above 1 GiB, more than 1,000,000 total scanlines across all Adam7 passes,
APNG, and unknown critical chunks fail closed. Each poll
rechecks each job frame once, with bounded memory but work proportional to
compressed and inflated image bytes; avoid tight polling of long/high-resolution
sequences. A tracked PNG frame that becomes invalid after completion makes the
job failed on its next query. Frames skipped at submission are not subsequently
tracked by that job.

**Other animation formats still use signature-only checks**, which do not prove
completeness. Independently decode EXR/JPEG/TIFF/BMP deliverables before trusting
them; integrity support for those formats remains open in issue #315.

Use `start_multiview_render_job` for a bounded camera list (up to 8) and
`beauty`/`wire` PNG deliverables. It saves an isolated copy of the current
scene without changing the live filename, selection, materials, or settings.
The worker uses factory startup with automatic scripts disabled. External
assets must remain accessible; add-on-generated render dependencies are not
loaded. Beauty uses the saved render engine (Cycles uses CPU) but bypasses compositor and
sequencer to contain file output. Resolution is explicit and border rendering
is disabled. Cameras render the current saved frame; camera animation markers
are not used to select views.

Wire shows original mesh edges as physical tubes over the same unmodified
mesh surfaces. Modifiers and shape keys are disabled, non-mesh geometry is omitted, and
hidden render objects remain hidden. This is source topology, not evaluated
modifier topology or a screen-space overlay. Radius is in local object units
and scales with the object. The wire pass uses Cycles CPU. Requests exceeding the explicit max_source_edges budget (default 100,000; maximum 500,000) are
rejected. Each PNG is decoded by Blender, dimension checked, and hashed;
status reads verify the entire file hash. Failed images retain individual
errors and do not make the batch successful.

## Render a saved file without loading the control host

Use `start_saved_scene_job` with `source_filepath`, `expected_sha256`, an
absolute `output_pattern`, explicit `output_format`, `start_frame` and
`end_frame`. An empty host or unrelated unsaved scene is sufficient. This tool
reads only the host executable path, never the live scene, filepath or format;
it does not open, save, copy, or overwrite the source in the control host.
Poll and cancel with the same `get_render_job(job_id)` and
`cancel_render_job(job_id)` as other owned animation jobs.

The worker loads the original absolute path, preserving `//` resource bases.
Packed inputs are the simplest baseline. External images, linked libraries,
caches, fonts and other dependencies must remain accessible and unchanged;
these are not fingerprinted or copied. Existing compositor/sequencer outputs
and saved render settings still apply; this is not a sandbox for untrusted files.

`output_format` is mandatory. A null `device` inherits only the saved file's
Cycles device, never the control host's. `factory_startup` defaults to true,
disabling user preferences/add-ons. Opt out only for trusted required add-ons.
`--disable-autoexec` is always set before loading, including when factory
startup is false. Files requiring embedded Python/drivers may therefore not
reproduce correctly; do not enable automatic scripts to work around this.

The job rejects output paths that currently alias the source by resolved path
or file identity (including symlinks/hardlinks), and rechecks before and after
worker loading. These checks are not atomic protection against later path
changes. The job records source SHA-256, size, launch settings and fingerprint
observations in `source_receipt_path`. It checks the source at submission,
immediately before worker loading, after loading and after rendering. A
mismatch aborts and fails the job, even if outputs already exist. This is
change detection, **not immutable snapshot isolation**: a file can still change
between observations or change and be restored. Keep the source and all assets
unchanged. Raw/gzip headers are checked before launch; zstd compression receives
a container-magic check, with full file validity determined by Blender loading.

`resume_missing` defaults to false. Opting in reuses existing images under the
normal animation integrity limits above, without proving they came from this
source SHA. A no-work result says no worker ran; skipped images are not tracked.
The source receipt is diagnostic evidence, not a job recovery or PID-ownership
mechanism. Keep the original job ID for in-process status/cancel; after a control
host restart this new animation entry point does not recover a live worker.

## Render device for background jobs

`start_render_job` has no device of its own: `device` defaults to `null`, so no
`--cycles-device` flag reaches the worker and the job renders with the Cycles
device saved in the `.blend` file (`scene.cycles.device`), which is CPU for a
new scene. Leave it unset unless the caller explicitly asks for a specific
device — it is the only portable choice, because a forced value overrides the
artist's scene.

Pass one of `OPTIX`, `CUDA`, `HIP`, `ONEAPI`, `METAL`, `CPU` only to override.
`OPTIX` needs an NVIDIA GPU and is supported on Windows and Linux only, so it
always fails on macOS and on any host without an NVIDIA GPU.

When a job fails, `get_render_job` attaches the worker's log tails as
`stderr_tail` and `stdout_tail` (Blender puts the device error on stdout on
some platforms and on stderr on others). The message then reports, in order:
`failure_hint` when the requested device is the cause; the job's own `error`
when it recorded one, as a recovered multiview receipt does; otherwise a
pointer at the two tails.

The device advice is kind-specific. For an animation job it says to retry
`start_render_job` with `device="CPU"`. A multiview job gets different advice,
because `start_multiview_render_job` takes no `device` argument and resubmitting
through `start_render_job` would drop the camera and pass list — change
`scene.cycles.device` and resubmit the multiview job instead.

A recovered job reads only log files that sit directly inside `job_directory`
and are not symlinks: the directory is caller-supplied, and a receipt there
proves nothing about the files beside it.

## Render CPU thread settings

Use `set_render_settings(threads=2)` to select native `FIXED` render CPU threads,
or pass both `threads_mode="FIXED"` and an integer `threads` count. Explicit
`FIXED` without a count is rejected. Use `threads_mode="AUTO"` without a count
to return thread selection to Blender; combining `AUTO` with `threads` is an
error. Omitting both inputs preserves the existing settings. No default resets
the scene, and no per-job thread override is added.

The tool validates types, available enum values, writable RNA properties and
live host integer bounds before changing settings. Boolean, fractional, string,
non-positive and out-of-range counts are rejected, not coerced or clamped.
`set_render_settings` and `get_render_info` return actual `threads_mode` and
`threads` readback. These are native effective settings, not raw saved values
or a measurement of active OS threads. In `AUTO`, Blender's `threads` getter
reports its host-selected count. A process thread override can also affect the
count and make the mode getter report `FIXED`. Missing readback fields are
reported as `null`, not invented. AUTO does not write the stored fixed count.

If native assignment fails or readback does not match the requested mode and
FIXED count, the tool returns an error with current readback and
`thread_settings_may_have_changed=true`; other settings have not been changed.
It does not pretend to restore hidden state from effective RNA getters. This
is not a globally transactional setter. Native details are defined by
[Blender's RNA thread getters](https://github.com/blender/blender/blob/blender-v4.5-release/source/blender/makesrna/intern/rna_scene.cc#L1251-L1267).

These are Blender render CPU thread settings, not a whole-process, denoiser,
GPU or OS resource cap, and they do not promise faster renders. Existing
`start_render_job` saves the scene by default (`save_before_render=true`), so
configure threads before submitting the job. With `save_before_render=false`,
the worker uses the last saved scene, not unsaved thread edits. These settings
change future scene renders, not an already running worker. Host acceptance
and saved-scene round-trip still require native Blender testing.

## Output configuration

`set_render_settings` accepts native integer `fps` and optional `fps_base`;
the effective frame rate is `fps / fps_base`. For approximately 23.976 fps,
use `fps: 24` with `fps_base: 1.001`. Both this tool and `get_render_info`
return the actual native `fps`, `fps_base`, and derived `effective_fps`, including
Blender's floating-point storage precision. Use the reported effective rate
when aligning frames with timestamps. Each omitted value is preserved, so
setting `fps` alone does not reset an existing fractional base; pass
`fps_base: 1` explicitly for an integer rate. Both inputs are checked against
native RNA limits before any settings change (normally `fps` 1–32767 and
`fps_base` approximately 0.00001–1000000). Boolean, non-finite, non-positive,
out-of-range, and non-integer `fps` inputs are rejected.

Typed tools for the settings that decide what ends up on disk. Reach for them
instead of raw scripting when the task is about AOVs, denoise, file format, or
rendering a sub-rectangle:

| Tool | Description |
|---|---|
| `get_view_layer_passes` | Report which AOVs are enabled on a view layer |
| `set_view_layer_passes` | Turn AOVs on **or off** |
| `set_render_denoise` | Cycles denoise: enable, denoiser, input passes, prefilter, GPU |
| `get_render_output` | Report path, format, color mode/depth, EXR codec, multi-layer mode |
| `set_render_output` | Set path, format, color mode/depth, EXR codec, multi-layer EXR |
| `set_render_region` | Enable border rendering with normalised 0..1 coordinates |
| `clear_render_region` | Disable border rendering and reset to the full frame |
| `get_render_status` | Frame range, frame count, and the state that affects output |

`set_view_layer_passes` complements `blender-scene-assembly`'s
`configure_view_layer`, which can only switch passes **on**. Use this one when a
pass has to be turned off again. Passes listed in neither `enable` nor `disable`
keep their current state. The `denoising` pass uses the native Cycles
`denoising_store_passes` flag, shared with scene-assembly configuration.

Denoise settings are Cycles-only; EEVEE ignores them. `set_render_denoise.use_gpu`
sets the OpenImageDenoise GPU preference (`scene.cycles.denoising_use_gpu`);
actual GPU acceleration requires a compatible device. Omit the option to leave
it unchanged. If a requested property is absent from the host, the tool rejects
the whole batch before changing any denoise settings. Host-rejected enum values
also restore the previous denoise settings.

`color_depth` accepts native values such as `16` and `32`; `16F` and `32F` are
aliases for those values. The final format (including a `multilayer` override)
is selected before applying format-dependent color settings. If the host
rejects a value or format, previous output settings are restored.

Multi-layer EXR is a property of the **container format**, so
`multilayer: true` switches `image_settings.file_format` to
`OPEN_EXR_MULTILAYER` *and* clears `render.use_single_layer` (render every
layer). `multilayer: false` drops back to `OPEN_EXR` when the container was
multi-layer. `use_single_layer` alone only controls which layers are rendered —
it cannot produce a multi-layer file. Both read tools report `multilayer`
derived from the output container. Blender builds exposing
`image_settings.media_type` require `MULTI_LAYER_IMAGE` before assigning
`OPEN_EXR_MULTILAYER`; both typed settings tools and detached render workers
set that media type first. Returning to PNG or single-layer EXR selects
`IMAGE` first. Older builds retain their file-format API. Workers configure
native RNA with a bounded expression before rendering, without requiring an
adapter installation in the detached process or changing the live scene's
format for an explicit job override. When neither `scene_name` nor `view_layer_name` is
given, these tools operate on `bpy.context.view_layer`.

Poll using the existing `get_render_job(job_id)` and retain `job_directory`.
After an adapter restart, `get_render_job(job_id, job_directory)` recovers
terminal receipts; a nonterminal receipt returns `unknown` with its last
recorded state because no live process handle has been observed. No PID from
a disk file is trusted. Multiview cancellation writes an owned marker and
is cooperative between images; it cannot interrupt an in-progress render.
`cancel_render_job` accepts `job_directory` for the same recovery case.
