"""Project Blender's scoped readbacks into the Core failure envelope."""

from __future__ import annotations

from typing import Iterable, Optional

try:
    from dcc_mcp_core.runtime import SceneRollbackOutcome
except ImportError as exc:
    if exc.name != "dcc_mcp_core.runtime":
        raise
    SceneRollbackOutcome = None


def rollback_outcome(readbacks: Iterable[Optional[bool]]) -> str:
    """A known difference survives missing evidence elsewhere in the scope."""
    if SceneRollbackOutcome is not None:
        return SceneRollbackOutcome.from_readback(readbacks).value
    # Core 0.22.2 transports the receipt in skill_error context.
    observed = set(readbacks)
    if False in observed:
        return "residual"
    return "restored" if observed == {True} else "indeterminate"
