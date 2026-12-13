"""Build a fixed unsigned Core wheel and add-on ZIP for signature regression checks.

This is a review/QA helper only. It creates a deterministic *negative* sample
whose PE signature never changes with upstream releases. The matching
*positive* sample is produced by the release pipeline from a genuinely signed
Core wheel. Keeping the two samples separate means a regression check cannot
invert when upstream starts signing its wheels.

Usage::

    python packaging/build_fixture.py --output-dir dist_fixture/
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import pathlib
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from unsigned_pe_fixture import UNSIGNED_PE  # noqa: E402
from verify_addon_zip_core import CORE_PYD, WHEEL_PREFIX  # noqa: E402

WHEEL_NAME = "dcc_mcp_core-0.22.5-cp38-abi3-win_amd64.whl"
ZIP_GLOB_PREFIX = "dcc_mcp_blender_addon_win64_v"


def _wheel_record(members: dict[str, bytes]) -> bytes:
    rows = []
    for name, payload in sorted(members.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).rstrip(b"=").decode("ascii")
        rows.append("{},sha256={},{}".format(name, digest, len(payload)))
    rows.append("dcc_mcp_core-0.22.5.dist-info/RECORD,,")
    return ("\n".join(rows) + "\n").encode("utf-8")


def build_unsigned_sample(output_dir: pathlib.Path) -> pathlib.Path:
    """Build a RECORD-valid win64 ZIP whose Core PE is deterministically unsigned."""
    output_dir.mkdir(parents=True, exist_ok=True)
    members = {CORE_PYD: UNSIGNED_PE}
    record_name = "dcc_mcp_core-0.22.5.dist-info/RECORD"
    wheel_path = output_dir / WHEEL_NAME
    with zipfile.ZipFile(wheel_path, "w") as wheel:
        for name, payload in members.items():
            wheel.writestr(name, payload)
        wheel.writestr(record_name, _wheel_record(members))

    zip_path = output_dir / (ZIP_GLOB_PREFIX + "0.0.0-fixture.zip")
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("blender_manifest.toml", "")
        with wheel_path.open("rb") as src:
            archive.writestr(WHEEL_PREFIX + WHEEL_NAME, src.read())
    return zip_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="dist_fixture", help="Fixture output directory")
    args = parser.parse_args()
    zip_path = build_unsigned_sample(pathlib.Path(args.output_dir))
    print("Built fixed unsigned regression sample: {}".format(zip_path))


if __name__ == "__main__":
    main()
