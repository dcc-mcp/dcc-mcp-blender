"""Regression test: --python venv symlinks must survive lexical normalization."""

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

    # Lexical normalization keeps the venv boundary and removes dot segments.
    messy = bin_dir / ".." / bin_dir.name / link.name
    assert _venv_safe_python_path(messy) == link
    assert _venv_safe_python_path(link) == link

    # resolve() follows the symlink to the base interpreter; the helper must not.
    resolved = link.resolve()
    if resolved != link:
        assert _venv_safe_python_path(link) != resolved
