#!/usr/bin/env python3
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("stage", Path(__file__).with_name("stage-core.py"))
s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(s)


class StageTests(unittest.TestCase):
    def test_bad_paths_and_links(self):
        for path in ("../escape", "/etc/passwd", "src/.git/config"):
            with self.assertRaises(s.Stop):
                s.check_members([tarfile.TarInfo(path)])
        for mode in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE):
            item = tarfile.TarInfo("file")
            item.type = mode
            with self.assertRaises(s.Stop):
                s.check_members([item])

    def test_archive_checksum_and_file_extraction(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            a = root / "source.tar.gz"
            with tarfile.open(a, "w:gz") as f:
                data = b"test code"
                item = tarfile.TarInfo("src/main.go")
                item.size = len(data)
                f.addfile(item, io.BytesIO(data))
            out = root / "out"
            out.mkdir()
            with self.assertRaisesRegex(s.Stop, "checksum"):
                s.extract_pinned(a, out, "0" * 64)
            self.assertEqual(list(out.iterdir()), [])
            s.extract_pinned(a, out, hashlib.sha256(a.read_bytes()).hexdigest())
            self.assertEqual((out / "src/main.go").read_bytes(), b"test code")

    def test_guard_blocks_direct_and_source(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "entry.sh"
            script.write_text(s.lock_shell("#!/bin/bash\necho UNEXPECTED\n"))
            for cmd in (["bash", str(script)], ["bash", "-c", 'source "$1"', "bash", str(script)]):
                cp = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(cp.returncode, 78)
                self.assertNotIn("UNEXPECTED", cp.stdout)

    def test_exact_marker(self):
        self.assertEqual(s.replace_exact("a", "a", "b"), "b")
        for text in ("x", "aa"):
            with self.assertRaises(s.Stop):
                s.replace_exact(text, "a", "b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
