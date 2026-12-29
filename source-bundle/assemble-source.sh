#!/usr/bin/env bash
# Reassembles the verified source archive split into GitHub-sized binary blobs.
set -Eeuo pipefail
umask 077

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REFERENCE="${1:?Usage: assemble-source.sh REFERENCE_SOURCE_TAR OUTPUT_SOURCE_TAR}"
OUTPUT="${2:?Usage: assemble-source.sh REFERENCE_SOURCE_TAR OUTPUT_SOURCE_TAR}"

[[ -f "$REFERENCE" && ! -L "$REFERENCE" ]] || { echo "Missing safe reference archive: $REFERENCE" >&2; exit 2; }
mkdir -p -- "$(dirname -- "$OUTPUT")"
TMP="$(mktemp "${OUTPUT}.tmp.XXXXXX")"
trap 'rm -f -- "$TMP"' EXIT

declare -a EXPECTED=(
  c73ab5fe3c7212f628618a0bdffcf33ac476587e
  338c6936e769457b3a833845cd664b448c662056
  16c2c2ca963dc19e30f319f8064fb8f718c72272
  9d1209aa6742dfc6d1bc3e60ad6a380c257e8402
  078acf278cadf44519ab69cd741e16bc9e5926ca
  4a87d622640ea55fe3464cdb06c05e776c3072cc
  ee4136bb57f4e3dcf1fe7d82d109dc219754966a
  5f89586178eb64b13823aa7d1cec4e00b87688fa
  20b6bad961ebf21bf5e89200d9380f4c9f23f440
  816537bfec67ad19777f36b9b75411a49554b68f
  5afe01b465d426651d52c5ede0cec34424925265
  816c198dc8fd60fdf1b6891b67d30a089bbfb85c
  d12f9b5eda33c19560368fb030401eae0923ab51
  b302bfd53864bd52a5a14cdc89defcd20f47263a
)

for i in "${!EXPECTED[@]}"; do
  part="$HERE/source.tar.gz.part$(printf '%02d' "$i")"
  [[ -f "$part" && ! -L "$part" ]] || { echo "Missing source part: $part" >&2; exit 3; }
  actual="$(git hash-object --no-filters "$part")"
  [[ "$actual" == "${EXPECTED[$i]}" ]] || { echo "Git blob SHA mismatch: $part" >&2; exit 4; }
done

: > "$TMP"
for i in "${!EXPECTED[@]}"; do
  cat -- "$HERE/source.tar.gz.part$(printf '%02d' "$i")" >> "$TMP"
done

cmp -s -- "$REFERENCE" "$TMP" || { echo "Reassembled source archive differs from release bundle" >&2; exit 5; }
sha256sum "$REFERENCE" "$TMP"
mv -f -- "$TMP" "$OUTPUT"
trap - EXIT
echo "Source archive reassembled and verified: $OUTPUT"
