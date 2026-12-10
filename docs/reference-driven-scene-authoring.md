# Reference-driven scene authoring: design directions for dcc-mcp-blender

## Purpose and boundaries

This document records a design exploration. It extracts *reusable ideas* from an
external class of image-to-Blender-code agent workflows and maps them onto the
current dcc-mcp-blender adapter. It is deliberately about **ideas, comparison
and prioritisation, not implementation**: no tool, skill, dependency or version
is changed here.

Three boundaries hold throughout:

- **No source copying.** Patterns are described as engineering ideas, not as a
  port of any particular codebase. No third-party project is named or linked.
- **Python 3.7 red line.** Pure-Python modules under `src/`, `tests/`, `tools/`
  and `packaging/` must stay 3.7-syntax-compatible through 2026-12-31. The
  syntax gate lives in `.github/workflows/ci.yml` (`py37-syntax-check`) and is
  enforced by `tools/check_py37_syntax.py`. `pyproject.toml` declares
  `requires-python = ">=3.7"` and ruff `target-version = "py37"`. Any idea that
  needs a newer runtime must be isolated behind lazy imports and a graceful
  opt-in path; the adapter's declared runtime dependency set stays unchanged.
- **No new hard dependencies.** The adapter currently declares only
  `dcc-mcp-core` at runtime; image libraries (Pillow/NumPy/OpenCV) are *not*
  declared. Image-analysis helpers must keep heavy imports lazy and degrade
  cleanly when those libraries are absent.

The value of the exercise is to sharpen the adapter's existing strengths —
typed tools, readback verification, severity-coded validation and progressive
skill loading — with workflow structure that is currently missing.

---

## What the reference workflows do well

The examined pattern is: an agent turns one or more reference images into
Blender Python code, renders the scene at the reference camera, compares, edits
the code, and repeats until the render is accepted. Five ideas recur.

1. **Code is the single source of truth; `.blend` is output.** Every render is
   rebuilt from scene code plus config. A saved scene file is never opened and
   patched. This makes each result reproducible and makes diffs reviewable.
2. **Layered construction with per-layer acceptance gates.** Work is split into
   ordered layers (camera and layout, white model, materials and lighting,
   camera effects). Each layer is rendered at the reference camera, compared
   side by side, and inspected from *unseen* viewpoints before the next layer
   starts. A layer is accepted against stated criteria, not a vague "looks
   right".
3. **Unseen-view inspection.** Errors in depth and missing back faces are found
   by rendering viewpoints the reference never showed (turntables, orbits,
   wireframe and depth passes), not by staring harder at the reference match.
4. **Paired comparison where metrics serve judgment.** Side-by-side plates,
   aligned crops, contact sheets and landmark offsets accompany whole-frame
   numbers. Whole-frame IoU/MSE explicitly do *not* count as acceptance because
   they hide local errors. Conditions are locked per round (camera, exposure,
   seed, samples, denoiser) so a comparison is meaningful.
5. **A main-agent/reviewer loop with round discipline and a lessons feedback
   channel.** A planning/reviewing agent delegates each stage to a fresh worker
   session, reviews the result itself, batches changes into committed rounds
   with a per-round log and diff, and folds generally useful new helpers back
   into the shared library and tool index before refreshing project copies.

None of these ideas requires image-to-3D networks, reconstruction, depth or
segmentation models, or importing finished meshes. They are about process
structure around authored geometry and typed tooling.

---

## Comparison with dcc-mcp-blender today

The adapter is already strong on tool contracts and verification. The gap is
mostly at the *workflow / decision* layer.

| Dimension | dcc-mcp-blender today | Reference pattern | Gap |
| --- | --- | --- | --- |
| Scene truth | Native `.blend` scene is the artefact; save tools verify by readback (`blender-scene` "Verified saves"). | Scene code/config is the source of truth; `.blend` is a disposable output. | No code-first rebuild contract; no notion of "render from code, never patch the saved scene". |
| Validation | `blender-validation` exposes 11 tools, severity-coded reports and `strict_snapshot` drift gating (`SKILL.md`). `blender-pipeline` stores build contracts and baseline snapshots. | Per-stage acceptance criteria (e.g. "blocks stand on supports", "turntables show closed shapes") checked before the next stage. | Validation is *check-oriented* (is this mesh/export valid?) rather than *acceptance-oriented* (is this layer good enough to build on?). |
| Visual comparison | The OBJ tree diagnostic (`start_tree_diagnostic`) explicitly does not compose contact sheets or match images against visual references (`src/dcc_mcp_blender/skills/blender-render/SKILL.md`); multiview jobs render bounded cameras of one frame. | Side-by-side plates, aligned crops, landmark offsets and contact sheets are first-class. | No image-vs-reference comparison, no crop/pair tool, no local-error evidence beyond colour-safety analysis of a still. |
| Unseen views | `start_multiview_render_job` (8 cameras x beauty/wire) and tree diagnostics (17 hashed PNGs) exist, but are inspection end-points. | Unseen views are a *mandatory gate* between layers, with turntable/orbit/wire/depth passes. | Multiview exists as capability, not as an acceptance gate wired into a workflow. |
| Orchestration | `SKILLS_INDEX.md` chains skills into task flows via `next-tools` hints in `tools.yaml`. | Main-agent/reviewer delegates per-stage fresh sessions; round commits with log and diff; lessons folded back into the shared library. | No round/commit discipline, no stage report contract, no feedback loop from a task back into skill docs/tools. |
| Library structure | 47 skills, each flat `SKILL.md` + `tools.yaml` + `scripts/`; metadata carries `layer`/`stage`/`intent`/`recall-context`. | Layered Python package (`core` <- geometry <- ... <- review/pipeline) with a tool index by stage. | Adapter has skill-level layering but no documented intra-skill module layering rule or a "library by stage" index that an agent reads to choose a tool. |

**What we should not import:** the upstream runtime requirements (modern Blender /
Python versions), any image-generation or reconstruction dependency, and any
claim that a metric equals visual acceptance. Those conflict with the py37 red
line, the declared dependency set, and the adapter's existing "metrics inform,
human judges" stance.

---

## Actionable directions, ordered by value and cost

Directions are written so each can be delivered as its own small PR with its own
acceptance evidence. **P0** = high value / low risk and mostly documentation or
contract work; **P1** = moderate value with a small typed tool; **P2** = larger
or optional / deferred.

### P0-1 — Layered workflow guidance as a skill-level contract (docs only)

Add a compact "reference-driven authoring" section to the skill developer
guidance or `SKILLS_INDEX.md` that names the layers (layout -> geometry ->
materials/light -> camera effects -> delivery) and states, for each layer, what
must be true before the next begins. Reuse existing tools as the evidence
sources: `start_multiview_render_job` for unseen views, `validate_mesh` /
`validate_materials` for general structural checks, and readback after
save/render. `validate_photographic_shot` is reserved for scenes that match the
real-toy shot contract (hero, focus, background, floor and wall objects plus a
source name); it is not a general structural check for arbitrary reference
scenes. This adds *decision structure* without any new tool.

- Acceptance: docs render/lint clean; no tool surface change; py37 gate unaffected.
- Evidence: a reviewable docs-only PR; existing validation tests stay green.

### P0-2 — "Build from code, verify the output" rebuild contract (docs + optional thin tool)

Document, and where possible expose, a rebuild contract: keep a deterministic
scene-code entry point, render from it, and treat the `.blend` as an output that
is verified by readback, never patched to "fix" a render. This complements the
existing "Verified saves" section rather than replacing it.

- Acceptance: guidance states the contract explicitly; any new helper is a thin
  orchestrator over existing typed tools, with no new runtime dependency.
- Evidence: unit test for any new helper's argument validation and result
  envelope; py37 syntax gate green.

### P1-1 — Paired comparison and crop evidence tool

Add a small, opt-in typed tool that accepts two already-rendered image file
paths (reference plate and render plate), a caller-supplied `output_directory`
and optional named crop boxes, and returns structured evidence: the path of a
newly written side-by-side plate, per-crop basic statistics and a clear
"metrics are advisory" note. **Write behaviour:** the tool is a file producer,
not a pure inspector — it writes a comparison image (and a small stats file)
into a unique owned subdirectory it creates under `output_directory`, matching
the existing multiview job's output convention and never overwriting a prior
comparison. Because each call creates a new subdirectory and new files, the
correct annotations are `read_only: false`, `destructive: false` (no-clobber,
owned path) and `idempotent: false` (a repeat call produces new artifacts, not
the same result). Keep Pillow/NumPy imports **lazy and optional**: when
unavailable, return a structured `unavailable` status rather than failing
import or breaking the py37 syntax gate. This directly addresses the documented
"no contact sheets / no visual-reference matching" gap.

- Acceptance: tool declares `source_file`, `execution`, `affinity: any` (pure
  file work, no host API), a bounded `input_schema`, and file-writer annotations
  `read_only: false` / `destructive: false` / `idempotent: false` consistent
  with the per-call new-subdirectory behaviour above; importing the script
  without image libraries works; unit tests cover argument validation, path
  normalisation, missing-dependency degradation, no-clobber output and the
  result envelope.
- Evidence: lowest-layer unit tests plus one load/call path; no new hard dependency.

### P1-2 — Unseen-view acceptance preset

Promote the existing multiview job into a named "unseen-view gate" preset used
by the P0-1 workflow: a fixed camera set (front/back/left/right) rendered with
the job's `beauty` and `wire` passes, plus a compact report that an agent must
consult before accepting a geometry layer. This is a contract/preset over
`start_multiview_render_job`, not a new render engine. The preset is limited to
the channels that job actually supports — its `passes` schema accepts only
`beauty` and `wire`. **Depth is explicitly out of scope** for this preset; the
existing job has no depth pass. Adding depth would require a separate capability
(a new pass in the multiview job, or a dedicated depth-render tool with its own
contract and tests) and is tracked as an independent future direction, not as
part of this preset.

- Acceptance: preset documented, reuses `start_multiview_render_job` unchanged
  with `passes` limited to `[beauty, wire]`; readback of PNG dimensions and
  hashes preserved; `tests/test_multiview_jobs.py` stays green.
- Evidence: contract test for the preset shape (camera set and channel set);
  no py37 syntax change.

### P2-1 — Round discipline and lessons feedback loop (process, mostly docs)

Define a lightweight round log convention (round id, changes, evidence paths,
verdict) and a "lessons learned" field in stage reports that asks the agent to
propose general helper additions back to the skill library. This is the
mechanism that compounds improvements over time; it is deliberately last
because it only pays off once P0/P1 evidence exists.

- Acceptance: docs-only; no runtime change; reviewable as a single guidance PR.
- Evidence: docs PR; no code surface change.

### Explicit non-goals

- No reconstruction, depth/normal/segmentation or image-to-3D network.
- No importing finished meshes as a shortcut for authored geometry.
- No new mandatory third-party runtime dependency and no relaxation of the py37
  syntax gate or its 2026-12-31 end date.
- No claim that any of these directions improves model success rates; they
  improve *evidence and decision quality*, which is what can be tested here.

---

## Suggested sequencing

1. **PR 1 (P0):** workflow/layering guidance + rebuild contract docs. Cheapest,
   no runtime risk, establishes the vocabulary later PRs reference.
2. **PR 2 (P1):** paired-comparison tool (lazy imports, optional deps) with
   unit tests and one call path.
3. **PR 3 (P1):** unseen-view acceptance preset reusing multiview jobs.
4. **PR 4 (P2):** round-log and lessons-feedback convention, written after the
   earlier evidence exists so the template reflects real reports.

Each PR is independently mergeable and verifiable; none requires the next to be
landed first.
