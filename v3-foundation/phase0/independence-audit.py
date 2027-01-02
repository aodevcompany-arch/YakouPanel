#!/usr/bin/env python3
"""Read-only Phase 0 inventory. No network calls, secrets, or production changes."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

PROJECT = "aodevcompany-arch/yakoupanel"
UPSTREAM = re.compile(
    rb"(?:api\.jabalihosted\.com|jabalihosted\.com|(?:get\.)?jabali-panel\.com|shukiv/jabali-panel)",
    re.I,
)
SKIP = {".git", "node_modules", "vendor", "dist", "build", "target", "__pycache__", "coverage", "testdata"}
SOURCE_EXT = {".go", ".sh", ".py", ".ts", ".tsx", ".js", ".jsx", ".service", ".timer", ".html", ".yml", ".yaml", ".md"}
MAX_FILE = 4 * 1024 * 1024
MAX_REPORT = 50


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(*args, cwd=None):
    try:
        cp = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=10,
                            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"})
        return cp.stdout.strip() if cp.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def classify_origin(value):
    if not value:
        return "unknown"
    # Exact ownership, not a substring test; never print remote URLs.
    origin = value.strip().removesuffix("/").removesuffix(".git").lower()
    if origin in {f"https://github.com/{PROJECT}", f"git@github.com:{PROJECT}",
                  f"ssh://git@github.com/{PROJECT}"}:
        return "owned"
    if origin.startswith(("/", "./", "../", "file://")):
        return "local (verify release provenance)"
    if "shukiv/jabali-panel" in origin:
        return "upstream"
    return "other/unverified"


def source_files(root):
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".")
                          and not (Path(directory) / d).is_symlink())
        for name in sorted(files):
            p = Path(directory) / name
            if not name.startswith(".") and p.suffix.lower() in SOURCE_EXT and not p.is_symlink():
                yield p


def reference_kind(path):
    name = path.name.lower()
    if (name.endswith(("_test.go", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.tsx", ".spec.js"))
            or name.startswith(("test_", "test-")) or "tests" in path.parts):
        return "test"
    if path.suffix.lower() == ".md" or "docs" in path.parts:
        return "documentation"
    return "review"


def scan_file(p, label):
    if p.is_symlink() or not p.is_file() or p.stat().st_size > MAX_FILE:
        return [], False
    matches = []
    with p.open("rb") as f:
        for line_number, line in enumerate(f, 1):
            if UPSTREAM.search(line):
                matches.append((reference_kind(Path(label)), label, line_number))
    return matches, True


def inventory(root, extra=()):
    hits = []
    scanned = skipped = 0
    files = [(p, str(p.relative_to(root))) for p in source_files(root)] if root.is_dir() else []
    files.extend((p, "extra/" + p.name) for p in extra)
    for p, label in files:
        try:
            matches, complete = scan_file(p, label)
        except OSError:
            matches, complete = [], False
        hits.extend(matches)
        scanned += int(complete)
        skipped += int(not complete)
    return hits, scanned, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("/opt/yakoupanel-panel"))
    parser.add_argument("--release", type=Path, default=Path("/opt/yakou-release"))
    parser.add_argument("--extra-source", type=Path, action="append", default=[])
    parser.add_argument("--strict", action="store_true", help="Nonzero on incomplete inventory or review findings.")
    a = parser.parse_args()
    print("YakouPanel Phase 0 | independence inventory | READ ONLY")
    issues = 0
    print("\n=== Installed release and repository ===")
    if not a.source.is_dir():
        print("[REVIEW] Source directory unavailable")
        issues += 1
    origin = classify_origin(run("git", "config", "--local", "--get", "remote.origin.url", cwd=a.source))
    print("Origin:", origin)
    if origin != "owned":
        issues += 1
    head = run("git", "rev-parse", "HEAD", cwd=a.source)
    print("Checkout:", head if head and re.fullmatch(r"[a-f0-9]{40,64}", head) else "unknown")
    archive = a.release / "source.tar.gz"
    if archive.is_file() and not archive.is_symlink():
        try:
            print("Local source archive SHA-256:", sha256(archive))
        except OSError:
            print("[REVIEW] Local source archive unreadable")
            issues += 1
    else:
        print("[REVIEW] Local source archive not found")
        issues += 1
    license_present = any((a.source / n).is_file() for n in ("LICENSE", "LICENSE.txt", "COPYING"))
    print("Source-tree license file:", "present (verify terms)" if license_present else "not found")
    issues += int(not license_present)
    print("\n=== Upstream dependency candidates ===")
    hits, scanned, skipped = inventory(a.source, a.extra_source)
    counts = {kind: sum(h[0] == kind for h in hits) for kind in ("review", "documentation", "test")}
    print("Scanned:", scanned, "Skipped/unreadable:", skipped)
    print("References:", counts)
    review = [h for h in hits if h[0] == "review"]
    for _, label, line in review[:MAX_REPORT]:
        print(f"[REVIEW] {label}:{line}")
    if len(review) > MAX_REPORT:
        print(f"Additional review references: {len(review)-MAX_REPORT}")
    issues += len(review) + skipped + int(not scanned)
    print("\n=== Installed upstream hostname integration ===")
    token = Path("/etc/yakoupanel-panel/hostname.env")
    # Presence only; never inspect token content or process environment.
    print("Hostname credential file:", "present (review)" if token.exists() else "not observed")
    timer = run("systemctl", "is-active", "yakoupanel-hostname-heartbeat.timer")
    print("Hostname heartbeat timer:", "active (review)" if timer == "active" else "not observed active")
    issues += int(token.exists()) + int(timer == "active")
    print("\n=== Native application installer inventory ===")
    for name in ("panel-api/internal/api/applications.go", "panel-api/internal/models/application_install.go"):
        print(name + ":", "present" if (a.source / name).is_file() else "not found")
    print("\nReview indicators:", issues)
    print("This inventory is not a proof of independence; comments may also match.")
    print("No network calls, configuration writes, restarts or updates performed.")
    return int(a.strict and issues > 0)


if __name__ == "__main__":
    sys.exit(main())
