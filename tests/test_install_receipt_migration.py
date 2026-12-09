"""Regression: receipts written before the venv-safe interpreter change.

Pre-fix installs recorded ``Path.resolve()`` of ``--python`` into a v1 receipt,
which follows a venv's final ``python`` symlink to the base interpreter. After
the venv-safe normalization, reusing the same ``--python`` path must still
let upgrade/uninstall read that legacy receipt instead of failing with
``python_mismatch``. New receipts must stay v2 and keep venvs distinguishable.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from dcc_mcp_blender import install


def _venv_python(tmp_path: Path) -> Path:
    """Create a venv-style ``python`` symlink back to the running interpreter."""
    bin_dir = tmp_path / "venv" / ("Scripts" if os.name == "nt" else "bin")
    bin_dir.mkdir(parents=True)
    link = bin_dir / ("python.exe" if os.name == "nt" else "python")
    try:
        os.symlink(sys.executable, link)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation is not permitted: {exc}")
    return link


def _env(tmp_path: Path, monkeypatch, receipt_path: Path) -> dict:
    blender = tmp_path / "blender"
    blender.write_bytes(b"")
    monkeypatch.setenv("DCC_MCP_BLENDER_VERSION", "4.5.13")
    monkeypatch.setenv("DCC_MCP_BLENDER_USER_SCRIPTS", str(tmp_path / "scripts"))
    monkeypatch.setenv("DCC_MCP_BLENDER_RECEIPT", str(receipt_path))
    monkeypatch.setenv("DCC_MCP_REGISTRY_DIR", str(tmp_path / "registry"))
    return blender


def _common(blender: Path, python: Path) -> list:
    return ["--json", "--dcc-path", str(blender), "--python", str(python)]


def _legacy_v1_receipt(receipt_path: Path, python: Path, tmp_path: Path, monkeypatch) -> None:
    """Write a v1 receipt with the fully resolved interpreter, as the old code did."""
    blender = _env(tmp_path, monkeypatch, receipt_path)
    assert install.main(["install", "--yes", *_common(blender, python)]) in (
        install.INSTALL_EXIT_OK,
        install.INSTALL_EXIT_VERIFY,
    )
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["receipt_version"] == 2  # new installs use v2
    # Emulate a pre-change install: v1 with the resolved (symlink-followed) path.
    receipt["receipt_version"] = 1
    receipt["python"]["path"] = str(python.resolve())
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")


@pytest.mark.parametrize("command", ["upgrade", "uninstall"])
def test_legacy_v1_receipt_resolved_interpreter_still_allows_lifecycle(tmp_path, monkeypatch, capsys, command):
    """A v1 receipt with a resolved interpreter must not block a lifecycle verb."""
    python = _venv_python(tmp_path)
    receipt_path = tmp_path / "receipt.json"
    _legacy_v1_receipt(receipt_path, python, tmp_path, monkeypatch)
    capsys.readouterr()

    blender = tmp_path / "blender"
    assert install.main([command, "--dry-run", *_common(blender, python)]) == install.INSTALL_EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "planned"


def test_v2_receipt_keeps_distinct_venvs_separate(tmp_path, monkeypatch, capsys):
    """Two venvs sharing one base interpreter must not match each other's v2 receipt."""
    python_a = _venv_python(tmp_path / "a")
    python_b = _venv_python(tmp_path / "b")
    assert python_a.resolve() == python_b.resolve()  # same base interpreter

    receipt_path = tmp_path / "receipt.json"
    blender = _env(tmp_path, monkeypatch, receipt_path)
    assert install.main(["install", "--yes", *_common(blender, python_a)]) in (
        install.INSTALL_EXIT_OK,
        install.INSTALL_EXIT_VERIFY,
    )
    capsys.readouterr()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["receipt_version"] == 2
    assert receipt["python"]["path"] == str(install._venv_safe_python_path(python_a))

    # A different venv with the same base interpreter must be refused.
    assert install.main(["verify", "--dry-run", *_common(blender, python_b)]) == install.INSTALL_EXIT_PREFLIGHT
    report = json.loads(capsys.readouterr().out)
    assert report["verify"]["failure_stage"] == "python"
    assert report["verify"]["failure_reason"] == "python_mismatch"


def test_unsupported_receipt_version_is_still_rejected(tmp_path, monkeypatch, capsys):
    """Version gate still rejects unknown receipt versions."""
    receipt_path = tmp_path / "receipt.json"
    _env(tmp_path, monkeypatch, receipt_path)
    receipt_path.write_text(json.dumps({"receipt_version": 99, "dcc_type": "blender"}))

    python = sys.executable
    blender = tmp_path / "blender"
    assert install.main(["status", *_common(blender, python)]) == install.INSTALL_EXIT_PREFLIGHT
    report = json.loads(capsys.readouterr().out)
    assert report["verify"]["failure_stage"] == "receipt"
    assert report["verify"]["failure_reason"] == "receipt_invalid"
