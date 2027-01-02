#!/usr/bin/env python3
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("verify_release", Path(__file__).with_name("verify-release.py"))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def manifest():
    return dict(format=1, repository=v.REPO, commit="a" * 40,
                archive_name="source.tar.gz", archive_sha256=hashlib.sha256(b"fixture").hexdigest(),
                license="AGPL-3.0")


class ReleaseTests(unittest.TestCase):
    def test_schema(self):
        self.assertEqual(v.validate_manifest(json.dumps(manifest())), manifest())
        for key, value in (("repository", "foreign/project"), ("commit", "main"),
                           ("archive_name", "../source.tar.gz"), ("format", True),
                           ("archive_sha256", "bad")):
            data = manifest()
            data[key] = value
            with self.assertRaises(ValueError):
                v.validate_manifest(json.dumps(data))

    def test_duplicate_field(self):
        with self.assertRaises(ValueError):
            v.validate_manifest('{"format":1,"format":1}')

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL unavailable")
    def test_signed_release_and_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            private, public, m, sig, archive = [p / s for s in ("private.pem", "public.pem", "manifest.json", "manifest.sig", "source.tar.gz")]
            def openssl(*args):
                subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True)
            openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", private)
            openssl("pkey", "-in", private, "-pubout", "-out", public)
            m.write_text(json.dumps(manifest()))
            archive.write_bytes(b"fixture")
            openssl("dgst", "-sha256", "-sign", private, "-out", sig, m)
            self.assertEqual(v.verify(m, sig, public, archive), manifest())
            archive.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                v.verify(m, sig, public, archive)
            archive.write_bytes(b"fixture")
            m.write_text(json.dumps({**manifest(), "commit": "b" * 40}))
            with self.assertRaisesRegex(ValueError, "signature"):
                v.verify(m, sig, public, archive)


if __name__ == "__main__":
    unittest.main(verbosity=2)
