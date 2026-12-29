#!/usr/bin/env bash
# Rebuild the exact embedded source.tar.gz from immutable, SHA-1-pinned GitHub blobs.
# This script only downloads and validates the source archive. It does NOT install,
# overwrite live source, migrate databases, or restart services.
set -Eeuo pipefail
umask 077

readonly REPO="aodevcompany-arch/YakouPanel"
readonly SOURCE_REV="174f0c9e5eeeb542aa4274dbec58bb6aded069d1"
readonly CDN_ROOT="https://cdn.jsdelivr.net/gh/${REPO}@${SOURCE_REV}/source-bundle"
readonly EXPECTED_TOTAL=14190363

parts=(
  "c73ab5fe3c7212f628618a0bdffcf33ac476587e:1048576"
  "338c6936e769457b3a833845cd664b448c662056:1048576"
  "16c2c2ca963dc19e30f319f8064fb8f718c72272:1048576"
  "9d1209aa6742dfc6d1bc3e60ad6a380c257e8402:1048576"
  "078acf278cadf44519ab69cd741e16bc9e5926ca:1048576"
  "4a87d622640ea55fe3464cdb06c05e776c3072cc:1048576"
  "ee4136bb57f4e3dcf1fe7d82d109dc219754966a:1048576"
  "5f89586178eb64b13823aa7d1cec4e00b87688fa:1048576"
  "20b6bad961ebf21bf5e89200d9380f4c9f23f440:1048576"
  "816537bfec67ad19777f36b9b75411a49554b68f:1048576"
  "5afe01b465d426651d52c5ede0cec34424925265:1048576"
  "816c198dc8fd60fdf1b6891b67d30a089bbfb85c:1048576"
  "d12f9b5eda33c19560368fb030401eae0923ab51:1048576"
  "b302bfd53864bd52a5a14cdc89defcd20f47263a:558875"
)

usage() {
  echo "Usage: $0 [output-source.tar.gz]" >&2
  echo "Downloads and verifies the bundled YakouPanel source only; no installation." >&2
}
[[ ${1:-} != "-h" && ${1:-} != "--help" ]] || { usage; exit 0; }

OUT=${1:-"$PWD/.build/yakoupanel-source.tar.gz"}
OUT_DIR=$(dirname -- "$OUT")
mkdir -p -- "$OUT_DIR"
OUT_DIR=$(cd -- "$OUT_DIR" && pwd -P)
OUT="$OUT_DIR/$(basename -- "$OUT")"
[[ ! -e "$OUT" && ! -L "$OUT" ]] || { echo "STOP: output already exists: $OUT" >&2; exit 1; }

for cmd in curl python3 sha256sum gzip tar; do
  command -v "$cmd" >/dev/null 2>&1 || { echo "STOP: missing required command: $cmd" >&2; exit 1; }
done

TMP=$(mktemp -d "$OUT_DIR/.yakoupanel-source.XXXXXXXX")
cleanup() { rm -rf -- "$TMP"; }
trap cleanup EXIT
: > "$TMP/source.tar.gz"

index=0
for spec in "${parts[@]}"; do
  sha=${spec%%:*}
  expected_size=${spec##*:}
  name=$(printf 'source.tar.gz.part%02d' "$index")
  part="$TMP/$name"
  url="$CDN_ROOT/$name"

  echo "[${index}/${#parts[@]}] Downloading $name"
  curl --fail --silent --show-error --location \
       --retry 4 --retry-all-errors --connect-timeout 20 --max-time 240 \
       "$url" -o "$part"

  actual_size=$(wc -c < "$part" | tr -d ' ')
  [[ "$actual_size" == "$expected_size" ]] || {
    echo "STOP: size mismatch for $name (got $actual_size, expected $expected_size)" >&2
    exit 1
  }

  actual_sha=$(python3 - "$part" <<'PY'
import hashlib, pathlib, sys
data = pathlib.Path(sys.argv[1]).read_bytes()
header = b"blob " + str(len(data)).encode("ascii") + b"\\0"
print(hashlib.sha1(header + data).hexdigest())
PY
)
  [[ "$actual_sha" == "$sha" ]] || {
    echo "STOP: Git blob SHA-1 mismatch for $name" >&2
    exit 1
  }

  cat "$part" >> "$TMP/source.tar.gz"
  index=$((index + 1))
done

actual_total=$(wc -c < "$TMP/source.tar.gz" | tr -d ' ')
[[ "$actual_total" == "$EXPECTED_TOTAL" ]] || {
  echo "STOP: reconstructed size mismatch: $actual_total" >&2
  exit 1
}

gzip -t "$TMP/source.tar.gz"
python3 - "$TMP/source.tar.gz" <<'PY'
import pathlib, sys, tarfile, posixpath
archive = pathlib.Path(sys.argv[1])
with tarfile.open(archive, "r:gz") as tf:
    members = tf.getmembers()
    if not members:
        raise SystemExit("source archive is empty")
    for m in members:
        p = pathlib.PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts:
            raise SystemExit(f"unsafe archive path: {m.name!r}")
        if m.issym() or m.islnk():
            if m.linkname.startswith("/"):
                raise SystemExit(f"absolute archive link: {m.name!r} -> {m.linkname!r}")
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(m.name), m.linkname))
            if resolved == ".." or resolved.startswith("../"):
                raise SystemExit(f"archive link escapes root: {m.name!r} -> {m.linkname!r}")
        if m.isdev() or m.isfifo():
            raise SystemExit(f"unsupported special archive member: {m.name!r}")
print(f"Validated {len(members)} safe source archive entries")
PY

mv -- "$TMP/source.tar.gz" "$OUT"
sha256sum "$OUT" | tee "$OUT.sha256"
echo "Source archive reconstructed successfully: $OUT"
echo "No production files or services were changed."
