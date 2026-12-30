"""Shared postcondition readback helpers aligned with dcc_mcp_core."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from dcc_mcp_core.runtime.postcondition import (
    POSTCONDITION_SCHEMA_VERSION,
    POSTCONDITION_UNVERIFIED,
    UNVERIFIED_FAIL,
    PostconditionCheck,
    apply_postcondition,
)


def apply_readback(
    envelope: Dict[str, Any],
    method: str,
    *,
    read: Callable[[], Any],
    expected: Any = True,
    description: str = "",
    on_unverified: str = UNVERIFIED_FAIL,
    equals: Optional[Callable[[Any, Any], bool]] = None,
) -> Dict[str, Any]:
    """Attach ``dcc-mcp.postcondition.v1`` evidence to a mutation result.

    Preserves the caller's ``method`` label for backward compatibility and
    enforces fail-closed semantics by default: if readback does not match
    *expected* or raises, the envelope is turned into a
    ``postcondition_unverified`` failure with ``postcondition.verified = False``.
    """
    check = PostconditionCheck(
        method,
        read=read,
        expected=expected,
        equals=equals,
        description=description,
    )
    return apply_postcondition(envelope, check, on_unverified=on_unverified)


__all__ = [
    "POSTCONDITION_SCHEMA_VERSION",
    "POSTCONDITION_UNVERIFIED",
    "UNVERIFIED_FAIL",
    "apply_readback",
]
