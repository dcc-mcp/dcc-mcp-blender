"""Shadow verification of the fixed-path Core wheel/PE inside a final win64 add-on ZIP.

QA/review helper only: it does not sign, publish, or modify any artifact. It
reuses the exact RECORD and Authenticode gates from ``assemble_zip.py`` and
applies them to the bytes that actually ship in the archive.

Fixed layout asserted (no globbing inside unknown prefixes)::

    dcc_mcp_blender_addon_win64_v*.zip
      wheels/dcc_mcp_core-<version>-cp38-abi3-win_amd64.whl
        dcc_mcp_core/_core.pyd

Usage::

    python packaging/verify_addon_zip_core.py --zip-dir dist_addon/ --expect unsigned
    python packaging/verify_addon_zip_core.py --zip path/to/addon.zip --expect signed
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

# Reuse the production gates from the PR unchanged — do not reimplement them.
from assemble_zip import verify_core_wheel_authenticode  # noqa: E402

WHEEL_PREFIX = "wheels/"
CORE_PYD = "dcc_mcp_core/_core.pyd"
ZIP_GLOB = "dcc_mcp_blender_addon_win64_v*.zip"


def _find_zip(zip_path: str | None, zip_dir: str | None) -> pathlib.Path:
    if bool(zip_path) == bool(zip_dir):
        raise SystemExit("pass exactly one of --zip or --zip-dir")
    if zip_path:
        path = pathlib.Path(zip_path)
        if not path.is_file():
            raise SystemExit("ZIP not found: {}".format(path))
        return path
    matches = sorted(pathlib.Path(zip_dir).glob(ZIP_GLOB))
    if len(matches) != 1:
        raise SystemExit("expected 1 {} in {}, found {}".format(ZIP_GLOB, zip_dir, len(matches)))
    return matches[0]


def verify_final_zip(zip_path: pathlib.Path) -> dict[str, object]:
    """Apply the production RECORD + Authenticode gate to the shipped Core PE."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        wheel_entries = [
            name
            for name in zf.namelist()
            if name.startswith(WHEEL_PREFIX)
            and name.endswith(".whl")
            and pathlib.PurePosixPath(name).name.startswith("dcc_mcp_core-")
            and "win_amd64" in name
        ]
        if len(wheel_entries) != 1:
            raise RuntimeError(
                "{}: expected exactly one {}*win_amd64 wheel, found {}".format(
                    zip_path.name, WHEEL_PREFIX, len(wheel_entries)
                )
            )
        wheel_entry = wheel_entries[0]
        with tempfile.TemporaryDirectory() as tmp:
            wheel_path = pathlib.Path(tmp) / pathlib.PurePosixPath(wheel_entry).name
            with zf.open(wheel_entry) as src, wheel_path.open("wb") as dst:
                dst.write(src.read())

            with zipfile.ZipFile(wheel_path, "r") as wz:
                if CORE_PYD not in wz.namelist():
                    raise RuntimeError("{}: missing fixed-path member {}".format(wheel_path.name, CORE_PYD))

            try:
                results = verify_core_wheel_authenticode(wheel_path)
            except RuntimeError as exc:
                message = str(exc)
                if "RECORD" in message:
                    raise  # RECORD must stay valid — only a PE signature may fail closed here
                print("  Production Authenticode gate failed closed: {}".format(message))
            else:
                return {
                    "zip": zip_path.name,
                    "wheel_entry": wheel_entry,
                    "core_member": CORE_PYD,
                    "record_valid": True,
                    "authenticode_valid": True,
                    "signer_subject": results[0].get("SignerSubject"),
                }

    return {
        "zip": zip_path.name,
        "wheel_entry": wheel_entry,
        "core_member": CORE_PYD,
        "record_valid": True,
        "authenticode_valid": False,
        "signer_subject": None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", help="Path to a final win64 add-on ZIP")
    parser.add_argument("--zip-dir", help="Directory containing one dcc_mcp_blender_addon_win64_v*.zip")
    parser.add_argument("--expect", choices=("signed", "unsigned"), required=True)
    args = parser.parse_args()

    zip_path = _find_zip(args.zip, args.zip_dir)
    print("Verifying final ZIP: {}".format(zip_path))
    result = verify_final_zip(zip_path)
    for key, value in result.items():
        print("  {}: {}".format(key, value))

    expected_signed = args.expect == "signed"
    if bool(result["authenticode_valid"]) is not expected_signed:
        print(
            "Unexpected Authenticode state: expected {}, observed {}".format(
                args.expect, "signed" if result["authenticode_valid"] else "unsigned"
            )
        )
        return 1
    print("Observed state matches --expect {} (regression check only, not acceptance).".format(args.expect))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
