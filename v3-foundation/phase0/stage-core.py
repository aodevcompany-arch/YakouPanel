#!/usr/bin/env python3
"""Prepare a private, non-production YakouPanel source checkout from pinned RC1."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import tempfile

ARCHIVE_SHA = "d9ab5c51773a0d7ca0fb775d353102e960fcfc1651b126806dd2c74d362d90be"
REPO = "https://github.com/aodevcompany-arch/YakouPanel.git"
BRANCH = "yakou-v3-core"
GUARD = (
    "# YakouPanel V3 development source: install/update deliberately locked.\n"
    "printf '%s\\n' 'STOP: V3 development source; signed release and staging approval required.' >&2\n"
    "return 78 2>/dev/null || exit 78\n"
)


class Stop(Exception):
    pass


def git_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0",
               GIT_AUTHOR_NAME="YakouPanel Release", GIT_AUTHOR_EMAIL="release@localhost",
               GIT_COMMITTER_NAME="YakouPanel Release", GIT_COMMITTER_EMAIL="release@localhost")
    return env


def call(*args, cwd=None):
    cp = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=git_env(), timeout=240)
    if cp.returncode:
        raise Stop(f"{Path(args[0]).name} failed (exit {cp.returncode}); no production changes")
    return cp.stdout.strip()


def git(root, *args):
    return call("git", "-C", str(root), "-c", "core.hooksPath=/dev/null",
                "-c", "commit.gpgsign=false", *args)


def check_members(members):
    names = set()
    total = 0
    for m in members:
        p = PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts or any(x.lower() == ".git" for x in p.parts):
            raise Stop("Unsafe archive member path")
        if m.issym() or m.islnk() or not (m.isdir() or m.isfile()):
            raise Stop("Archive contains a link or special file; manual review required")
        if p in names and not m.isdir():
            raise Stop("Duplicate archive file")
        names.add(p)
        total += m.size
        if len(names) > 100000 or total > 2 * 1024**3:
            raise Stop("Archive exceeds staging limits")


def extract_pinned(archive, dest, expected=ARCHIVE_SHA):
    if archive.is_symlink() or not archive.is_file():
        raise Stop("Verified original source archive not available")
    with archive.open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
        if h.hexdigest() != expected:
            raise Stop("Source archive checksum mismatch")
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r:gz") as t:
            members = t.getmembers()
            check_members(members)
            # Ubuntu 24.04 Python 3.12 supports the standard data filter.
            t.extractall(dest, members=members, filter="data")


def replace_exact(text, old, new):
    if text.count(old) != 1:
        raise Stop("Expected source marker absent or ambiguous")
    return text.replace(old, new, 1)


def lock_shell(text):
    if not text.startswith("#!"):
        raise Stop("Unexpected shell entry point")
    head, sep, tail = text.partition("\n")
    if not sep:
        raise Stop("Empty shell entry point")
    return head + sep + GUARD + tail


def patch_source(root):
    patches = {}
    p = root / "install.sh"
    t = p.read_text()
    t = replace_exact(t, 'REPO_URL="${YAKOUPANEL_REPO_URL:-https://github.com/shukiv/jabali-panel.git}"',
                      'REPO_URL="${YAKOUPANEL_REPO_URL:-' + REPO + '}"')
    t = replace_exact(t, 'REPO_BRANCH="${YAKOUPANEL_REPO_BRANCH:-main}"',
                      'REPO_BRANCH="${YAKOUPANEL_REPO_BRANCH:-' + BRANCH + '}"')
    t = replace_exact(t, 'JH_API="${YAKOUPANEL_HOSTNAME_API:-https://api.jabalihosted.com}"',
                      'JH_API="${YAKOUPANEL_HOSTNAME_API:-}"')
    t = replace_exact(t, "jh_free_hostname_flow() {\n",
                      'jh_free_hostname_flow() {\n  [[ -n "$JH_API" ]] || return 1\n')
    t = t.replace("shukiv/jabali-panel", "aodevcompany-arch/YakouPanel")
    patches[p] = lock_shell(t)
    p = root / "bootstrap.sh"
    patches[p] = lock_shell(p.read_text())
    p = root / "panel-api/internal/api/free_hostname.go"
    t = replace_exact(p.read_text(), 'var freeHostnameAPI = "https://api.jabalihosted.com"',
                      'var freeHostnameAPI = "" // disabled by default in independent YakouPanel')
    t = replace_exact(t, "func (h *serverSettingsHandler) freeHostnamePost(ctx context.Context, path string, in any) (int, []byte, error) {\n",
                      'func (h *serverSettingsHandler) freeHostnamePost(ctx context.Context, path string, in any) (int, []byte, error) {\n'
                      '\tif freeHostnameAPI == "" {\n\t\treturn 0, nil, errors.New("free hostname provider disabled")\n\t}\n')
    patches[p] = t
    p = root / "panel-api/internal/api/index.go"
    patches[p] = replace_exact(p.read_text(), '"https://github.com/shukiv/jabali-panel"',
                                '"https://github.com/aodevcompany-arch/YakouPanel"')
    # All exact markers checked before writing anything.
    for p, text in patches.items():
        p.write_text(text)
    return [str(p.relative_to(root)) for p in patches]


def prepare(archive, work):
    root = work / "source"
    root.mkdir(mode=0o700)
    extract_pinned(archive, root)
    required = ("LICENSE", "bootstrap.sh", "install.sh", "panel-api/go.mod",
                "panel-ui/package.json", "panel-api/internal/api/free_hostname.go",
                "panel-api/internal/api/index.go")
    if not all((root / name).is_file() for name in required):
        raise Stop("Original source layout incomplete")
    print("Pinned original archive verified; full source extracted to private workspace.", flush=True)
    git(root, "init", "--quiet", "--template=", "-b", BRANCH)
    git(root, "add", "-f", "--all")
    git(root, "commit", "-qm", "Import verified YakouPanel RC1 source archive (retain original license)")
    base = git(root, "rev-parse", "HEAD")
    changed = patch_source(root)
    for file in ("bootstrap.sh", "install.sh"):
        call("bash", "-n", str(root / file))
    gofmt = shutil.which("gofmt") or ("/usr/local/go/bin/gofmt" if Path("/usr/local/go/bin/gofmt").is_file() else None)
    if gofmt:
        for file in ("panel-api/internal/api/free_hostname.go", "panel-api/internal/api/index.go"):
            call(gofmt, "-w", str(root / file))
        formatting = "passed"
    else:
        formatting = "not available; Go syntax still needs verification"
    git(root, "add", "--", *changed)
    git(root, "commit", "-qm", "Phase 0: independent defaults, disable free hostname provider, lock installer entry points")
    head = git(root, "rev-parse", "HEAD")
    git(root, "remote", "add", "origin", REPO)
    bundle = work / "yakou-v3-core.bundle"
    git(root, "bundle", "create", str(bundle), BRANCH)
    git(root, "bundle", "verify", str(bundle))
    record = {
        "state": "development-only", "original_archive_sha256": ARCHIVE_SHA,
        "base_commit": base, "candidate_commit": head, "branch": BRANCH,
        "remote": REPO, "shell_syntax": "passed", "gofmt": formatting,
        "production_install_allowed": False, "changed": changed
    }
    (work / "stage-report.json").write_text(json.dumps(record, indent=2) + "\n")
    print("Base commit:", base)
    print("Candidate commit:", head)
    print("Shell syntax: passed | Go formatting:", formatting)
    print("Changed source files:", ", ".join(changed))
    print("Source checkout:", root)
    print("Git bundle:", bundle)
    print("No push, package install, service restart, or production update performed.")
    print("Installer and bootstrap are intentionally blocked; remaining dependencies and integration tests require review.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=Path("/opt/yakou-release/source.tar.gz"))
    args = parser.parse_args()
    if os.geteuid() == 0:
        print("STOP: Run as ordinary SSH user, not sudo.", file=sys.stderr)
        return 1
    if shutil.disk_usage(Path.home()).free < 3 * 1024**3:
        print("STOP: At least 3 GiB of free staging space required.", file=sys.stderr)
        return 1
    work = Path(tempfile.mkdtemp(prefix="yakou-v3-stage-", dir=Path.home()))
    try:
        prepare(args.archive, work)
    except (Stop, OSError, tarfile.TarError, subprocess.SubprocessError, ValueError) as e:
        print("STOP:", str(e) if isinstance(e, Stop) else type(e).__name__, file=sys.stderr)
        print("Private incomplete staging directory:", work, file=sys.stderr)
        print("No production changes.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
