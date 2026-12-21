"""Validate the core runtime before importing adapter integrations."""

from __future__ import annotations

import re
from typing import Optional

MIN_CORE_VERSION = "0.22.6"

_PEP440_RE = re.compile(
    r"^\s*(?:(?P<epoch>\d+)!)?(?P<release>\d+(?:\.\d+)*)"
    r"(?:[-_.]?(?P<pre_l>a|alpha|b|beta|c|pre|preview|rc)[-_.]?(?P<pre_n>\d+)?)?"
    r"(?:[-_.]?(?P<post_l>post|rev|r)[-_.]?(?P<post_n>\d+)?|-(?P<post_implicit>\d+))?"
    r"(?:[-_.]?(?P<dev_l>dev)[-_.]?(?P<dev_n>\d+)?)?"
    r"(?:\+(?P<local>[a-zA-Z0-9]+(?:[-_.][a-zA-Z0-9]+)*))?\s*$",
    re.IGNORECASE,
)

_PRE_RANK = {
    "a": 0,
    "alpha": 0,
    "b": 1,
    "beta": 1,
    "c": 2,
    "pre": 2,
    "preview": 2,
    "rc": 2,
}


def _parse_version(version: str) -> tuple[int, tuple[int, ...], int, tuple[int, ...]]:
    """Return a PEP 440 ordering key so pre-releases never match their final release."""
    match = _PEP440_RE.match(version)
    if match is None:
        raise RuntimeError(f"Invalid dcc-mcp-core version: {version!r}")
    epoch = int(match.group("epoch") or 0)
    release_parts = [int(part) for part in match.group("release").split(".")]
    while len(release_parts) > 1 and release_parts[-1] == 0:
        release_parts.pop()
    pre_l = match.group("pre_l")
    pre_n = int(match.group("pre_n") or 0)
    post_l = match.group("post_l")
    post_implicit = match.group("post_implicit")
    has_post = post_l is not None or post_implicit is not None
    post_n = int(match.group("post_n") or post_implicit or 0)
    has_dev = match.group("dev_l") is not None
    dev_n = int(match.group("dev_n") or 0)
    has_local = 1 if match.group("local") is not None else 0

    if pre_l is not None:
        pre_rank = _PRE_RANK[pre_l.lower()]
        stage = -1
        if has_post:
            suffix = (pre_rank, pre_n, 1, post_n, 0 if has_dev else 1, dev_n, has_local)
        elif has_dev:
            suffix = (pre_rank, pre_n, -1, dev_n, has_local, 0, 0)
        else:
            suffix = (pre_rank, pre_n, 0, 0, has_local, 0, 0)
    elif has_post:
        stage = 1
        suffix = (post_n, 0 if has_dev else 1, dev_n, has_local, 0, 0, 0)
    elif has_dev:
        stage = -2
        suffix = (dev_n, has_local, 0, 0, 0, 0, 0)
    else:
        stage = 0
        suffix = (has_local, 0, 0, 0, 0, 0, 0)
    return (epoch, tuple(release_parts), stage, suffix)


def is_compatible_core(version: str, min_version: str = MIN_CORE_VERSION) -> bool:
    """Return True iff ``version`` is a valid PEP 440 version at or above ``min_version``."""
    try:
        return _parse_version(version) >= _parse_version(min_version)
    except RuntimeError:
        return False


def require_compatible_core(version: Optional[str] = None, *, module_path: Optional[str] = None) -> None:
    """Reject a host-preloaded core that is older than the adapter contract."""
    if version is None:
        import dcc_mcp_core

        version = str(dcc_mcp_core.__version__)
        module_path = str(getattr(dcc_mcp_core, "__file__", "unknown"))

    if _parse_version(version) >= _parse_version(MIN_CORE_VERSION):
        return

    raise RuntimeError(
        f"dcc-mcp-blender requires dcc-mcp-core>={MIN_CORE_VERSION}, but Blender "
        f"preloaded dcc-mcp-core {version} from {module_path or 'unknown'}. "
        "Restart Blender with the bundled extension wheel ahead of host site-packages."
    )


__all__ = ["MIN_CORE_VERSION", "is_compatible_core", "require_compatible_core"]
