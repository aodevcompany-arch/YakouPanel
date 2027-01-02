#!/usr/bin/env python3
"""Verify an operator-trusted, signed release manifest and local archive; never install."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = "aodevcompany-arch/YakouPanel"
FIELDS = {"format", "repository", "commit", "archive_name", "archive_sha256", "license"}


def validate_manifest(raw):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate manifest field")
            result[key] = value
        return result

    data = json.loads(raw, object_pairs_hook=unique_pairs)
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise ValueError("Unexpected manifest fields")
    if type(data["format"]) is not int or data["format"] != 1 or data["repository"] != REPO:
        raise ValueError("Unsupported manifest/repository")
    if not isinstance(data["commit"], str) or not re.fullmatch("[0-9a-f]{40}", data["commit"]):
        raise ValueError("A full lowercase commit SHA is required")
    if not isinstance(data["archive_sha256"], str) or not re.fullmatch("[0-9a-f]{64}", data["archive_sha256"]):
        raise ValueError("Invalid SHA-256")
    if data["archive_name"] != "source.tar.gz" or data["license"] != "AGPL-3.0":
        raise ValueError("Unexpected archive name or license declaration")
    return data


def verify(manifest, signature, trusted_key, archive):
    if manifest.stat().st_size > 16384:
        raise ValueError("Manifest too large")
    raw = manifest.read_bytes()
    data = validate_manifest(raw)
    # Verify the SAME bytes parsed above. The public key must be provisioned
    # independently by the operator, never from the release being verified.
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-verify", str(trusted_key), "-signature", str(signature)],
        input=raw, capture_output=True, timeout=15
    )
    if proc.returncode != 0:
        raise ValueError("Invalid signature or untrusted key")
    if archive.name != data["archive_name"] or not archive.is_file() or archive.is_symlink():
        raise ValueError("Unexpected archive path")
    h = hashlib.sha256()
    with archive.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    if h.hexdigest() != data["archive_sha256"]:
        raise ValueError("Archive SHA-256 mismatch")
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--signature", type=Path, required=True)
    p.add_argument("--trusted-key", type=Path, required=True)
    p.add_argument("--archive", type=Path, required=True)
    a = p.parse_args()
    try:
        data = verify(a.manifest, a.signature, a.trusted_key, a.archive)
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        print("REJECTED:", type(e).__name__, file=sys.stderr)
        return 1
    print("Signature and archive checksum verified for signed commit claim:", data["commit"])
    print("No extraction or install. Separate staging, provenance, rollback, and archive safety checks required.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
