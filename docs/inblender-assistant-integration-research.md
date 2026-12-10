# In-Blender AI assistant patterns: integration directions for dcc-mcp-blender

## Purpose and boundaries

This document studies one class of Blender extension: an AI assistant that runs
inside Blender, exposes an MCP server from the same process, and drives a shared
set of small, typed scene operations through a permission, undo and activity-log
layer. It extracts **reusable engineering ideas** and maps them onto the current
dcc-mcp-blender adapter, then proposes concrete, independently mergeable
integration directions. It is a research and design document: **no tool, skill,
dependency or version is changed here.**

Three boundaries hold throughout:

- **Ideas, not a port.** Every pattern is described generically. No third-party
  project is named, linked or attributed; no source code was copied.
- **Python 3.7 red line.** Pure-Python modules under `src/`, `tests/`, `tools/`
  and `packaging/` must stay 3.7-syntax-compatible through 2026-12-31. The gate
  lives in `.github/workflows/ci.yml` (`py37-syntax-check`) and is enforced by
  `tools/check_py37_syntax.py`; `pyproject.toml` declares `requires-python =
  ">=3.7"` and ruff `target-version = "py37"`. Any idea needing a newer runtime
  must sit behind a lazy import and a graceful opt-in path.
- **No new hard dependencies.** The adapter's only runtime dependency is
  `dcc-mcp-core`. Model clients, GUI frameworks and image libraries are not
  declared and must stay optional.

The value of the exercise is to sharpen what the adapter already does well —
typed, schema-validated tools, verified readback, main-thread dispatch and
progressive skill loading — with the workflow and safety structure that is
currently missing.

---

## What the pattern does well

The examined design puts an assistant loop and an MCP server in the **same
Blender process**, so an in-app chat panel and an external MCP client reach the
**same tool layer** and obey the same rules. Five ideas recur.

1. **One tool layer, two entry points.** A chat panel in Blender and an external
   MCP client call the same small, typed operations. Permissions, undo grouping
   and logging are defined once, not per client.
2. **Permission tiers per tool group.** Each operation is `allow`, `ask every
   time` or `off`; model-proposed Python execution and deletion default to
   confirmation, and rendering to a file defaults to off.
3. **Undo and review around each batch.** Mutating calls run inside an undo
   step; a review surface lists planned adds/changes/deletes before they apply,
   and the user can pause, stop-and-keep or stop-and-undo. New objects go into a
   dedicated collection.
4. **An activity log for every call.** Time, source (panel vs external client),
   tool, target, duration and result are recorded per call, with export and
   "select object / undo to this point" actions.
5. **A thin model loop over checked tools.** A compact scene summary and tool
   list go to a tool-calling model; each returned call is permission-checked,
   executed and fed back, until the reply is complete or a step cap is reached.

None of this requires changing Blender's rendering or data model. It is process
and control structure around the typed tools the adapter already has.

---

## Mapping to dcc-mcp-blender today

The adapter is already strong on tool contracts and dispatch. The gaps are at
the **policy, grouping and observability** layer. Paths are repo-relative.

| Pattern element | Adapter today | Gap |
| --- | --- | --- |
| Small typed operations | ~373 tools in 48 skill packages; inventory in `src/dcc_mcp_blender/skills/SKILLS_INDEX.md`. `blender-scene` has `get_scene_info`/`list_objects`/`save_scene`; `blender-objects` has `create_object`/`get_object_info`/`delete_object`/`move_object`/`rotate_object`/`scale_object`; materials, lighting, import and scripting have their own skills. | Operations are verbs split across skills — there is no single `set_transform`, `set_material` or `read_scene` convenience layer. That is acceptable (typed and testable), but a "one call per intent" facade for the common assistant loop is absent. |
| Main-thread execution | Default dispatcher + `bpy.app.timers` pump (`src/dcc_mcp_blender/dispatcher/`, `src/dcc_mcp_blender/host.py`); contract fields `execution`/`affinity`/`enforce_thread_affinity`/`timeout_hint_secs` in each `tools.yaml`; budget `DCC_MCP_BLENDER_MAIN_THREAD_TIMEOUT_MS`. | Solid. No per-call undo step wraps a mutation, even though `capabilities.py` advertises `undo_redo=True`. |
| Permission tiers | Contract annotations `read_only`/`destructive`/`idempotent` plus `role: escape_hatch`, `risk: host_script_execution` and `side_effects` on scripting tools (`blender-scripting/tools.yaml`); opt-outs `DCC_MCP_BLENDER_DISABLE_EXECUTE_PYTHON` and `DISABLE_ARBITRARY_SCRIPT` (`src/dcc_mcp_blender/_env.py`, enforced in `src/dcc_mcp_blender/_script_guard.py`). | No `allow`/`ask`/`off` policy, no `requires_confirmation`, no per-group config, and no render-to-file opt-out. Annotations are metadata only; nothing consumes them to gate a call. |
| Checkpoint / rollback | `blender-pipeline.capture_asset_snapshot` and `create_asset_build_manifest`; `blender-validation.compare_asset_snapshot`/`validate_asset_build_manifest`; postcondition-verified `save_scene`; localized rollback receipts in face-material and pose-bone tools. | No generic checkpoint/restore/undo-to-point tool; snapshots are asset-centric, not whole-scene assistant batches. |
| Activity log | Context snapshot provider (`src/dcc_mcp_blender/context_snapshot.py`), optional `/metrics`, pump timing counters, and domain-specific receipts under `docs/evidence/`. | No structured per-call audit record (time, source, tool, target, duration, result) spanning all tool calls. |
| Scene summary for a model | `get_scene_info`, `list_objects`, `get_session_info`, `blender-validation.export_model_state` (normalized `dcc-mcp/model-state@1`), `get_lighting_summary`, `get_render_info`. | Read tools exist but there is no single bounded, token-budgeted "assistant context" summary composed for a model loop. |
| Embedded server / clients | Streamable HTTP server inside Blender (`src/dcc_mcp_blender/server.py`); gateway/registry integration, OS-assigned instance port, server leases (`docs/server-leases.md`); staged discovery `search_skills`/`load_skill`. | No client-token auth in this adapter, no connected-client listing, and no "copy client config" helper. Lease tokens are lifetime ownership, not authentication. |
| In-app UI | Add-on top-bar menu and operators only (`packaging/addon_entry/__init__.py`); viewport capture via `blender-render.capture_viewport` and `blender-dev.capture_ui_snapshot`. | No `bpy.types.Panel` sidebar, keymap or chat surface — the assistant UI and its in-panel loop do not exist. |

**What we should not import:** modern-Blender/Python runtime assumptions, any
mandatory model/UI dependency, and any claim that a policy label alone is a
security boundary. These conflict with the py37 red line, the declared
dependency set and the adapter's "typed tools over free-form code" stance.

---

## Actionable directions, ordered by value and cost

Each direction can ship as its own small PR with its own evidence. **P0** = high
value / low risk, mostly documentation or contract work. **P1** = moderate value
with a thin new tool or helper. **P2** = larger or optional.

### P0-1 — Permission policy contract layered over existing annotations (docs + thin helper)

Define a policy model that *consumes* the annotations already in `tools.yaml`
instead of inventing a parallel schema: a default action per tool group drawn
from `allow` / `ask` / `off`, with `ask` meaning "the caller must surface a
confirmation before dispatch". Map `read_only` tools to `allow`, tools marked
`destructive` or `role: escape_hatch` to `ask` by default, and provide an `off`
switch that maps to the existing environment opt-outs. Specify that policy is
**advisory to callers**, not a sandbox — it cannot protect against in-process
Python, matching the adapter's current threat model.

- Acceptance: policy contract documented; a small pure resolver maps a tool
  contract + group policy to an action, with unit tests for `allow`/`ask`/`off`
  precedence and for unknown tools failing closed; no runtime tool change; py37
  gate unaffected.
- Evidence: unit tests for the resolver; docs-only surface otherwise.

### P0-2 — Undo-step and derived-collection contract for mutation batches (docs + helper)

Document and, where practical, expose a batch contract: before a group of
mutating calls, establish a single undo boundary, route newly created objects
into a named, owned collection, and make stop-and-keep / stop-and-undo
meaningful at the end of the batch. Anchor this on existing verified-save and
localized-rollback conventions rather than a new undo engine. Be explicit that
`undo_redo=True` in `capabilities.py` is a capability declaration, **not** a
per-call undo step today.

- Acceptance: contract documented; any new helper is a thin orchestrator over
  existing typed tools with no new runtime dependency and bounded inputs.
- Evidence: unit test for argument validation and result envelope; py37 green.

### P1-1 — Bounded assistant context summary helper

Add a small, opt-in typed tool that composes a token-bounded scene summary from
existing read tools (`get_scene_info`, `list_objects`, `get_session_info` and,
where available, `export_model_state`) and returns a normalized, truncated
payload suitable for a model loop. Keep it read-only, `affinity: main` only if
it touches `bpy`, otherwise `any`; cap object counts and string lengths so the
result is deterministic and testable.

- Acceptance: declares `source_file`, bounded `input_schema`, `read_only: true`,
  `destructive: false`, `idempotent: true`; unit tests cover truncation,
  deterministic ordering and the empty/degraded-scene case; no new dependency.
- Evidence: lowest-layer unit tests plus one load/call path.

### P1-2 — Structured per-call activity log

Add an opt-in audit sink that records, for each dispatched tool call, the time,
source (in-app vs external client, when distinguishable), tool name, target
summary, duration and result status. Reuse the dispatcher/bridge boundary so
both entry points are covered by one implementation, and make the sink a pure
append-only writer behind a flag so the default path is unchanged. Explicitly
scope it as observability, not authorization.

- Acceptance: behind an opt-out/opt-in flag; unit tests for record shape,
  bounded target strings and no default behaviour change; py37 green.
- Evidence: unit tests for the record envelope and a dispatcher-level call
  path; no new hard dependency.

### P1-3 — Review / confirmation bridge for `ask` actions

Implement the caller side of P0-1: for tools resolving to `ask`, require an
explicit confirmation token in the call context before dispatch, and expose a
review listing of planned adds/changes/deletes derived from tool annotations.
This is the enforcement hook that makes the policy contract actionable; keep it
fail-closed when a confirmation is missing.

- Acceptance: fail-closed when confirmation is absent; unit tests for
  confirmation present/absent and for review-list construction; no change to
  `allow` tools' behaviour.
- Evidence: unit tests plus one load/call path.

### P2-1 — In-app assistant surface and server-client helpers (optional, larger)

A Blender sidebar panel and operator set that hosts the chat loop and mirrors
server controls already available as operators (endpoint, status, restart) is a
natural end state, but it is a UI project with host acceptance cost. Likewise,
client-token auth and a connected-client listing are gateway/server features
that belong to the shared Core layer, not this adapter alone. Track both as
separate follow-ups with their own real-host and security review; do not bundle
them with the contract work above.

- Acceptance: documented as future work with explicit host/security gates; no
  code in this direction from this research.
- Evidence: n/a (research only).

### Explicit non-goals

- No bundling a model client, GUI framework or image/ML dependency.
- No claiming annotations are a security boundary, or that `undo_redo=True`
  equals a per-call undo step.
- No relaxation of the py37 syntax gate or its 2026-12-31 end date.
- No claim that these directions improve model success rates; they improve
  **policy clarity, undo/review structure and observability**, which are
  testable here.

---

## Suggested sequencing

1. **PR 1 (P0):** permission policy contract + undo/batch contract docs. Cheapest,
   no runtime risk, establishes the vocabulary later PRs use.
2. **PR 2 (P1):** bounded assistant context summary helper with unit tests.
3. **PR 3 (P1):** structured activity log and the `ask` confirmation bridge.
4. **PR 4 (P2):** in-app assistant surface and server-client helpers, gated by
   their own host and security acceptance.

Each PR is independently mergeable and verifiable; none requires the next to be
landed first.
