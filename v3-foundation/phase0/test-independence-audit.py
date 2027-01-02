#!/usr/bin/env python3
import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("audit", Path(__file__).with_name("independence-audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class AuditTests(unittest.TestCase):
    def test_origins(self):
        self.assertEqual(audit.classify_origin("https://github.com/aodevcompany-arch/YakouPanel.git"), "owned")
        self.assertEqual(audit.classify_origin("https://evil.example/aodevcompany-arch/YakouPanel"), "other/unverified")
        self.assertEqual(audit.classify_origin("https://github.com/shukiv/jabali-panel.git"), "upstream")
        self.assertTrue(audit.classify_origin("/opt/local-source").startswith("local"))

    def test_scan_separates_operational_candidates_and_docs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("install.sh", "free_hostname.go", "README.md", "release_test.go"):
                (root / name).write_text("https://api.jabalihosted.com/abc\n")
            (root / ".env").write_text("https://api.jabalihosted.com/private")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "a.js").write_text("https://api.jabalihosted.com/private")
            (root / "link.go").symlink_to(root / ".env")
            hits, scanned, skipped = audit.inventory(root)
            self.assertEqual((scanned, skipped), (4, 0))
            self.assertEqual(sorted(h[0] for h in hits), ["documentation", "review", "review", "test"])
            self.assertTrue(all("private" not in str(h) for h in hits))

    def test_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "source.tar.gz"
            p.write_bytes(b"abc")
            self.assertEqual(audit.sha256(p), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_oversized_file_is_not_silently_clean(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "huge.go").write_bytes(b"x" * (audit.MAX_FILE + 1))
            self.assertEqual(audit.inventory(root), ([], 0, 1))


if __name__ == "__main__":
    unittest.main(verbosity=2)
