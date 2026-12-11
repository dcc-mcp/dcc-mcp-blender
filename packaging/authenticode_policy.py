"""Strict Windows Authenticode release policy for bundled dcc-mcp-core wheels.

This is the consume-side mirror of the upstream dcc-mcp-core release gate
(``scripts/release/windows_authenticode.py``, merged via core#3066). It is used
only when the release signature gate is explicitly enabled; ordinary builds do
not call it.

The policy is deliberately strict:

* the signer subject is compared as a normalized X.509 distinguished name
  (case/order insensitive), never as a substring;
* the signer certificate thumbprint must match the pinned value exactly;
* the time stamp must be a non-empty RFC 3161 token cryptographically bound to
  the verified signer -- merely seeing ``TimeStamperCertificate`` is not enough.

Verification failures are split into two categories so a broken tool is never
reported as a successful "unsigned" regression check:

* ``is not Authenticode-signed/valid`` / ``NotSigned`` -- the gate ran and the
  PE is genuinely unsigned (an expected negative result);
* ``Authenticode check failed`` -- PowerShell, parsing, or identity checks
  could not complete (a real error).
"""

from __future__ import annotations

import contextlib
import json
import pathlib
import shutil
import struct
import subprocess
import tempfile

PE_EXTENSIONS = (".exe", ".dll", ".pyd")
RFC3161_PROTOCOL = "RFC3161"
NO_TIMESTAMP_PROTOCOL = "none"
# PKCS#7 unsigned attributes that can carry an RFC 3161 time stamp token on
# the primary signer.
RFC3161_TIMESTAMP_ATTR_OIDS = (
    "1.2.840.113549.1.9.16.2.14",
    "1.3.6.1.4.1.311.2.4.2",
    "1.3.6.1.4.1.311.3.3.1",
)


def is_pe_filename(name: str) -> bool:
    """Return whether *name* is a Windows PE file we must verify."""
    return name.lower().endswith(PE_EXTENSIONS)


def normalize_distinguished_name(subject: str) -> str:
    """Normalize an X.509 subject for an exact, order-insensitive comparison."""
    parts: list[str] = []
    for component in subject.split(","):
        component = component.strip()
        if not component or "=" not in component:
            parts.append(component)
            continue
        key, _, value = component.partition("=")
        parts.append(f"{key.strip().upper()}={value.strip().upper()}")
    return ",".join(sorted(part for part in parts if part))


def subject_matches(actual: str | None, expected: str) -> bool:
    """Match a signer subject exactly (case-insensitive, order-insensitive)."""
    if not actual or not expected:
        return False
    return normalize_distinguished_name(actual) == normalize_distinguished_name(expected)


def _require_identity(expected_publisher: str | None, expected_thumbprint: str | None) -> tuple[str, str]:
    """Fail closed unless both release identity anchors are pinned."""
    missing = [
        name
        for name, value in (
            ("expected publisher", expected_publisher),
            ("expected certificate thumbprint", expected_thumbprint),
        )
        if not value or not value.strip()
    ]
    if missing:
        raise RuntimeError("Release Authenticode verification requires an exact " + " and ".join(missing))
    return expected_publisher.strip(), expected_thumbprint.strip()  # type: ignore[union-attr]


def _run_powershell_json(script: str) -> dict:
    """Run a PowerShell script and parse its JSON object output."""
    pwsh = shutil.which("pwsh") or shutil.which("powershell")
    if not pwsh:
        raise RuntimeError("PowerShell is required to verify Windows Authenticode signatures")
    proc = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("Authenticode check failed: " + (proc.stderr.strip() or proc.stdout.strip()))
    try:
        data = json.loads(proc.stdout.strip())
    except (TypeError, ValueError) as exc:
        raise RuntimeError("Authenticode check failed: malformed JSON payload") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Authenticode check failed: unexpected JSON payload")
    return data


def authenticode_blob(path: pathlib.Path) -> bytes:
    """Return the PKCS#7 WIN_CERTIFICATE payload embedded in a signed PE.

    Returns an empty blob for an unsigned, non-PE, or malformed file; callers
    treat that as an unknown protocol rather than as proof of RFC 3161.
    """
    try:
        data = path.read_bytes()
        if data[:2] != b"MZ":
            return b""
        pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe_offset : pe_offset + 4] != b"PE\0\0":
            return b""
        coff = pe_offset + 4
        optional = coff + 20
        magic = struct.unpack_from("<H", data, optional)[0]
        count_offset = optional + (108 if magic == 0x20B else 92)
        directory_count = struct.unpack_from("<I", data, count_offset)[0]
        if directory_count < 5:
            return b""
        security = count_offset + 4 + 4 * 8  # IMAGE_DIRECTORY_ENTRY_SECURITY = 4
        table_offset, table_size = struct.unpack_from("<II", data, security)
        if not table_offset or not table_size or table_offset + 8 > len(data):
            return b""
        length, revision, cert_type = struct.unpack_from("<IHH", data, table_offset)
        if revision not in (0x0100, 0x0200) or cert_type != 0x0002:
            return b""
        end = min(table_offset + length, table_offset + table_size, len(data))
        if end <= table_offset + 8:
            return b""
        return data[table_offset + 8 : end]
    except (OSError, struct.error, ValueError):
        return b""


def classify_timestamp_evidence(evidence: dict) -> str:
    """Classify a timestamp from the verified signer's SignedCms evidence.

    A non-empty RFC 3161 result additionally requires ``Bound`` to be true,
    meaning the counter-signature was verified against the primary signature.
    """
    if not isinstance(evidence, dict):
        return "unknown"
    protocol = evidence.get("Protocol")
    token_length = evidence.get("TokenLength", 0)
    bound = evidence.get("Bound") is True
    if not isinstance(token_length, int) or token_length <= 0:
        return "unknown"
    if protocol == RFC3161_PROTOCOL and bound:
        return RFC3161_PROTOCOL
    return "unknown"


def _signed_cms_timestamp_script(blob_path: str, rfc_attrs: str, expected_tp: str) -> str:
    """Build a PowerShell script that inspects the verified signer's time stamp.

    The PKCS#7 blob is read from a short-lived file so the command line stays
    under the Windows argument limit for large signatures.
    """
    escaped_path = blob_path.replace("'", "''")
    return (
        "$ErrorActionPreference = 'Stop'; "
        "Add-Type -AssemblyName System.Security; "
        f"$raw = [System.IO.File]::ReadAllBytes('{escaped_path}'); "
        "$cms = New-Object System.Security.Cryptography.Pkcs.SignedCms; "
        "$cms.Decode($raw); "
        f"$expectedTp = '{expected_tp}'; "
        f"$rfcAttrs = @({rfc_attrs}); "
        "$protocol = 'none'; $tokenLength = 0; $bound = $false; "
        "foreach ($signer in $cms.SignerInfos) { "
        "  $tp = ([string]$signer.Certificate.Thumbprint).Replace(' ', '').ToUpperInvariant(); "
        "  if ($expectedTp -and $tp -ne $expectedTp) { continue }; "
        "  foreach ($attr in $signer.UnsignedAttributes) { "
        "    $oid = [string]$attr.Oid.Value; "
        "    if ($rfcAttrs -notcontains $oid) { continue }; "
        "    foreach ($val in $attr.Values) { "
        "      $tokenBytes = $null; "
        "      if ($val -is [byte[]]) { $tokenBytes = $val } "
        "      elseif ($null -ne $val.RawData) { $tokenBytes = [byte[]]$val.RawData }; "
        "      if ($null -eq $tokenBytes -or $tokenBytes.Length -le 0) { continue }; "
        "      $tokenLength = $tokenBytes.Length; "
        "      $protocol = 'RFC3161'; "
        "      try { "
        "        $tok = $null; $decoded = 0; "
        "        if ([System.Security.Cryptography.Pkcs.Rfc3161TimestampToken]::TryDecode("
        "$tokenBytes, [ref]$tok, [ref]$decoded)) { "
        "          $signer2 = $null; "
        "          if ($tok.VerifySignatureForSignerInfo($signer, [ref]$signer2, $null)) { $bound = $true } "
        "        } "
        "      } catch { $bound = $false } "
        "    } "
        "  } "
        "  break; "
        "}; "
        "[PSCustomObject]@{ Protocol = $protocol; TokenLength = $tokenLength; Bound = $bound } "
        "| ConvertTo-Json -Compress"
    )


def pe_timestamp_protocol(path: pathlib.Path, signer_thumbprint: str | None = None) -> str:
    """Determine the timestamp protocol bound to the verified signer."""
    blob = authenticode_blob(path)
    if not blob:
        return NO_TIMESTAMP_PROTOCOL
    rfc_attrs = ", ".join(f"'{oid}'" for oid in RFC3161_TIMESTAMP_ATTR_OIDS)
    expected_tp = (signer_thumbprint or "").replace(" ", "").upper()
    with tempfile.NamedTemporaryFile(prefix="dcc-mcp-authenticode-", suffix=".bin", delete=False) as handle:
        blob_path = handle.name
        handle.write(blob)
    try:
        data = _run_powershell_json(_signed_cms_timestamp_script(blob_path, rfc_attrs, expected_tp))
    finally:
        with contextlib.suppress(OSError):
            pathlib.Path(blob_path).unlink()
    return classify_timestamp_evidence(data)


def verify_pe_signature(
    path: pathlib.Path,
    *,
    expected_publisher: str | None = None,
    expected_thumbprint: str | None = None,
    require_identity: bool = False,
) -> dict:
    """Verify one PE's signature, identity, and bound RFC 3161 time stamp.

    When ``require_identity`` is set, the signer subject and certificate
    thumbprint are pinned exactly. When it is not set, only signature validity
    and a bound RFC 3161 time stamp are required (used by the unsigned
    regression fixture, where the PE is rejected as unsigned before identity
    is relevant).

    Raises ``RuntimeError`` on any failure. Messages beginning with
    ``"<name> is not Authenticode-signed/valid"`` denote a genuine unsigned
    verdict; all others denote a tool or configuration failure.
    """
    if require_identity:
        publisher, thumbprint = _require_identity(expected_publisher, expected_thumbprint)
        expected_tp = thumbprint.replace(" ", "").upper()
    escaped = str(path.resolve()).replace("'", "''")
    script = (
        f"$sig = Get-AuthenticodeSignature -LiteralPath '{escaped}'; "
        "[PSCustomObject]@{"
        "Status = [string]$sig.Status; "
        "StatusMessage = [string]$sig.StatusMessage; "
        "SignerSubject = if ($sig.SignerCertificate) { [string]$sig.SignerCertificate.Subject } else { $null }; "
        "SignerThumbprint = if ($sig.SignerCertificate) { [string]$sig.SignerCertificate.Thumbprint } else { $null }; "
        "HasTimestamp = ($null -ne $sig.TimeStamperCertificate)"
        "} | ConvertTo-Json -Compress"
    )
    data = _run_powershell_json(script)
    status = str(data.get("Status") or "")
    if status != "Valid":
        # Keep this exact prefix: verify_addon_zip_core.py classifies it as a
        # genuine unsigned verdict rather than a tool failure.
        raise RuntimeError(f"{path.name} is not Authenticode-signed/valid: {status!r} ({data.get('StatusMessage')})")

    actual_subject = data.get("SignerSubject")
    actual_tp = str(data.get("SignerThumbprint") or "").replace(" ", "").upper()
    if require_identity:
        if not subject_matches(actual_subject, publisher):
            raise RuntimeError(
                f"{path.name} signer subject {actual_subject!r} does not exactly match expected {publisher!r}"
            )
        if actual_tp != expected_tp:
            raise RuntimeError(f"{path.name} signer thumbprint {actual_tp!r} does not match expected {expected_tp!r}")
    if not data.get("HasTimestamp"):
        raise RuntimeError(f"{path.name} Authenticode signature is missing a timestamp")

    protocol = pe_timestamp_protocol(path, actual_tp)
    if protocol != RFC3161_PROTOCOL:
        raise RuntimeError(f"{path.name} timestamp protocol is {protocol!r}, RFC 3161 is required")
    return data
