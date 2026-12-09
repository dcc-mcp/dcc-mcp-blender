"""Regression test: --python venv symlinks must survive safe normalization."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from dcc_mcp_blender.install import _venv_safe_python_path


def test_venv_python_symlink_is_not_resolved(tmp_path: Path) -> None:
    bin_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    bin_dir.mkdir(parents=True)
    link = bin_dir / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is not permitted: {exc}")

    # Parent traversal through a real directory keeps the venv boundary.
    messy = bin_dir / ".." / bin_dir.name / link.name
    assert _venv_safe_python_path(messy) == link
    assert _venv_safe_python_path(link) == link

    # resolve() follows the symlink to the base interpreter; the helper must not.
    resolved = link.resolve()
    if resolved != link:
        assert _venv_safe_python_path(link) != resolved


@pytest.mark.skipif(os.name == "nt", reason="POSIX ..-through-symlink semantics")
def test_parent_traversal_through_a_symlinked_directory_uses_filesystem_semantics(
    tmp_path: Path,
) -> None:
    """``..`` after a symlinked parent resolves on the filesystem, not lexically."""
    real_bin = tmp_path / "env" / ("Scripts" if os.name == "nt" else "bin")
    real_bin.mkdir(parents=True)
    interpreter = real_bin / ("python.exe" if os.name == "nt" else "python")
    interpreter.write_bytes(b"")

    work = tmp_path / "work"
    work.mkdir()
    active = work / "active"
    try:
        active.symlink_to(real_bin, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is not permitted: {exc}")

    # /work/active -> /.../env/bin, so active/../bin/python selects the real
    # interpreter. A purely lexical abspath collapse would produce work/bin/python.
    candidate = active / ".." / real_bin.name / interpreter.name
    assert _venv_safe_python_path(candidate) == interpreter
